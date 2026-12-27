"""Settings backup, the input template, database files, word lists and the dictionary page."""
import csv
import io
from pathlib import Path
import shutil
import tempfile
import tomllib
import unittest

import openpyxl

from app.api import SourceResult, WordResult
from app.dictionary_cache import DictionaryCache
from app.gui import tools
from tests.test_entry_store import GAA, VAR, VARE, docs

ROOT = Path(__file__).resolve().parents[1]


class Folder(unittest.TestCase):
    def setUp(self):
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.folder = Path(self.temp.name)
        self.config = self.folder / 'config.toml'
        text = (ROOT / 'config.toml').read_text(encoding='utf-8')
        import tomlkit
        doc = tomlkit.parse(text)
        doc['dictionary_cache']['path'] = 'c.sqlite3'
        doc['style']['file'] = str(ROOT / 'Styles' / 'cards.css')
        self.config.write_text(tomlkit.dumps(doc), encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()


class SettingsTests(Folder):
    def test_export_and_import_keep_a_backup_and_refuse_bad_files(self):
        original = tools.export_settings(self.config)
        self.assertEqual(original, self.config.read_bytes())
        changed = original.decode('utf-8').replace('filename_prefix = "words"', 'filename_prefix = "mine"')
        backup = tools.import_settings(self.config, changed)['backup']
        self.assertIn('filename_prefix = "mine"', self.config.read_text(encoding='utf-8'))
        self.assertEqual((self.folder / backup).read_bytes(), original)
        for bad in ('', 'not = [toml', '[language]\nsource = 1\n'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tools.import_settings(self.config, bad)
        self.assertIn('filename_prefix = "mine"', self.config.read_text(encoding='utf-8'))  # Unchanged after a refusal.


    def test_import_keeps_this_computers_decks_paths_and_anki_ids(self):
        import re
        here = self.config.read_text(encoding='utf-8')
        (self.folder / 'mine.xlsx').write_bytes(b'x')
        here = re.sub(r'(?m)^file = .*$', 'file = "mine.xlsx"', here, count=1)
        here = re.sub(r'(?m)^deck_name = .*$', 'deck_name = "Active"', here, count=1)
        here = re.sub(r'(?m)^deck_id = .*$', 'deck_id = 777', here, count=1)
        here = re.sub(r'(?m)^worker_proxies = .*$', 'worker_proxies = ["", "socks5://127.0.0.1:1"]', here, count=1)
        self.config.write_text(here, encoding='utf-8')
        from app.gui import config_doc
        here = config_doc.apply_changes(here, [{'path': ['anki', 'saved_decks'], 'decks': [['504', 504], ['Shared', 9], ['Same', 11]]}])
        self.config.write_text(here, encoding='utf-8')
        other = config_doc.apply_changes(here, [{'path': ['anki', 'saved_decks'], 'decks': [['Shared', 9], ['504', 1504]]}])
        other = re.sub(r'(?m)^file = .*$', 'file = "D:/elsewhere/theirs.xlsx"', other, count=1)
        other = re.sub(r'(?m)^worker_proxies = .*$', 'worker_proxies = []', other, count=1)
        other = re.sub(r'(?m)^model_id = .*$', 'model_id = 42', other, count=1)
        other = other.replace('filename_prefix = "words"', 'filename_prefix = "theirs"')
        result = tools.import_settings(self.config, other)
        data = tomllib.loads(self.config.read_text(encoding='utf-8'))
        self.assertEqual(data['output']['filename_prefix'], 'theirs')  # The rest comes from the file.
        self.assertEqual(data['anki']['saved_decks'], {'504': 504, 'Shared': 9, 'Same': 11, 'Active': 777, '504 (2)': 1504})
        self.assertEqual(result['decks'], ['504 (2)'])
        self.assertEqual(data['input']['file'], 'mine.xlsx')  # Theirs does not exist on this computer.
        self.assertEqual(data['runtime']['worker_proxies'], ['', 'socks5://127.0.0.1:1'])
        self.assertNotEqual(data['anki']['model_id'], 42)
        self.assertEqual(result['ids'], ['anki.model_id'])
        self.assertEqual(result['kept'], ['input.file', 'runtime.worker_proxies'])
        again = tools.import_settings(self.config, self.config.read_text(encoding='utf-8'))
        self.assertEqual((again['decks'], again['kept'], again['ids']), ([], [], []))  # Nothing to merge twice.


    def test_import_takes_the_deck_in_use_and_leaves_the_saved_decks_alone(self):
        from app.gui import config_doc
        text = self.config.read_text(encoding='utf-8')

        def with_decks(name, deck, decks):
            return config_doc.apply_changes(text, [{'path': ['anki', 'deck_name'], 'value': name}, {'path': ['anki', 'deck_id'], 'value': deck},
                                                   {'path': ['anki', 'saved_decks'], 'decks': decks}])
        ours = [['A', 1], ['B', 2], ['Added later', 3]]
        for file, used, listed in (
                (with_decks('B', 2, [['A', 1], ['B', 2]]), ('B', 2), dict(ours)),  # An older copy of these settings.
                (with_decks('Old name', 2, [['Old name', 2]]), ('B', 2), dict(ours)),  # The same deck by another name.
                (with_decks('A', 9, [['A', 9]]), ('A (2)', 9), {**dict(ours), 'A (2)': 9}),  # Another deck called A.
                (with_decks('New', 7, [['Other', 8]]), ('New', 7), {**dict(ours), 'Other': 8, 'New': 7})):
            self.config.write_text(with_decks('A', 1, ours), encoding='utf-8')
            tools.import_settings(self.config, file)
            anki = tomllib.loads(self.config.read_text(encoding='utf-8'))['anki']
            self.assertEqual((anki['deck_name'], anki['deck_id']), used)
            self.assertEqual(list(anki['saved_decks'].items()), list(listed.items()))

    def test_import_of_an_older_file_keeps_the_telegram_settings(self):
        import re
        here = re.sub(r'(?ms)^\[monitor\].*?(?=^\[|\Z)', '', self.config.read_text(encoding='utf-8'))
        older = here
        here += '\n[monitor]\ntest_every_minutes = 5 # Tests\nreport_every_minutes = 5\ntelegram_chat_id = "-100"\ntelegram_proxy = ""\n'
        self.config.write_text(here, encoding='utf-8')
        result = tools.import_settings(self.config, older.replace('filename_prefix = "words"', 'filename_prefix = "old"'))
        text = self.config.read_text(encoding='utf-8')
        data = tomllib.loads(text)
        self.assertEqual(data['monitor']['telegram_chat_id'], '-100')
        self.assertEqual(data['output']['filename_prefix'], 'old')
        self.assertIn('# Tests', text)
        self.assertIn('monitor', result['kept'])
        newer = text.replace('telegram_chat_id = "-100"', 'telegram_chat_id = "-200"')
        tools.import_settings(self.config, newer)  # A file with its own [monitor]: that one is used.
        self.assertEqual(tomllib.loads(self.config.read_text(encoding='utf-8'))['monitor']['telegram_chat_id'], '-200')

class TemplateTests(Folder):
    def test_template_has_the_five_columns_even_without_template_xlsx(self):
        book = openpyxl.load_workbook(io.BytesIO(tools.template_bytes(self.folder)))
        self.assertEqual([c.value for c in book.active[1]], tools.TEMPLATE_HEADERS)
        if (ROOT / 'Template.xlsx').is_file():
            shutil.copy(ROOT / 'Template.xlsx', self.folder / 'Template.xlsx')
            self.assertEqual(tools.template_bytes(self.folder), (ROOT / 'Template.xlsx').read_bytes())


class DatabaseFileTests(Folder):
    def test_create_and_open_another_database_changes_only_the_path(self):
        from app.gui.server import GuiApp
        app = GuiApp(self.config, ROOT / 'main.py')
        self.assertEqual(app.use_database(self.folder / 'english.sqlite3', create=True), 'english.sqlite3')
        self.assertEqual(app.cache().path.name, 'english.sqlite3')
        self.assertEqual(app.cache().stats()['results'], 0)
        with self.assertRaises(FileExistsError):
            app.use_database(self.folder / 'english.sqlite3', create=True)
        (self.folder / 'notes.sqlite3').write_bytes(b'not a database')
        with self.assertRaises(Exception):
            app.use_database(self.folder / 'notes.sqlite3')
        self.assertEqual(app.cache().path.name, 'english.sqlite3')
        DictionaryCache(self.folder / 'other.sqlite3').put('k', 'lexin', 'hus', '<p>house</p>', '', [], [])
        self.assertEqual(app.use_database(self.folder / 'other.sqlite3'), 'other.sqlite3')
        self.assertIn('# ', self.config.read_text(encoding='utf-8'))  # Comments are kept.


class WordListTests(Folder):
    def test_all_filtered_direct_and_form_lists(self):
        store = DictionaryCache(self.folder / 'c.sqlite3')
        store.put('k1', 'lexin', 'gå', GAA, '', docs('<ul>a</ul>'), [])
        store.put('k2', 'lexin', 'gikk', '<div class="lexin-form-note">gikk → <b>gå</b></div>' + GAA, '', [], [])
        store.put('k3', 'lexin', 'kjott', '', '', [{'not_found': True}], [])
        def words(scope, **filters):
            data, name, kind = tools.word_list(store, scope, 'csv', **filters)
            self.assertTrue(name.endswith('.csv'))
            return [row[0] for row in csv.reader(io.StringIO(data.decode('utf-8-sig')))][1:]
        self.assertEqual(sorted(words('all')), ['gikk', 'gå', 'kjott'])
        self.assertEqual(words('filtered', query='gi'), ['gikk'])
        self.assertEqual(words('direct'), ['gå'])
        self.assertIn('gikk', words('forms'))
        data, name, kind = tools.word_list(store, 'all', 'xlsx')
        sheet = openpyxl.load_workbook(io.BytesIO(data)).active
        self.assertEqual(sheet['A1'].value, 'Word')
        with self.assertRaises(ValueError):
            tools.word_list(store, 'everything')


class DictionaryTests(Folder):
    def lookup(self, status, html=''):
        class Fake:
            def __init__(self, config):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def word(self, word, sources=None, audio=True):
                return WordResult(word, 'no', 'en', (SourceResult('lexin', 'Lexin', False, status, html, 'offline'),),
                                  None, (), ())
        return Fake

    def test_online_result_is_shown_and_offline_falls_back_to_saved_entries(self):
        result = tools.lookup_word(self.config, 'hus', self.lookup('ok', '<p>house</p>'))
        self.assertEqual(result['sources'][0]['html'], '<p>house</p>')
        store = DictionaryCache(self.folder / 'c.sqlite3')
        store.put('k1', 'lexin', 'være', VARE, '', docs('<ul>v</ul>'), [])
        store.put('k2', 'lexin', 'var', VAR, '', docs('<ul>a</ul>'), [])
        result = tools.lookup_word(self.config, 'var.', self.lookup('fail'))
        self.assertEqual(result['lookup'], 'var')  # The Dictionary page marks this word.
        lexin = result['sources'][0]
        self.assertEqual((lexin['status'], lexin['offline']), ('ok', True))
        self.assertIn('careful', lexin['html'])  # "var" itself ...
        self.assertIn('var → <b>være</b>', lexin['html'])  # ... and the verb it is a form of.
        self.assertEqual(result['audio'], '')
        result = tools.lookup_word(self.config, 'ukjent', self.lookup('fail'))
        self.assertEqual(result['sources'][0]['status'], 'fail')
        self.assertEqual(tools.lookup_word(self.config, 'vaere', self.lookup('empty'))['suggestions'], ['være'])
        with self.assertRaises(ValueError):
            tools.lookup_word(self.config, '   ', self.lookup('ok'))

    def test_stop_ends_a_lookup_that_waits_for_a_dictionary(self):
        import threading
        from types import SimpleNamespace
        cancel, steps = threading.Event(), []

        class Waiting:  # A dictionary that does not answer: it checks for Skip/Stop at each step, like a source.
            def __init__(self, config):
                self._context = SimpleNamespace(skip_check=None)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def word(self, word, sources=None, audio=True):
                for step in range(1000):
                    steps.append(step)
                    if step == 3:
                        cancel.set()  # Stop pressed while the dictionary is still loading.
                    self._context.skip_check()
                raise AssertionError('not stopped')

        with self.assertRaises(tools.LookupStopped):
            tools.lookup_word(self.config, 'hus', Waiting, cancel=cancel)
        self.assertEqual(len(steps), 4)  # Ended at the next step after Stop.
        cancel.clear()
        self.assertEqual(tools.lookup_word(self.config, 'hus', self.lookup('ok', '<p>house</p>'), cancel=cancel)
                         ['sources'][0]['status'], 'ok')


if __name__ == '__main__':
    unittest.main()


class DictionaryChoiceTests(Folder):
    def test_choices_list_lexin_once_per_language_and_search_one_dictionary(self):
        choices = tools.dictionary_choices(self.config)
        ids = [c['id'] for c in choices]
        self.assertEqual(ids[:3], ['lexin:english', 'lexin:persian', 'lexin:ukrainian'])
        self.assertNotIn('images', ids)
        self.assertNotIn('oxford', ids)  # English-only dictionary; the source language is Norwegian.
        seen = {}

        class Fake:
            def __init__(self, config):
                seen['translation'] = config.section('sources')['lexin'].get('translation')

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def word(self, word, sources=None, audio=True):
                seen['sources'] = sources
                return WordResult(word, 'no', 'en', (SourceResult('lexin', 'Lexin', False, 'ok', '<p>خانه</p>'),),
                                  None, (), ())

        result = tools.lookup_word(self.config, 'hus', Fake, dictionary='lexin:persian')
        self.assertEqual((seen['sources'], seen['translation']), (['lexin'], 'persian'))
        self.assertEqual(result['sources'][0]['translation'], 'persian')
        self.assertEqual(result['other_lexins'], ['english', 'ukrainian'])  # Found just now: save the other languages.
        tools.lookup_word(self.config, 'hus', Fake, dictionary='all')
        self.assertIsNone(seen['sources'])
        cached = lambda config: type('Cached', (Fake,), {'word': lambda self, word, sources=None, audio=True: WordResult(
            word, 'no', 'en', (SourceResult('lexin', 'Lexin', False, 'ok', '<p>x</p>', cached=True),), None, (), ())})(config)
        self.assertEqual(tools.lookup_word(self.config, 'hus', cached, dictionary='lexin:english')['other_lexins'], [])
        for bad in ('lexin:german', 'images', 'nothing'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tools.lookup_word(self.config, 'hus', Fake, dictionary=bad)


class EveryLexinTests(Folder):
    def test_lexin_in_every_language_gives_one_section_each(self):
        asked = []

        class Fake:
            def __init__(self, config):
                self.config = config
                self._context = type('Context', (), {})()

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def word(self, word, sources=None, audio=True):
                asked.append((sources, audio, self.config.section('sources')['lexin']['translation'],
                              getattr(self._context, 'lexin_text_only', False)))
                return WordResult(word, 'no', 'en', (SourceResult('lexin', 'Lexin', False, 'ok', '<p>x</p>'),), None, (), ())

        result = tools.lookup_word(self.config, 'hus', Fake, dictionary='lexin:all')
        self.assertEqual([s['translation'] for s in result['sources']], ['english', 'persian', 'ukrainian'])
        self.assertEqual(asked, [(['lexin'], True, 'english', False), (['lexin'], False, 'persian', True),
                                 (['lexin'], False, 'ukrainian', True)])
        self.assertEqual(result['other_lexins'], [])  # Every language was just looked up.


class SaveOtherLexinsTests(Folder):
    def test_saves_each_language_text_only(self):
        asked = []

        class Fake:
            def __init__(self, config):
                self.config = config
                self._context = type('Context', (), {})()

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def word(self, word, sources=None, audio=True):
                asked.append((word, sources, audio, self.config.section('sources')['lexin']['translation'],
                              self._context.lexin_text_only))
                return WordResult(word, 'no', 'en', (SourceResult('lexin', 'Lexin', False, 'ok', '<p>x</p>'),), None, (), ())

        statuses = tools.save_other_lexins(self.config, 'hus', ['persian', 'ukrainian'], Fake)
        self.assertEqual(statuses, {'persian': 'ok', 'ukrainian': 'ok'})
        self.assertEqual(asked, [('hus', ['lexin'], False, 'persian', True), ('hus', ['lexin'], False, 'ukrainian', True)])
