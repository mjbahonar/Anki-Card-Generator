"""Rare paths found in the review of v5.33.1: second tries, Stop, parallel workers, proxies with a password, odd cells."""
from collections import Counter
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import main
from app.app_config import load_config
from app.dictionary_cache import DictionaryCache
from tests import test_skip

ROOT = Path(__file__).resolve().parents[1]


class SecondTryTests(test_skip.RunTests):
    def lookup(self, second):
        asked = Counter()

        def lookup(name, word, number, ctx):
            asked[name, word] += word == 'båt'
            if word == 'båt':
                if asked[name, word] == 1:
                    raise TimeoutError('HTTP 429')
                return second()
            return f'<p>{word}</p>'
        return lookup

    def test_a_word_the_second_try_does_not_find_is_left_out(self):
        _, words, context, log = self.run_words(self.lookup(lambda: ''))
        self.assertEqual(words, ['hus', 'bil', 'tog'])
        self.assertIn('not in this dictionary (second try)', log)
        self.assertNotIn('failed again', log)
        self.assertTrue(any(e['source'] == 'not_found' and e['word'] == 'båt' for e in context.errors))

    def test_it_stays_when_such_words_are_kept(self):
        self.doc['output']['skip_not_found'] = False
        self.assertEqual(self.run_words(self.lookup(lambda: ''))[1], ['hus', 'bil', 'båt', 'tog'])

    def test_it_stays_when_the_second_try_fails_too(self):
        def fail():
            raise TimeoutError('HTTP 429')
        _, words, _, log = self.run_words(self.lookup(fail))
        self.assertEqual(words, ['hus', 'bil', 'båt', 'tog'])
        self.assertIn('failed again', log)

    def test_stop_before_an_answer_leaves_no_blank_card(self):
        def lookup(name, word, number, ctx):
            if word == 'båt':
                raise KeyboardInterrupt
            return f'<p>{word}</p>'
        with self.assertRaises(StopIteration):  # The helper looks for a finished run's file.
            self.run_words(lookup)
        saved = json.loads(next((self.folder / 'out').glob('*_partial.json')).read_text(encoding='utf-8'))
        self.assertEqual([row['Words'] for row in saved['words']], ['hus', 'bil'])


# The base class's own tests belong to tests.test_skip.
for _name in [n for n in dir(test_skip.RunTests) if n.startswith('test_')]:
    setattr(SecondTryTests, _name, None)


