import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from app.app_config import Config, ConfigError, load_config
from app.parallel import (WORKERS_FILE_ENV, LiveProxies, Prefetcher, apply_proxy, requested_workers, shown_proxy,
                          switch_proxy, worker_count, worker_proxy)

ROOT = Path(__file__).resolve().parents[1]


def config(**runtime):
    return Config(Path('config.toml'), {'runtime': {'word_delay_seconds': 0, **runtime}})


class Context:
    def __init__(self, _config=None):
        self.errors, self.closed, self.proxy = [], False, ''
        self.session = type('Session', (), {'proxies': {}})()

    def close(self):
        self.closed = True


class ProxyTests(unittest.TestCase):
    def test_proxies_saved_during_a_run_are_read_again(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.toml'
            path.write_text('[runtime]\nworker_proxies = ["", "socks5://127.0.0.1:10808"]\n', encoding='utf-8')
            live = LiveProxies(Config(path, {'runtime': {'worker_proxies': ['', 'socks5://127.0.0.1:10808']}}))
            self.assertEqual([live.proxy(n) for n in range(3)], ['', 'socks5://127.0.0.1:10808', ''])
            path.write_text('[runtime]\nworker_proxies = ["http://127.0.0.1:10809"]\n', encoding='utf-8')
            os.utime(path, ns=(1, 1))  # Changed on disk (a whole-second clock may not tick between writes).
            self.assertEqual([live.proxy(n) for n in range(2)], ['http://127.0.0.1:10809', ''])
            path.write_text('[runtime]\nworker_proxies = ["ftp://x:1"]\n', encoding='utf-8')  # Wrong: kept.
            os.utime(path, ns=(2, 2))
            self.assertEqual(live.proxy(0), 'http://127.0.0.1:10809')

    def test_switch_proxy_changes_downloads_and_restarts_the_browser(self):
        context = apply_proxy(Context(), 'socks5://127.0.0.1:10808')
        context.browser, context.playwright = mock.Mock(), mock.Mock()
        browser, playwright = context.browser, context.playwright
        switch_proxy(context, '')
        self.assertEqual((context.proxy, context.session.proxies), ('', {}))
        browser.close.assert_called_once()
        playwright.stop.assert_called_once()
        self.assertIsNone(context.browser)

    def test_proxies_per_worker(self):
        settings = config(worker_proxies=['', 'socks5://127.0.0.1:10808', 'http://user:pw@10.0.0.2:8080'])
        self.assertEqual([worker_proxy(settings, n) for n in range(4)],
                         ['', 'socks5://127.0.0.1:10808', 'http://user:pw@10.0.0.2:8080', ''])
        context = apply_proxy(Context(), 'socks5://127.0.0.1:10808')
        self.assertEqual(context.session.proxies['https'], 'socks5h://127.0.0.1:10808')  # DNS through the proxy too.
        self.assertEqual(apply_proxy(Context(), '').session.proxies, {})
        self.assertEqual(shown_proxy('http://user:pw@10.0.0.2:8080'), '10.0.0.2:8080')  # Never print a password.
        self.assertEqual(shown_proxy(''), 'direct')

    def test_worker_count_is_one_to_five_and_can_change_during_a_run(self):
        self.assertEqual(worker_count(config()), 1)
        self.assertEqual(worker_count(config(parallel_lookups=9)), 5)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'workers'
            with mock.patch.dict(os.environ, {WORKERS_FILE_ENV: str(path)}):
                self.assertEqual(requested_workers(2), 2)  # Nothing asked for yet.
                path.write_text('3', encoding='utf-8')
                self.assertEqual(requested_workers(1), 3)
                path.write_text('7', encoding='utf-8')
                self.assertEqual(requested_workers(1), 5)

    def test_settings_are_checked(self):
        import tomlkit
        with tempfile.TemporaryDirectory() as folder:
            for runtime, ok in (({'parallel_lookups': 5, 'worker_proxies': ['', '', '', '', 'socks5://127.0.0.1:1080']}, True),
                                ({'parallel_lookups': 6}, False), ({'parallel_lookups': True}, False),
                                ({'worker_proxies': ['ftp://x:1']}, False), ({'worker_proxies': [''] * 6}, False)):
                with self.subTest(runtime=runtime):
                    doc = tomlkit.parse((ROOT / 'config.toml').read_text(encoding='utf-8'))
                    doc['input']['file'] = str(ROOT / 'config.toml')
                    for key, value in runtime.items():
                        doc['runtime'][key] = value
                    path = Path(folder) / 'config.toml'
                    path.write_text(tomlkit.dumps(doc), encoding='utf-8')
                    if ok:
                        load_config(path, check_files=False)
                    else:
                        with self.assertRaises(ConfigError):
                            load_config(path, check_files=False)


class ProxyTestButtonTests(unittest.TestCase):
    def test_reaches_lexin_through_the_proxy_and_reports_failures(self):
        import requests
        from app.gui.tools import test_proxy
        response = mock.Mock(status_code=200)
        with mock.patch('requests.get', return_value=response) as get:
            self.assertTrue(test_proxy('socks5://127.0.0.1:10808')['ok'])
        self.assertEqual(get.call_args.kwargs['proxies'], {'http': 'socks5h://127.0.0.1:10808',
                                                           'https': 'socks5h://127.0.0.1:10808'})
        with mock.patch('requests.get', side_effect=requests.ConnectionError('refused')):
            result = test_proxy('http://127.0.0.1:9')
        self.assertEqual((result['ok'], result['error']), (False, 'Lexin: refused'))
        with mock.patch('requests.get', return_value=response) as get:
            test_proxy('')
        self.assertEqual(get.call_args.kwargs['proxies'], {})  # Direct.
        with self.assertRaises(ValueError):
            test_proxy('ftp://127.0.0.1:21')

    def test_opens_the_dictionaries_that_are_on(self):
        import tomlkit
        from app.gui.tools import test_proxy
        with tempfile.TemporaryDirectory() as folder:
            doc = tomlkit.parse((ROOT / 'config.toml').read_text(encoding='utf-8'))
            doc['language']['source'] = 'en'
            for name, source in doc['sources'].items():
                if hasattr(source, 'get') and 'enabled' in source:
                    source['enabled'] = name in ('fastdic', 'oxford', 'lexin')  # Lexin is not for English.
            path = Path(folder) / 'config.toml'
            path.write_text(tomlkit.dumps(doc), encoding='utf-8')
            answers = {'https://fastdic.com/': mock.Mock(status_code=429),
                       'https://www.oxfordlearnersdictionaries.com/': mock.Mock(status_code=200)}
            with mock.patch('requests.get', side_effect=lambda url, **kw: answers[url]):
                result = test_proxy('', path)
        self.assertEqual(sorted((s['title'], s['ok'], s['error']) for s in result['sites']),
                         [('Fastdic', False, 'HTTP 429 (too many requests)'), ("Oxford Learner's Dictionary", True, '')])
        self.assertEqual(result['error'], 'Fastdic: HTTP 429 (too many requests)')


class PrefetcherTests(unittest.TestCase):
    def test_helpers_look_ahead_and_every_word_is_looked_up_once(self):
        items = [(n, f'ord{n}') for n in range(1, 13)]
        looked_up, contexts, lock = [], [], threading.Lock()

        def factory(_config):
            context = Context()
            contexts.append(context)
            return context

        def lookup(context, number, word):
            with lock:
                looked_up.append(word)

        prefetcher = Prefetcher(config(worker_proxies=['', 'socks5://127.0.0.1:1', '']), items, lookup, factory, 3,
                                log=lambda *a, **k: None)
        by_run = []
        for index, (number, word) in enumerate(items):
            pending = prefetcher.claim(index)
            if pending is None:
                by_run.append(word)
                lookup(None, number, word)
            else:
                self.assertTrue(pending.wait(5))
        prefetcher.close(5)
        self.assertEqual(sorted(looked_up, key=lambda w: int(w[3:])), [w for _, w in items])  # Each word once.
        self.assertEqual(len(contexts), 2)  # Workers 2 and 3; the run is worker 1.
        self.assertTrue(all(c.closed for c in contexts))
        self.assertEqual(sorted(c.proxy for c in contexts), ['', 'socks5://127.0.0.1:1'])

    def test_helper_of_names_the_worker_that_asked_a_dictionary(self):
        items = [(1, 'a'), (2, 'b'), (3, 'c')]
        prefetcher = Prefetcher(config(worker_proxies=['', 'socks5://u:p@127.0.0.1:10808']), items,
                                lambda context, number, word: word != 'c', lambda c: Context(), 2,
                                log=lambda *a, **k: None)
        self.assertIsNone(prefetcher.claim(0))
        for _ in range(100):  # Let the helper take words 2 and 3 before the run gets there.
            if 2 in prefetcher.claimed:
                break
            threading.Event().wait(0.05)
        for index in (1, 2):
            self.assertTrue(prefetcher.claim(index).wait(5))
        prefetcher.close(5)
        self.assertEqual(prefetcher.helper_of(0), '')  # The run looked it up itself.
        self.assertEqual(prefetcher.helper_of(1), 'worker 2 (127.0.0.1:10808)')  # No password shown.
        self.assertEqual(prefetcher.helper_of(2), '')  # Everything was saved: nobody asked a site.

    def test_helper_of_names_the_proxy_saved_during_the_run(self):
        """A worker with no proxy when the run started, given one in the settings during the run: the log
        names the proxy it really used for each word, not the one config.toml had at the start."""
        import tomlkit
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.toml'
            path.write_text(tomlkit.dumps({'runtime': {'worker_proxies': ['']}}), encoding='utf-8')
            cfg = Config(path, {'runtime': {'word_delay_seconds': 0, 'worker_proxies': ['']}})
            gate = threading.Event()

            def lookup(context, number, word):
                if word == 'b':
                    gate.wait(5)  # The helper is on b while the settings are saved.
                return True
            prefetcher = Prefetcher(cfg, [(1, 'a'), (2, 'b'), (3, 'c')], lookup, lambda c: Context(), 2,
                                    log=lambda *a, **k: None)
            self.assertIsNone(prefetcher.claim(0))
            for _ in range(100):
                if 1 in prefetcher.claimed:
                    break
                threading.Event().wait(0.05)
            path.write_text(tomlkit.dumps({'runtime': {'worker_proxies': ['', 'socks5://127.0.0.1:10811']}}),
                            encoding='utf-8')
            os.utime(path, ns=(10**18, 10**18))  # Surely another modification time than before.
            gate.set()
            self.assertTrue(prefetcher.claim(1).wait(5))
            for _ in range(100):  # Let the helper take c too (with the new proxy).
                if 2 in prefetcher.claimed:
                    break
                threading.Event().wait(0.05)
            pending = prefetcher.claim(2)
            prefetcher.close(5)
            self.assertIsNotNone(pending)
        self.assertEqual(prefetcher.helper_of(1), 'worker 2 (direct)')
        self.assertEqual(prefetcher.helper_of(2), 'worker 2 (socks5://127.0.0.1:10811)')

    def test_the_run_looks_the_next_free_word_up_while_it_waits(self):
        items = [(1, 'a'), (2, 'b'), (3, 'c')]
        gate, by = threading.Event(), {}
        run_context = Context()

        def lookup(context, number, word):
            if context is not run_context and word == 'b':
                gate.wait(5)  # The helper is slow with b.
            by[word] = 'run' if context is run_context else 'helper'
            context.errors.append({'word': word})
            if context is run_context:
                gate.set()
            return True

        prefetcher = Prefetcher(config(), items, lookup, lambda c: Context(), 2, log=lambda *a, **k: None)
        self.assertIsNone(prefetcher.claim(0))
        for _ in range(100):
            if 1 in prefetcher.claimed:
                break
            threading.Event().wait(0.05)
        pending = prefetcher.claim(1)
        while not pending.is_set():
            if not prefetcher.help_once(run_context):
                pending.wait(0.25)
        prefetcher.close(5)
        self.assertEqual(by, {'b': 'helper', 'c': 'run'})
        self.assertEqual(prefetcher.helper_of(2), 'worker 1 (direct)')
        self.assertEqual(run_context.errors, [])  # Its errors are not the current word's.

    def test_fewer_workers_close_their_browsers_and_can_come_back(self):
        created = []

        def factory(_config):
            created.append(Context())
            return created[-1]

        def wait_for(condition):
            for _ in range(200):
                if condition():
                    return True
                threading.Event().wait(0.02)
            return False

        prefetcher = Prefetcher(config(), [(n, str(n)) for n in range(1, 200)], lambda *a: True, factory, 3,
                                log=lambda *a, **k: None)
        self.assertTrue(wait_for(lambda: len(created) == 2))
        prefetcher.resize(1)
        self.assertTrue(wait_for(lambda: all(c.closed for c in created) and not prefetcher.threads))
        prefetcher.resize(2)
        self.assertTrue(wait_for(lambda: len(created) == 3))
        self.assertFalse(created[-1].closed)
        prefetcher.close(5)
        self.assertTrue(created[-1].closed)

    def test_one_worker_starts_no_helpers_and_more_can_be_added(self):
        created = []
        prefetcher = Prefetcher(config(), [(1, 'a'), (2, 'b')], lambda *a: None,
                                lambda c: created.append(Context()) or created[-1], 1, log=lambda *a, **k: None)
        self.assertIsNone(prefetcher.claim(0))
        self.assertEqual(created, [])
        prefetcher.resize(2)
        prefetcher.close(5)
        self.assertEqual(len(created), 1)


class NotFoundRecordingsTests(unittest.TestCase):
    def test_finds_only_unreferenced_recordings_of_words_no_dictionary_has(self):
        import tomlkit
        from app.dictionary_cache import DictionaryCache
        from app.gui.tools import not_found_recordings
        from app.lexin_scraper import audio_filename
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            doc = tomlkit.parse((ROOT / 'config.toml').read_text(encoding='utf-8'))
            doc['language']['source'] = 'no'
            doc['audio']['directory'] = str(folder / 'Audio')
            doc['dictionary_cache']['path'] = str(folder / 'cache.sqlite3')
            (folder / 'config.toml').write_text(tomlkit.dumps(doc), encoding='utf-8')
            audio = folder / 'Audio' / 'cache'  # Audio/<database name>
            audio.mkdir(parents=True)
            store = DictionaryCache(folder / 'cache.sqlite3')
            store.put('k1', 'lexin', 'hus', '<p>house</p>', '', [], [])
            store.put('k2', 'lexin', 'xyzq', '', '', [{'not_found': True}], [])
            store.put('k3', 'lexin', 'qwer', '', '', [{'not_found': True}], [])
            store.put('k4', 'oxford', 'hus', '', '', [], [])
            kept_by_entry = audio_filename('qwer', 'google_tts', 'no')
            store.put('k5', 'glosbe', 'qwer', '', f'[sound:{kept_by_entry}]', [], [])
            store.put('k6', 'lexin', 'har vasket', '', '', [{'not_found': True}], [])
            table_audio = audio_filename('har vasket', 'google_tts', 'no')  # A Lexin word-form table plays it.
            import sqlite3
            raw = sqlite3.connect(folder / 'cache.sqlite3')
            with raw:
                raw.execute('INSERT INTO entry_media VALUES(?,?,?,?)', ('e1', table_audio, 'audio', 'd1'))
            raw.close()
            names = {w: audio_filename(w, 'google_tts', 'no') for w in ('hus', 'xyzq')}
            for name in [*names.values(), kept_by_entry, table_audio]:
                (audio / name).write_bytes(b'mp3!')
            found = not_found_recordings(folder / 'config.toml')
            self.assertEqual((found['count'], found['bytes'], found['deleted']), (1, 4, 0))
            self.assertEqual(found['examples'], [names['xyzq']])
            self.assertTrue((audio / names['xyzq']).exists())  # Only a preview.
            self.assertEqual(not_found_recordings(folder / 'config.toml', delete=True)['deleted'], 1)
            self.assertEqual(sorted(p.name for p in audio.iterdir()), sorted([names['hus'], kept_by_entry, table_audio]))


class BaseWordsTests(unittest.TestCase):
    def test_each_lexin_base_word_once_whatever_the_language(self):
        from app.dictionary_cache import DictionaryCache
        from app.gui.tools import word_list
        from app.lexin_scraper import render_lexin_entry
        entry = ('<li><dl><dt>Bokmål</dt><dd data-type="LEM" lang="nb"><span class="grunnform">{}</span></dd></dl></li>'
                 '<li><dl><dt>engelsk</dt><dd lang="en">x</dd></dl></li>')
        with tempfile.TemporaryDirectory() as folder:
            store = DictionaryCache(Path(folder) / 'c.sqlite3')
            store.put('k1', 'lexin', 'hus', render_lexin_entry(entry.format('hus')), '', [], [])
            store.put('k2', 'lexin', 'husene', render_lexin_entry(entry.format('hus')), '', [], [])
            store.put('k3', 'lexin', 'hus', render_lexin_entry(entry.format('hus'), translation='ukrainian'), '', [], [])
            store.put('k4', 'lexin', 'bil', render_lexin_entry(entry.format('bil')), '', [], [])
            store.put('k5', 'lexin', 'xyz', '', '', [{'not_found': True}], [])
            self.assertEqual([(b['word'], sorted(b['translations'])) for b in store.base_words()],
                             [('bil', ['english']), ('hus', ['english', 'ukrainian'])])
            data, name, _ = word_list(store, 'bases', 'csv')
            self.assertIn('words_bases_', name)
            self.assertEqual(data.decode('utf-8-sig').splitlines(),
                             ['Word,Variant,Lexin languages', 'bil,bokmal,english', 'hus,bokmal,"english, ukrainian"'])


class LanguageMismatchTests(unittest.TestCase):
    def test_a_run_with_only_dictionaries_for_another_language_stops_with_a_clear_error(self):
        import main
        records = [{'Words': 'arise', 'Kind': 'normal'}]
        settings = Config(Path('config.toml'), {'language': {'source': 'no'}, 'sources': {
            'oxford': {'enabled': True}, 'lexin': {'enabled': False}}})
        message = main.language_mismatch(settings, records)
        self.assertIn('language.source = "no"', message)
        self.assertIn('oxford needs en', message)
        settings.data['language']['source'] = 'en'
        self.assertEqual(main.language_mismatch(settings, records), '')
        settings.data['language']['source'] = 'no'
        self.assertEqual(main.language_mismatch(settings, [{'Words': 'x', 'Kind': 'gap'}]), '')  # Exercises only.


if __name__ == '__main__':
    unittest.main()


class SaveDuringRunTests(unittest.TestCase):
    def test_only_the_parallel_lookups_card_can_be_saved_during_a_run(self):
        from types import SimpleNamespace
        from app.gui.server import workers_only
        run, check = SimpleNamespace(kind='run'), SimpleNamespace(kind='check')
        count = {'path': ['runtime', 'parallel_lookups'], 'value': 4}
        proxies = {'path': ['runtime', 'worker_proxies'], 'value': ['', 'socks5://127.0.0.1:10808']}
        self.assertTrue(workers_only(run, [count, proxies], {}))
        self.assertFalse(workers_only(check, [count], {}))
        self.assertFalse(workers_only(run, [count, {'path': ['runtime', 'headless'], 'value': True}], {}))
        self.assertFalse(workers_only(run, [count], {'sources_order': ['lexin']}))
        self.assertFalse(workers_only(run, [], {}))
