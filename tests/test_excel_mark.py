"""input.mark_last_row: the last row done turns green in the workbook, and the next run can start below it."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from copy import copy
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import openpyxl
from openpyxl.styles import Font, PatternFill
import tomlkit

import main
from app.app_config import Config, ConfigError, load_config
from app.excel_mark import COLOURS, MarkError, last_mark, mark_row
from app.input_progress import progress

ROOT = Path(__file__).resolve().parents[1]
WORDS = ['hus', 'bil', 'båt', 'tog', 'fly']


def workbook(path, words=WORDS):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(['Word', 'Type', 'Tags'])
    for word in words:
        sheet.append([word, None, '01M'])
    sheet['A3'].font = Font(bold=True)
    sheet['A2'].fill = PatternFill('solid', fgColor='FF00FF00')  # Coloured by hand: not a mark.
    sheet.row_dimensions[4].hidden = True
    book.create_sheet('Other').append(['Word'])
    book.save(path)


class MarkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'words.xlsx'
        workbook(self.path)

    def test_only_the_row_and_the_formats_change(self):
        before = zipfile.ZipFile(io.BytesIO(self.path.read_bytes()))
        mark_row(self.path, 0, 0, True, 3, 'bil')
        after = zipfile.ZipFile(io.BytesIO(self.path.read_bytes()))
        self.assertEqual(before.namelist(), after.namelist())
        self.assertEqual({name for name in before.namelist() if before.read(name) != after.read(name)},
                         {'xl/worksheets/sheet1.xml', 'xl/styles.xml'})
        sheet = openpyxl.load_workbook(self.path)['Sheet']
        self.assertEqual([cell.fill.fgColor.rgb for cell in sheet[3]], [COLOURS[0]] * 3)  # The empty cell between too.
        self.assertTrue(sheet['A3'].font.bold)
        self.assertTrue(sheet.row_dimensions[4].hidden)
        self.assertNotEqual(sheet['A4'].fill.fgColor.rgb, COLOURS[0])
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ['words.xlsx'])  # No temporary file left.

    def test_the_last_mark_counts(self):
        self.assertEqual(last_mark(self.path, 0, 'Word', True)['row'], 0)
        mark_row(self.path, 0, 0, True, 3, 'bil')
        self.assertEqual(last_mark(self.path, 0, 'Word', True), {'row': 3, 'word': 'bil', 'after': 3, 'next': 4})
        mark_row(self.path, 'Sheet', 'Word', True, 6, 'fly')
        self.assertEqual(last_mark(self.path, 0, 0, True), {'row': 6, 'word': 'fly', 'after': 0, 'next': 0})
        self.assertEqual(last_mark(self.path, 1, 0, True)['row'], 0)  # Each sheet has its own.

    def test_a_row_coloured_like_the_one_above_it_is_not_a_mark(self):
        mark_row(self.path, 0, 0, True, 3, 'bil')
        book = openpyxl.load_workbook(self.path)
        for cell in book['Sheet'][4]:  # As Excel does with a row inserted under the green one.
            cell._style = copy(book['Sheet']['A3']._style)
        book.save(self.path)
        self.assertEqual(last_mark(self.path, 0, 0, True), {'row': 3, 'word': 'bil', 'after': 3, 'next': 4})
        mark_row(self.path, 0, 0, True, 4, 'båt')  # One word a run: each row is a mark of its own.
        self.assertEqual(last_mark(self.path, 0, 0, True)['row'], 4)
        mark_row(self.path, 0, 0, True, 5, 'tog')
        self.assertEqual(last_mark(self.path, 0, 0, True)['row'], 5)

    def test_words_after_the_mark_stop_at_the_last_row_of_the_form(self):
        mark_row(self.path, 0, 0, True, 3, 'bil')
        self.assertEqual([last_mark(self.path, 0, 0, True, last)['after'] for last in (0, 2, 3, 5)], [3, 3, 3, 2])

    def test_the_mark_does_not_colour_the_card(self):
        from app.excel_formatting import read_question_formats
        config = Config(self.path.parent / 'config.toml', {'input': {'file': 'words.xlsx', 'sheet': 0}})
        records = [{'InputRow': row, 'Kind': 'gap', 'Words': word} for row, word in ((2, 'hus'), (3, 'bil'))]
        mark_row(self.path, 0, 0, True, 3, 'bil')
        formats = read_question_formats(config, records, 0)
        self.assertIn('background-color', formats[2][0]['style'])  # The user's own colour stays.
        self.assertNotIn('background-color', formats[3][0]['style'])

    def test_a_workbook_that_cannot_be_marked_is_left_alone(self):
        content = self.path.read_bytes()
        for arguments in ((0, 0, True, 3, 'changed'), (0, 0, True, 99, 'bil'), (7, 0, True, 3, 'bil'), (0, 'No', True, 3, 'bil')):
            with self.subTest(arguments=arguments), self.assertRaises(MarkError):
                mark_row(self.path, *arguments)
        with patch('app.excel_mark.os.replace', side_effect=PermissionError), self.assertRaisesRegex(MarkError, 'open in Excel'):
            mark_row(self.path, 0, 0, True, 3, 'bil')
        self.assertEqual(self.path.read_bytes(), content)
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ['words.xlsx'])


class RunTests(unittest.TestCase):
    def run_words(self, stop_at='', **settings):
        """(last mark, printed text, exit code) of a run over WORDS that is stopped while stop_at is looked up."""
        (ROOT / 'Output').mkdir(exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=ROOT / 'Output'))
        self.addCleanup(shutil.rmtree, folder, True)
        workbook(folder / 'words.xlsx')
        doc = tomlkit.parse((ROOT / 'config.toml').read_text(encoding='utf-8'))
        doc['input'].update({**dict(file='words.xlsx', sheet=0, header=True, word_column=0, max_words=0, order='excel',
                                    first_row=0, last_row=0, mark_last_row=True), **settings})
        doc['output'].update(formats=['json'], directory='out')
        doc['audio']['enabled'] = doc['dictionary_cache']['enabled'] = doc['runtime']['keep_awake'] = False
        doc['media']['anki_directory'] = ''
        doc['runtime']['word_delay_seconds'] = 0
        doc['style']['file'] = str(ROOT / 'Styles' / 'cards.css')
        (folder / 'config.toml').write_text(tomlkit.dumps(doc), encoding='utf-8')
        flag = folder / 'stop'

        def lookup(name, word, number, ctx):
            if word == stop_at:
                flag.write_text('stop')
            return f'<p>{word}</p>'

        class Context:
            def __init__(self):
                self.errors, self.media, self.last_cache_hit, self.last_not_found = [], set(), False, False

            def issue(self, word, source, message):
                self.errors.append({'word': word, 'source': source, 'message': str(message)})

            def source_budget(self):
                return nullcontext()

            def close(self):
                pass
        with patch.dict('os.environ', {main.STOP_FILE_ENV: str(flag)}), \
                patch('main.dictionary_content', side_effect=lookup), redirect_stdout(io.StringIO()) as out:
            code = main.run(load_config(folder / 'config.toml'), context_factory=lambda cfg: Context())
        self.config = load_config(folder / 'config.toml')
        return last_mark(folder / 'words.xlsx', 0, 0, True), out.getvalue(), code

    def test_a_finished_run_marks_its_last_row(self):
        mark, text, code = self.run_words()
        self.assertEqual((mark['row'], mark['word'], code), (6, 'fly', 0))
        self.assertIn('Marked row 6 (fly)', text)
        self.assertEqual(self.run_words(last_row=4)[0]['row'], 4)
        self.assertEqual(self.run_words(order='random')[0]['row'], 6)

    def test_a_stopped_run_marks_the_last_finished_word(self):
        mark, _, code = self.run_words(stop_at='båt')
        self.assertEqual((mark['word'], code), ('bil', 2))  # båt itself was not finished.
        mark, text, _ = self.run_words(stop_at='båt', order='random')
        self.assertEqual(mark['row'], 0)

    def test_off_by_default_and_never_fails_the_run(self):
        self.assertEqual(self.run_words(mark_last_row=False)[0]['row'], 0)
        with patch('app.input_progress.remember', side_effect=OSError('disk full')):
            mark, text, code = self.run_words()
        self.assertEqual((mark['row'], code), (0, 0))
        self.assertIn('disk full', text)
        with self.assertRaises(ConfigError):
            self.run_words(mark_last_row='yes')

    def test_every_run_is_remembered_even_without_the_colour(self):
        mark, text, _ = self.run_words(mark_last_row=False, last_row=4)
        self.assertEqual(mark['row'], 0)
        self.assertIn('Done up to row 4 (båt)', text)
        path = self.config.resolve('words.xlsx')
        self.assertEqual(progress(self.config), {'row': 4, 'word': 'båt', 'after': 2, 'next': 5})
        self.assertEqual(last_mark(path, 0, 0, True)['row'], 0)  # The switch is off: the workbook stays as it is.
        book = openpyxl.load_workbook(path)
        book['Sheet'].insert_rows(2, 3)
        book.save(path)
        self.assertEqual(progress(self.config)['row'], 7)  # Found again by its word.
        book['Sheet']['A7'] = 'gone'
        book.save(path)
        self.assertEqual(progress(self.config)['row'], 0)

    def test_a_workbook_open_in_excel_is_coloured_later(self):
        with patch('app.input_progress.mark_row', side_effect=MarkError('the workbook is open in Excel or read-only')):
            mark, text, code = self.run_words()
            self.assertEqual((mark['row'], code), (0, 0))
            self.assertRegex(text, r'WARN  Row 6 \(fly\).*open in Excel')
            self.assertEqual(progress(self.config)['row'], 6)
        path = self.config.resolve('words.xlsx')
        self.assertEqual(last_mark(path, 0, 0, True)['row'], 0)
        self.assertEqual(progress(self.config)['row'], 6)  # Closed now: coloured.
        self.assertEqual(last_mark(path, 0, 0, True)['row'], 6)
        self.assertEqual(progress(self.config)['row'], 6)  # And from the colour.

    def test_a_text_file_is_remembered_too(self):
        (ROOT / 'Output').mkdir(exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=ROOT / 'Output'))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / 'daily.txt').write_text('hus\n\nbil', encoding='utf-8')
        config = Config(folder / 'config.toml', {'input': {'file': 'daily.txt', 'sheet': 0, 'mark_last_row': True}})
        self.assertEqual(progress(config)['row'], 0)
        with redirect_stdout(io.StringIO()):
            main.mark_last_row(config, [{'InputRow': 1, 'Words': 'hus'}, {'InputRow': 3, 'Words': 'bil'}], 2, set(), False)
        self.assertEqual(progress(config), {'row': 3, 'word': 'bil', 'after': 0, 'next': 0})
        (folder / 'daily.txt').write_text('hus\nbil\nny', encoding='utf-8')  # A line above it was removed.
        self.assertEqual(progress(config), {'row': 2, 'word': 'bil', 'after': 1, 'next': 3})

    def test_words_whose_dictionary_failed_at_the_stop_do_not_count(self):
        records = [{'InputRow': i, 'Words': str(i)} for i in range(2, 7)]

        config = Config(Path('config.toml'), {'input': {'file': 'a.xlsx'}})
        for failing, partial, row in (({3, 4}, True, 3), ({3, 4}, False, 5), ({1}, True, 5), ({1, 2, 3, 4}, True, None)):
            with patch('app.input_progress.remember', return_value='') as mark, redirect_stdout(io.StringIO()):
                main.mark_last_row(config, records, 4, failing, partial)
            self.assertEqual(mark.call_args and mark.call_args[0][1], row)


class ServerTests(unittest.TestCase):
    def test_the_form_values_find_the_mark(self):
        from app.gui.server import GuiApp
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'words.xlsx'
            workbook(path)
            mark_row(path, 0, 0, True, 3, 'bil')
            app = GuiApp.__new__(GuiApp)
            app.config_path = Path(folder) / 'config.toml'
            self.assertEqual(app.last_mark({'file': 'words.xlsx', 'sheet': '0', 'word_column': '0', 'header': True})['next'], 4)
            with self.assertRaisesRegex(ValueError, 'not found'):
                app.last_mark({'file': 'no.xlsx'})
            (Path(folder) / 'broken.xlsx').write_bytes(b'x')
            with self.assertRaises(ValueError):
                app.last_mark({'file': 'broken.xlsx'})


class InfoTests(unittest.TestCase):
    def info(self, name, **body):
        from app.gui.server import GuiApp
        app = GuiApp.__new__(GuiApp)
        app.config_path = self.folder / 'config.toml'
        return app.input_info({'file': name, 'sheet': '0', 'word_column': '0', 'header': True, 'deduplicate': True, **body})

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        doc = tomlkit.parse((ROOT / 'config.toml').read_text(encoding='utf-8'))
        doc['input'].update(first_row=3, last_row=4, max_words=1)  # Info is about the whole file.
        doc['anki']['tags'] = 'Deck'
        (self.folder / 'config.toml').write_text(tomlkit.dumps(doc), encoding='utf-8')

    def test_workbook(self):
        path = self.folder / 'words.xlsx'
        workbook(path, [*WORDS, 'hus'])
        book = openpyxl.load_workbook(path)
        book['Sheet'].append(['x', 'nonsense'])
        book.save(path)
        info = self.info('words.xlsx')
        self.assertEqual((info['words'], info['duplicates'], info['skipped'], info['mark']), (5, 1, 1, None))
        self.assertEqual((info['first'], info['last']), ({'row': 2, 'word': 'hus'}, {'row': 6, 'word': 'fly'}))
        self.assertEqual((info['kinds'], info['tags'], info['sheet'], info['sheets']), ({'normal': 5}, {'01M': 5}, 'Sheet', ['Sheet', 'Other']))
        self.assertEqual(info['problems'][0]['row'], 8)
        self.assertEqual(self.info('words.xlsx', deduplicate=False)['words'], 6)
        mark_row(path, 0, 0, True, 3, 'bil')
        info = self.info('words.xlsx')
        self.assertEqual((info['mark'], info['new']), ({'row': 3, 'word': 'bil'}, 3))
        with self.assertRaises(ValueError):
            self.info('words.xlsx', sheet='1')  # An empty sheet.

    def test_words_like_null_and_tags_like_01_are_read_as_written(self):
        book = openpyxl.Workbook()
        for row in (['Word', 'Type', 'Tags'], ['null', None, '01'], ['nan', None, '02'], [None, None, None], [7, None, 3], ['NA', None, None]):
            book.active.append(row)
        book.save(self.folder / 'words.xlsx')
        info = self.info('words.xlsx')
        self.assertEqual((info['words'], info['first']['word'], info['last']), (4, 'null', {'row': 6, 'word': 'NA'}))
        self.assertEqual(info['tags'], {'01': 1, '02': 1, '3': 1})

    def test_the_drop_down_list_warning_stays_out_of_the_log(self):
        code = ("import app.exercises, warnings; warnings.warn('Data Validation extension is not supported and will be removed'); "
                "warnings.warn('another')")
        shown = subprocess.run([sys.executable, '-W', 'default', '-c', code], cwd=ROOT,
                               env={k: v for k, v in os.environ.items() if k != 'PYTHONWARNINGS'}, capture_output=True, text=True).stderr
        self.assertNotIn('Data Validation', shown)
        self.assertIn('another', shown)

    def test_text_file(self):
        (self.folder / 'words.txt').write_text('hus\n\nbil\nhus\n', encoding='utf-8')
        info = self.info('words.txt')
        self.assertEqual((info['text'], info['words'], info['duplicates'], info['last']), (True, 2, 1, {'row': 3, 'word': 'bil'}))


if __name__ == '__main__':
    unittest.main()
