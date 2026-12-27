"""Word lists from a text file, and reverse cards (meaning on the front, the word's dictionary card on the back)."""
import contextlib
import io
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

import openpyxl

import main
from app.app_config import Config, ConfigError, load_config
from app.anki_exporter import exercise_model_id, note_guid
from app.exercises import meaning_html, joined_rows, lookup_records, KINDS, card_languages, read_records, render_exercise

ROOT = Path(__file__).resolve().parents[1]


class InputCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        store = patch('app.input_progress._store', return_value=self.folder / 'marks' / 'input_marks.json')  # Not the user's own.
        store.start()
        self.addCleanup(store.stop)
        data = tomllib.loads((ROOT / 'config.toml').read_text(encoding='utf-8'))
        data['language']['source'] = 'no'
        data['practice'].update(question_language='en', answer_language='nb')
        data['input'].update(file=str(self.folder / 'words.txt'), header=True, sheet=0, word_column=0, order='excel',
                             max_words=0, first_row=0, last_row=0, deduplicate=True)
        data['output'].update(directory=str(self.folder), formats=['json', 'apkg', 'html', 'csv'])
        data['audio'].update(enabled=False, directory=str(self.folder / 'Audio'))
        data['media'] = {'anki_directory': ''}
        data['dictionary_cache'] = {'enabled': False, 'path': str(self.folder / 'd.sqlite3')}
        data['style']['file'] = str(ROOT / 'Styles/cards.css')
        data['runtime'].update(keep_awake=False, word_delay_seconds=0, parallel_lookups=1, worker_proxies=[])
        data['sources'] = {'lexin': {'enabled': True}}
        self.config = Config(ROOT / 'config.toml', data)
        self.data = data


class TextFileTests(InputCase):
    def write(self, data):
        (self.folder / 'words.txt').write_bytes(data if isinstance(data, bytes) else data.encode('utf-8'))

    def words(self):
        records, skipped = read_records(self.config)
        self.assertEqual(skipped, [])
        return [(r['InputRow'], r['Words']) for r in records]

    def test_every_line_is_a_word_even_with_header_on(self):
        self.write('lese\r\n\r\n  å skrive \r\nlese\r\net hus, en bil\r\n')
        self.assertEqual(self.words(), [(1, 'lese'), (3, 'å skrive'), (5, 'et hus, en bil')])
        self.assertEqual({r['Kind'] for r in read_records(self.config)[0]}, {'normal'})

    def test_notepad_encodings(self):
        for encoding in ('utf-8', 'utf-8-sig', 'utf-16', 'cp1252'):
            self.write('kjøtt\nåpen'.encode(encoding))
            self.assertEqual([w for _, w in self.words()], ['kjøtt', 'åpen'], encoding)
        self.write('خانه\nکتاب'.encode('utf-8'))
        self.assertEqual([w for _, w in self.words()], ['خانه', 'کتاب'])

    def test_line_range_and_limit(self):
        self.write('a\nb\nc\nd')
        self.data['input'].update(first_row=2, last_row=3)
        self.assertEqual([w for _, w in self.words()], ['b', 'c'])
        self.data['input'].update(first_row=0, last_row=0, max_words=1)
        self.assertEqual([w for _, w in self.words()], ['a'])
        self.data['input'].update(first_row=77000, max_words=0)
        with self.assertRaisesRegex(ConfigError, 'last word is in line 4'):
            read_records(self.config)

    def test_empty_file_is_explained(self):
        self.write('\n \n')
        with self.assertRaisesRegex(ConfigError, 'one word per line'):
            read_records(self.config)

    def test_settings_accept_txt_and_refuse_other_files(self):
        text = (ROOT / 'config.toml').read_text(encoding='utf-8')
        import re
        for name, good in (('words.txt', True), ('words.docx', False)):
            (self.folder / name).write_text('lese', encoding='utf-8')
            path = self.folder / 'config.toml'
            line = f'file = "{(self.folder / name).as_posix()}"'
            changed = re.sub(r'(?m)^file = "[^"]*\.(?:xlsx|txt)"', lambda _: line, text, count=1)
            changed = changed.replace('file = "Styles/cards.css"', f'file = "{(ROOT / "Styles/cards.css").as_posix()}"')
            path.write_text(changed, encoding='utf-8')
            if good:
                load_config(path)
            else:
                with self.assertRaisesRegex(ConfigError, 'txt'):
                    load_config(path)