class FolderTests(unittest.TestCase):
    def setUp(self):
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.store = DictionaryCache(self.folder / 'dict.sqlite3')

    def test_search_ignores_the_case_of_norwegian_letters(self):
        self.store.put('1', 'oxford', 'åpne_1%', '<p>x</p>', '', [], [])
        for query, total in (('ÅPNE', 1), ('Åp', 1), ('_1%', 1), ('å%e', 0), ('ø', 0)):
            self.assertEqual(self.store.search(query)['total'], total, query)

    def test_several_workers_can_restore_the_same_recording(self):
        data = os.urandom(300_000)
        for number in range(6):
            self.store.put(str(number), 'oxford', f'w{number}', '<p>x</p>', '', [], [('same.mp3', 'audio', data)])

        class Context:
            audio_dir = images_dir = self.folder / 'Audio'

            def register_media(self, path):
                pass
        problems = []
        for _ in range(5):
            (Context.audio_dir / 'same.mp3').unlink(missing_ok=True)
            barrier = threading.Barrier(6)

            def restore(number):
                barrier.wait()
                try:
                    if self.store.get(str(number), Context()) is None:
                        problems.append('nothing')
                except Exception as exc:
                    problems.append(repr(exc))
            threads = [threading.Thread(target=restore, args=(n,)) for n in range(6)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual((Context.audio_dir / 'same.mp3').read_bytes(), data)
        self.assertEqual(problems, [])
        self.assertEqual([p.name for p in Context.audio_dir.iterdir()], ['same.mp3'])

    def test_the_workbook_keeps_odd_texts_as_text(self):
        import openpyxl
        import pandas as pd
        with redirect_stdout(io.StringIO()) as out:
            main.write_xlsx(pd.DataFrame([{'Words': 'a\x0bb', 'Meaning': '=1+1', 'Info': 'x' * 40_000}]), self.folder / 'a.xlsx')
        cells = openpyxl.load_workbook(self.folder / 'a.xlsx').active[2]
        self.assertEqual([(c.value[:9], c.data_type) for c in cells], [('ab', 's'), ('=1+1', 's'), ('x' * 9, 's')])
        self.assertIn('1 text(s) are longer', out.getvalue())

    def test_a_cell_with_a_gradient_is_read(self):
        import openpyxl
        from openpyxl.styles import Font, GradientFill
        from app import api
        book = openpyxl.Workbook()
        cell = book.active['A1']
        cell.value, cell.font, cell.fill = 'x', Font(bold=True), GradientFill(stop=('FF0000', '00FF00'))
        book.save(self.folder / 'g.xlsx')
        self.assertIn('font-weight: 700', api.excel_formatted_cells(self.folder / 'g.xlsx', 0, 0, {1: 'x'})[1])

    def refresh(self, answer, source='oxford'):
        import tomlkit
        doc = tomlkit.parse((ROOT / 'config.toml').read_text(encoding='utf-8'))
        doc['language']['source'] = 'en'
        doc['dictionary_cache']['path'] = 'dict.sqlite3'
        doc['audio']['directory'] = 'Audio'
        for name, options in doc['sources'].items():
            options['enabled'] = name == 'oxford'
        (self.folder / 'config.toml').write_text(tomlkit.dumps(doc), encoding='utf-8')
        self.store.put('old', source, 'house', '<p>old</p>', '', [], [])
        with patch('app.oxford_scraper.oxford_content', side_effect=answer), redirect_stdout(io.StringIO()) as out:
            code = main.refresh_word(self.folder / 'config.toml', 'house', source)
        return code, [r['key'] for r in self.store.search('house')['rows']], out.getvalue()

    def test_fetch_again_keeps_the_saved_result_when_the_site_cannot_be_reached(self):
        code, keys, log = self.refresh(ConnectionError('offline'))
        self.assertEqual((code, keys), (1, ['old']))
        self.assertIn('Kept the saved result of oxford', log)

    def test_fetch_again_replaces_the_saved_result(self):
        code, keys, log = self.refresh(lambda word, ctx: '<div class="dict-v2">new</div>')
        self.assertEqual((code, len(keys)), (0, 1))
        self.assertNotEqual(keys, ['old'])
        self.assertIn('Removed 1 cached results', log)

    def test_fetch_again_of_a_dictionary_that_is_off_changes_nothing(self):
        self.assertEqual(self.refresh(ConnectionError('not asked'), 'cambridge')[:2], (0, ['old']))


class WorkerTests(unittest.TestCase):
    def test_a_worker_asked_for_again_takes_the_last_failed_word(self):
        class Lookup:
            def __init__(self, config, context_factory=None):
                self._context = type('Context', (), {'proxy': ''})()

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                pass

        class NoStop(Lookup):
            def __init__(self):
                pass

            def check(self):
                pass
        config = load_config(ROOT / 'config.toml', check_files=False)
        config.data['runtime'].update(parallel_lookups=2, worker_proxies=[], word_delay_seconds=0)
        wanted, asked, closed = [2], [], threading.Event()

        def fetch(lookup, word):
            asked.append(word)
            if word == 'a':  # Worker 1, until worker 2 (busy with "b" meanwhile) is closed.
                wanted[0] = 1
                closed.wait(10)
            elif word == 'b':
                time.sleep(0.7)
            elif asked.count('last') == 1:  # The last word fails while worker 2 is asked for again.
                wanted[0] = 2
                time.sleep(0.6)
                return 'fail', 'x', True
            return 'ok', '', True

        def shown(*args, **kwargs):
            if 'closed' in str(args[0]):
                closed.set()
        result = []
        with patch('app.parallel.requested_workers', side_effect=lambda default: wanted[0]), patch('app.api.Lookup', Lookup), \
                patch('main.StopRequest', NoStop), patch('builtins.print', side_effect=shown):
            thread = threading.Thread(target=lambda: result.append(main.fetch_each(config, ['a', 'b', 'last'], fetch)), daemon=True)
            thread.start()
            thread.join(20)
        self.assertFalse(thread.is_alive(), 'waits forever')
        self.assertEqual(result, [(0, Counter(ok=3))])

    def test_the_browser_gets_a_proxys_password_apart(self):
        from app.parallel import browser_proxy
        self.assertEqual(browser_proxy('socks5://127.0.0.1:10808'), {'server': 'socks5://127.0.0.1:10808'})
        self.assertEqual(browser_proxy('http://us%20er:p%40ss@host:80'),
                         {'server': 'http://host:80', 'username': 'us er', 'password': 'p@ss'})
        with self.assertRaisesRegex(ValueError, 'SOCKS5 proxy with a password'):
            browser_proxy('socks5://u:p@host:80')

    def test_the_report_shows_the_dictionaries_of_reverse_cards(self):
        from datetime import datetime
        from app.run_report import build_html, summarize, word_outcomes
        words = [{'number': 1, 'word': 'lese', 'kind': 'reverse', 'audio': True, 'saved': True, 'note': '', 'sources': {
            'lexin': {'status': 'FAIL', 'detail': 'HTTP 429', 'cached': False, 'not_found': False}}}]
        outcomes = word_outcomes(words, [{'Kind': 'reverse', 'lexin': ''}], ['lexin'])
        page = build_html(load_config(ROOT / 'config.toml', check_files=False), summarize(outcomes, ['lexin'], [], []), outcomes,
                          ['lexin'], 'COMPLETED', datetime.now(), 1, [], [])
        self.assertIn('title="Failed: HTTP 429"', page)
        self.assertNotIn('exercise card', page)


if __name__ == '__main__':
    unittest.main()
