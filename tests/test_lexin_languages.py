from contextlib import redirect_stdout
import io
import tempfile
import unittest
from pathlib import Path

from app.app_config import Config, ConfigError
from app.dictionary_cache import DictionaryCache, cache_key, key_translation, split_lexin
from app.lexin_scraper import render_lexin_entry
from app.sources import lexin_store_variant

ENTRY = ('<li><dl><dt>Bokmål</dt><dd data-type="LEM" lang="nb"><span class="grunnform">hus</span></dd></dl></li>'
         '<li><dl><dt>persisk</dt><dd lang="fa" class="urd-text">خانه</dd></dl></li>')


def entry(word):
    """ENTRY with word as its headword."""
    return ENTRY.replace('>hus<', f'>{word}<')


def config(**lexin):
    return Config(Path('config.toml'), {'language': {'source': 'no'}, 'audio': {'enabled': True},
                                        'sources': {'lexin': {'enabled': True, **lexin}}})


class LexinLanguageTests(unittest.TestCase):
    def test_entry_title_and_right_to_left_translation(self):
        html = render_lexin_entry(ENTRY, 'bokmal', translation='persian')
        self.assertIn('Lexin · Bokmål–Persian', html)
        self.assertIn('<dd class="urd-text" dir="rtl" lang="fa">', html)
        self.assertIn('Lexin · Bokmål–English', render_lexin_entry(ENTRY))
        self.assertIn('Lexin · Nynorsk–Ukrainian', render_lexin_entry(ENTRY, 'nynorsk', translation='ukrainian'))

    def test_saved_entries_of_each_language_keep_their_own_variant(self):
        for translation, variant in (('english', 'bokmal'), ('persian', 'bokmal-persian'), ('ukrainian', 'bokmal-ukrainian')):
            with self.subTest(translation=translation):
                html = render_lexin_entry(ENTRY, 'bokmal', translation=translation)
                _, _, entries = split_lexin(html, [])
                self.assertEqual(entries[0]['variant'], variant)
                self.assertEqual(lexin_store_variant('bokmal', translation), variant)

    def test_english_keys_are_unchanged_and_other_languages_get_their_own(self):
        plain = cache_key('lexin', 'hus', config())
        self.assertEqual(cache_key('lexin', 'hus', config(translation='english')), plain)
        persian = cache_key('lexin', 'hus', config(translation='persian'))
        self.assertNotEqual(persian, plain)
        self.assertEqual((key_translation(plain), key_translation(persian)), ('english', 'persian'))
        self.assertEqual(key_translation('not json'), 'english')

    def test_search_rows_say_the_language(self):
        with tempfile.TemporaryDirectory() as folder:
            store = DictionaryCache(Path(folder) / 'c.sqlite3')
            store.put(cache_key('lexin', 'hus', config()), 'lexin', 'hus', render_lexin_entry(ENTRY), '', [], [])
            store.put(cache_key('lexin', 'hus', config(translation='persian')), 'lexin', 'hus',
                      render_lexin_entry(ENTRY, translation='persian'), '', [], [])
            rows = store.search('hus', 'lexin')['rows']
            self.assertEqual(sorted(r['translation'] for r in rows), ['english', 'persian'])
            # The form index and offline answers of one language never use the other's entries.
            self.assertIn('خانه', store.offline_answer('hus', 'bokmal-persian'))
            self.assertNotIn('Persian', store.offline_answer('hus', 'bokmal'))

            # The overview counts each Lexin language on its own row; "recheck not found" can take one.
            store.put(cache_key('lexin', 'kjott', config(translation='persian')), 'lexin', 'kjott', '', '', [{'not_found': True}], [])
            store.put(cache_key('lexin', 'kjott', config()), 'lexin', 'kjott', '', '', [{'not_found': True}], [])
            rows = {s['translation']: s for s in store.stats()['sources']}
            self.assertEqual((rows['english']['results'], rows['persian']['results'], rows['persian']['not_found']), (2, 2, 1))
            self.assertGreater(rows['persian']['text_bytes'], 0)
            self.assertEqual(store.delete_not_found('lexin', 'persian'), 1)
            self.assertEqual(store.search('kjott', 'lexin')['rows'][0]['translation'], 'english')

    def test_config_accepts_only_known_languages(self):
        import tomlkit
        from app.app_config import load_config
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            for value, ok in (('persian', True), ('ukrainian', True), ('english', True), ('german', False)):
                doc = tomlkit.parse((root / 'config.toml').read_text(encoding='utf-8'))
                doc['sources']['lexin']['translation'] = value
                path = Path(folder) / 'config.toml'
                path.write_text(tomlkit.dumps(doc), encoding='utf-8')
                with self.subTest(value=value):
                    if ok:
                        self.assertEqual(load_config(path, check_files=False).section('sources')['lexin']['translation'], value)
                    else:
                        self.assertRaises(ConfigError, load_config, path, False)