class ReverseTests(InputCase):
    def sheet(self, rows):
        book = openpyxl.Workbook()
        book.active.append(['Word', 'Type', 'Tag', 'Answer', 'Meaning'])
        for row in rows:
            book.active.append(row)
        book.save(self.folder / 'input.xlsx')
        self.data['input']['file'] = str(self.folder / 'input.xlsx')

    def run_deck(self, lookup):
        asked = []
        def content(name, word, number, context):
            asked.append(word)
            return lookup(word, context)
        out = io.StringIO()
        with patch('main.dictionary_content', content), contextlib.redirect_stdout(out):
            code = main.run(self.config)
        import json
        found = [p for p in self.folder.glob('*.json') if not p.stem.endswith('_errors')]
        rows = json.loads(found[0].read_text(encoding='utf-8'))['words'] if found else []
        return code, asked, rows, out.getvalue()

    def test_the_word_in_answer_is_looked_up_and_its_card_is_the_back(self):
        self.sheet([['to read', 'reverse', 'A1', 'lese'], ['hus', '', '', '']])
        code, asked, rows, out = self.run_deck(lambda word, _: f'<div class="gt-container">card of {word}</div>')
        self.assertEqual(asked, ['lese', 'hus'])
        reverse, normal = rows
        self.assertIn('to read', reverse['FrontField'])
        self.assertIn('What is this in Norwegian?', reverse['FrontField'])
        self.assertIn('English → Norwegian', reverse['FrontField'])
        self.assertNotIn('lese', reverse['FrontField'])
        self.assertIn('card of lese', reverse['BackField'])
        self.assertLess(reverse['BackField'].index('>lese<'), reverse['BackField'].index('card of lese'))
        self.assertEqual(reverse['Tags'], ['reverse', 'A1'])
        self.assertEqual(normal['Kind'], 'normal')
        self.assertTrue(list(self.folder.glob('*.apkg')))

    def test_answer_is_required(self):
        self.sheet([['to read', 'reverse'], ['house', 'reverse', '', 'hus']])
        records, skipped = read_records(self.config)
        self.assertEqual([r['Answer'] for r in records], ['hus'])
        self.assertIn('answer is blank', skipped[0]['message'])

    def test_a_word_no_dictionary_has_is_left_out(self):
        self.sheet([['to read', 'reverse', '', 'lse'], ['house', 'reverse', '', 'hus']])
        def lookup(word, context):
            context.definitely_absent = word == 'lse'
            return '' if word == 'lse' else 'card'
        _, _, rows, out = self.run_deck(lookup)
        self.assertEqual([r['Answer'] for r in rows], ['hus'])

    def test_a_dictionary_that_answers_on_the_second_try_is_put_on_the_back(self):
        self.sheet([['to read', 'reverse', '', 'lese']])
        calls = []
        def lookup(word, context):
            calls.append(word)
            if len(calls) == 1:
                raise ConnectionError('dropped')
            return 'late card'
        _, _, rows, _ = self.run_deck(lookup)
        self.assertIn('late card', rows[0]['BackField'])

    def test_one_meaning_can_ask_for_two_words(self):
        self.sheet([['fast', 'reverse', '', 'rask'], ['fast', 'reverse', '', 'fort'], ['fast', 'reverse', '', 'rask']])
        records, _ = read_records(self.config)
        self.assertEqual([r['Answer'] for r in records], ['rask', 'fort'])
        guids = {note_guid(render_exercise(dict(r), self.config), self.config) for r in records}
        self.assertEqual(len(guids), 2)

    def test_several_words_with_a_semicolon_are_one_card(self):
        self.sheet([['fast', 'reverse', '', 'rask; fort؛ rask;', 'own note'], ['hus', '', '', ''], ['to read', 'reverse', '', 'lese;']])
        _, asked, rows, _ = self.run_deck(lambda word, _: f'<div class="gt-container">card of {word}</div>')
        self.assertEqual(asked, ['rask', 'fort', 'hus', 'lese'])
        self.assertEqual([r['Answer'] for r in rows], ['rask; fort', '', 'lese'])
        front, back = rows[0]['FrontField'], rows[0]['BackField']
        self.assertIn('2 words', front)
        self.assertNotIn('words</div>', rows[2]['FrontField'])
        order = [back.index(text) for text in ('>rask<', '>fort<', 'own note', 'card of rask', 'card of fort')]
        self.assertEqual(order, sorted(order))
        self.assertEqual(back.count('own note'), 1)

    def test_a_tap_on_one_of_several_words_goes_to_its_cards(self):
        def back(answers):
            self.sheet([['fast', 'reverse', '', answers]])
            rows = [{**r, 'lexin': f'<div class="gt-container">card of {r["Answer"]}</div>'} for r in lookup_records(read_records(self.config)[0])]
            card, = joined_rows([render_exercise(row, self.config) for row in rows], self.config)
            return card['BackField']
        several = back('rask; fort')
        for number, word in ((1, 'rask'), (2, 'fort')):
            self.assertRegex(several, rf"class=\"form-jump\" onclick=\"[^\"]*data-word'\)!=='{number}'[^\"]*\">{word}</button>")
            self.assertLess(several.index(f'data-word="{number}"'), several.index(f'card of {word}'))
        self.assertNotIn('form-jump', back('rask'))
        self.assertNotIn('↑', several)  # Phones show a box for it.
        self.data['cards']['normal']['form_links'] = False
        self.assertNotIn('form-jump', back('rask; fort'))

    def test_the_heading_of_the_personal_meaning_is_a_setting(self):
        row = {'Meaning': 'x', 'Words': 'bok'}
        self.assertIn('<div class="gt-title">meaning</div>', meaning_html(row, self.config))
        self.data.setdefault('meaning', {})['title'] = 'فارسی <1>'
        self.assertIn('<div class="gt-title" dir="auto">فارسی &lt;1&gt;</div>', meaning_html(row, self.config))
        self.data['meaning']['title'] = ' '
        self.assertNotIn('gt-title', meaning_html(row, self.config))
        self.assertNotIn('gt-separator', meaning_html(row, self.config))

    def test_a_word_added_later_updates_the_same_card(self):
        guids = []
        for answer in ('rask', 'rask; fort', 'fort'):
            self.sheet([['fast', 'reverse', '', answer]])
            rows = [render_exercise(r, self.config) for r in lookup_records(read_records(self.config)[0])]
            card, = joined_rows(rows, self.config)
            guids.append(note_guid(card, self.config))
        self.assertEqual(guids[0], guids[1])
        self.assertNotEqual(guids[0], guids[2])

    def test_only_the_unknown_word_is_left_off_the_card(self):
        self.sheet([['fast', 'reverse', '', 'raask; fort']])
        def lookup(word, context):
            context.definitely_absent = word == 'raask'
            return '' if word == 'raask' else 'card'
        _, _, rows, _ = self.run_deck(lookup)
        self.assertEqual([r['Answer'] for r in rows], ['fort'])
        self.assertNotIn('raask', rows[0]['BackField'])

    def test_an_answer_of_separators_only_is_blank(self):
        self.sheet([['fast', 'reverse', '', ' ; '], ['house', 'reverse', '', 'hus']])
        self.assertIn('answer is blank', read_records(self.config)[1][0]['message'])

    def test_languages_follow_the_dictionary_language(self):
        self.assertEqual(card_languages(self.config, 'reverse'), ('en', 'no'))
        self.data['practice'].update(question_language='no', answer_language='fa')
        self.assertEqual(card_languages(self.config, 'reverse'), ('fa', 'no'))
        self.assertEqual(card_languages(self.config, 'type'), ('no', 'fa'))

    def test_earlier_model_ids_are_unchanged(self):
        base = self.data['practice'].get('model_id_base', 1559328500)
        self.assertEqual([exercise_model_id(k, self.config) - base for k in KINDS[1:]], [0, 1, 2, 3, 4, 5])
        self.assertEqual(KINDS[1:], ('type', 'sentence', 'gap', 'listen', 'reverse', 'direct'))


class OlderSettingsTests(unittest.TestCase):
    def test_the_reverse_section_is_shown_and_saved_for_an_older_settings_file(self):
        import re
        from app.gui import config_doc
        text = (ROOT / 'config.toml').read_text(encoding='utf-8')
        older = re.sub(r'(?s)\[cards\.(reverse|direct)\].*?\n\n', '', text)
        self.assertNotIn('cards.reverse', older)
        path = Path(tempfile.mkdtemp()) / 'config.toml'
        path.write_text(older, encoding='utf-8')
        groups = [g['path'] for tab in config_doc.describe(path)['tabs'] for g in tab['groups']]
        self.assertIn(['cards', 'reverse'], groups)
        saved = config_doc.apply_changes(older, [{'path': ['cards', 'reverse', 'title'], 'value': 'Back to front'}])
        self.assertEqual(tomllib.loads(saved)['cards']['reverse']['title'], 'Back to front')
        self.assertIn('audio = true                   # Pronunciation on the back only\n\n[cards.direct]', saved)
        self.assertIn('on the back only\n\n# ====', saved)


if __name__ == '__main__':
    unittest.main()