class FetchLexinTests(unittest.TestCase):
    def test_saves_main_lexin_words_in_another_language_text_only_and_resumes(self):
        import tomlkit
        from unittest import mock
        import main
        from app import api
        from app.api import SourceResult, WordResult
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            doc = tomlkit.parse((root / 'config.toml').read_text(encoding='utf-8'))
            doc['dictionary_cache']['path'] = str(Path(folder) / 'c.sqlite3')
            doc['runtime']['word_delay_seconds'] = 0
            path = Path(folder) / 'config.toml'
            path.write_text(tomlkit.dumps(doc), encoding='utf-8')
            loaded = main.load_config(path, check_files=False)
            store = DictionaryCache(Path(folder) / 'c.sqlite3')
            for word in ('hus', 'bil'):
                store.put(cache_key('lexin', word, loaded), 'lexin', word, render_lexin_entry(entry(word)), '', [], [])
            store.put(cache_key('lexin', 'kjott', loaded), 'lexin', 'kjott', '', '', [{'not_found': True}], [])
            persian = main.load_config(path, check_files=False)
            persian.data['sources']['lexin']['translation'] = 'persian'
            store.put(cache_key('lexin', 'bil', persian), 'lexin', 'bil', render_lexin_entry(entry('bil'), translation='persian'), '', [], [])
            # husene is an inflected form: its result shows hus's entry, so only the base word hus is fetched.
            store.put(cache_key('lexin', 'husene', loaded), 'lexin', 'husene', render_lexin_entry(entry('hus')), '', [], [])
            asked = []

            class Fake:
                def __init__(self, config, **options):
                    self.config = config
                    self._context = type('Context', (), {})()

                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

                def word(self, word, sources=None, audio=True):
                    asked.append((word, sources, audio, self.config.section('sources')['lexin']['translation'],
                                  getattr(self._context, 'lexin_text_only', False)))
                    return WordResult(word, 'no', 'en', (SourceResult('lexin', 'Lexin', False, 'ok', '<p>x</p>'),),
                                      None, (), ())

            with mock.patch.object(api, 'Lookup', Fake):
                self.assertEqual(main.fetch_lexin(path, 'persian'), 0)
            # bil is already saved in Persian, kjott is not in Lexin, husene is a form of hus: only hus, text only.
            self.assertEqual(asked, [('hus', ['lexin'], False, 'persian', True)])
            with self.assertRaises(main.ConfigError):
                main.fetch_lexin(path, 'english')

            # Fetch again of the Persian result: only the Persian one is forgotten and fetched again.
            asked.clear()
            with mock.patch.object(api, 'Lookup', Fake):
                main.refresh_word(path, 'bil', 'lexin', 'persian')
            rows = store.search('bil', 'lexin')['rows']
            self.assertEqual([r['translation'] for r in rows], ['english'])
            self.assertEqual(asked[0][3], 'persian')

    def test_stops_when_lexin_cannot_be_reached(self):
        import tomlkit
        from unittest import mock
        import main
        from app import api
        from app.api import SourceResult, WordResult
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            doc = tomlkit.parse((root / 'config.toml').read_text(encoding='utf-8'))
            doc['dictionary_cache']['path'] = str(Path(folder) / 'c.sqlite3')
            doc['runtime']['word_delay_seconds'] = 0
            path = Path(folder) / 'config.toml'
            path.write_text(tomlkit.dumps(doc), encoding='utf-8')
            loaded = main.load_config(path, check_files=False)
            store = DictionaryCache(Path(folder) / 'c.sqlite3')
            words = [f'ord{n}' for n in range(main.MAX_FAILS_IN_ROW + 5)]
            for word in words:
                store.put(cache_key('lexin', word, loaded), 'lexin', word, render_lexin_entry(entry(word)), '', [], [])
            asked = []

            class Offline:
                def __init__(self, config, **options):
                    self._context = type('Context', (), {})()

                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

                def word(self, word, sources=None, audio=True):
                    asked.append(word)
                    return WordResult(word, 'no', 'en', (SourceResult('lexin', 'Lexin', False, 'fail', '', 'ERR_INTERNET'),),
                                      None, (), ())

            with mock.patch.object(api, 'Lookup', Offline):
                self.assertEqual(main.fetch_lexin(path, 'ukrainian'), 1)
            self.assertEqual(len(asked), main.MAX_FAILS_IN_ROW)
            self.assertEqual({r['translation'] for r in store.search(source='lexin', limit=100)['rows']}, {'english'})

    def test_parallel_workers_ask_each_word_once(self):
        import tomlkit
        from unittest import mock
        import main
        from app import api
        from app.api import SourceResult, WordResult
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            doc = tomlkit.parse((root / 'config.toml').read_text(encoding='utf-8'))
            doc['dictionary_cache']['path'] = str(Path(folder) / 'c.sqlite3')
            doc['runtime']['word_delay_seconds'] = 0
            doc['runtime']['parallel_lookups'] = 3
            path = Path(folder) / 'config.toml'
            path.write_text(tomlkit.dumps(doc), encoding='utf-8')
            loaded = main.load_config(path, check_files=False)
            store = DictionaryCache(Path(folder) / 'c.sqlite3')
            words = [f'ord{n}' for n in range(9)]
            for word in words:
                store.put(cache_key('lexin', word, loaded), 'lexin', word, render_lexin_entry(entry(word)), '', [], [])
            asked, lookups = [], []

            class Fake:
                def __init__(self, config, **options):
                    lookups.append(options.get('context_factory'))
                    self._context = type('Context', (), {})()

                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

                def word(self, word, sources=None, audio=True):
                    asked.append(word)
                    return WordResult(word, 'no', 'en', (SourceResult('lexin', 'Lexin', False, 'ok', '<p>x</p>'),), None, (), ())

            with mock.patch.object(api, 'Lookup', Fake):
                self.assertEqual(main.fetch_lexin(path, 'persian'), 0)
            self.assertEqual(sorted(asked), sorted(words))
            self.assertEqual(len(lookups), 3)  # One browser per worker.

            # Fewer workers close their browsers; asked for again, new ones start. Each word still once.
            store.delete_source('lexin')
            words = [f'ord{n}' for n in range(40)]
            for word in words:
                store.put(cache_key('lexin', word, loaded), 'lexin', word, render_lexin_entry(entry(word)), '', [], [])
            asked.clear(), lookups.clear()
            counts = iter([3] * 2 + [1] * 4)
            slow = Fake.word

            def word(self, word, sources=None, audio=True):
                import time
                time.sleep(0.1)
                return slow(self, word, sources, audio)

            with mock.patch.object(api, 'Lookup', Fake), mock.patch.object(Fake, 'word', word),                     mock.patch('app.parallel.requested_workers', lambda n: next(counts, 2)),                     redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main.fetch_lexin(path, 'persian'), 0)
            self.assertEqual(sorted(asked), sorted(words))
            self.assertIn('Worker 3 closed', out.getvalue())
            self.assertGreaterEqual(len(lookups), 4)  # Worker 2 started again after it was closed.


if __name__ == '__main__':
    unittest.main()
