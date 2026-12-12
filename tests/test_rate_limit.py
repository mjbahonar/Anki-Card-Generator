"""Pause between words (with optional random 0-1 s) and HTTP 429 (too many requests): wait, try again,
and never lose the word."""
from contextlib import nullcontext, redirect_stdout
import copy
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import tomllib
import unittest
from unittest.mock import Mock, patch

import requests

import main
from app.app_config import Config, ConfigError, load_config
from app.parallel import word_pause
from app.sources import SourceContext

ROOT = Path(__file__).resolve().parents[1]
REFUSED = 'HTTP 429 (rate limited; try again later)'


def response(status, retry_after=None):
    answer = requests.Response()
    answer.status_code, answer.url = status, 'https://fastdic.com/word/x'
    answer.headers['Content-Type'] = 'text/plain'
    if retry_after is not None:
        answer.headers['Retry-After'] = retry_after
    answer._content = b'ok'
    return answer


class Base(unittest.TestCase):
    def setUp(self):
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.root = Path(self.temp.name)
        self.data = tomllib.loads((ROOT / 'config.toml').read_text(encoding='utf-8'))
        self.data['media'] = {'anki_directory': ''}
        self.data['dictionary_cache'] = {'enabled': False, 'path': str(self.root / 'c.sqlite3')}
        self.data['runtime'].pop('rate_limit_wait_minutes', None)  # Tests use the old seconds setting (short waits).
        self.data['runtime'].update(word_delay_seconds=0.25, rate_limit_wait_seconds=0.05, rate_limit_retries=3)

    def tearDown(self):
        self.temp.cleanup()

    def config(self, **runtime):
        data = copy.deepcopy(self.data)
        data['runtime'].update(runtime)
        return Config(self.root / 'config.toml', data)


class WordPauseTests(Base):
    def test_off_is_the_exact_delay(self):
        self.assertEqual({word_pause(self.config(random_delay=False)) for _ in range(20)}, {0.25})

    def test_on_adds_zero_to_one_second(self):
        pauses = [word_pause(self.config(random_delay=True)) for _ in range(200)]
        self.assertTrue(all(0.25 <= p <= 1.25 for p in pauses))
        self.assertGreater(len(set(pauses)), 100)

    def test_settings_are_checked(self):
        import tomlkit
        for key, value in (('random_delay', 'yes'), ('rate_limit_wait_seconds', -1),
                           ('rate_limit_wait_minutes', 31), ('rate_limit_wait_seconds', 1801),
                           ('rate_limit_retries', 11), ('rate_limit_retries', 1.5)):
            data = copy.deepcopy(self.data)
            data['runtime'][key] = value
            (self.root / 'config.toml').write_text(tomlkit.dumps(data), encoding='utf-8')
            with self.subTest(key=key, value=value), self.assertRaises(ConfigError):
                load_config(self.root / 'config.toml', check_files=False)


class WaitSettingTests(unittest.TestCase):
    def test_minutes_with_the_old_seconds_setting_still_read(self):
        from app.sources import rate_limit_seconds, wait_text
        self.assertEqual(rate_limit_seconds({'rate_limit_wait_minutes': 5}), 300)
        self.assertEqual(rate_limit_seconds({'rate_limit_wait_minutes': 0.5, 'rate_limit_wait_seconds': 99}), 30)
        self.assertEqual(rate_limit_seconds({'rate_limit_wait_seconds': 45}), 45)  # Saved by v5.19.0.
        self.assertEqual(rate_limit_seconds({}), 30)
        self.assertEqual([wait_text(s) for s in (30, 60, 90, 1800)], ['30 s', '1 min', '1.5 min', '30 min'])

    def test_gui_takes_decimal_minutes(self):
        from app.gui.config_doc import apply_changes, describe
        import tempfile as tf
        text = '[runtime]\nrate_limit_wait_minutes = 5\n'
        self.assertIn('rate_limit_wait_minutes = 0.5', apply_changes(text, [{'path': ['runtime', 'rate_limit_wait_minutes'], 'value': 0.5}]))
        with tf.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.toml'
            path.write_text(text, encoding='utf-8')
            field = describe(path)['tabs'][0]['groups'][0]['fields'][0]
        self.assertEqual(field['type'], 'float')


class FetchTests(Base):
    def context(self, *answers, **runtime):
        ctx = SourceContext(self.config(**runtime))
        self.addCleanup(ctx.close)
        ctx.session.get = Mock(side_effect=list(answers))
        return ctx

    def test_waits_and_tries_again_without_using_the_source_budget(self):
        ctx = self.context(response(429), response(429), response(200))
        with redirect_stdout(io.StringIO()) as out:
            with ctx.source_budget():
                deadline = ctx.source_deadline
                self.assertEqual(ctx.fetch('https://fastdic.com/word/x').text, 'ok')
                self.assertAlmostEqual(ctx.source_deadline - deadline, 0.05 + 0.1, places=6)  # 0.05, then doubled.
        self.assertEqual(ctx.session.get.call_count, 3)
        self.assertIn('HTTP 429 (too many requests) · waiting 0.05 s, then trying again (1 of 3)', out.getvalue())
        self.assertIn('waiting 0.1 s, then trying again (2 of 3)', out.getvalue())

    def test_the_429_line_names_the_worker(self):
        ctx = self.context(response(429), response(200))
        ctx.worker_label = 'worker 3 (socks5://127.0.0.1:10822)'
        with redirect_stdout(io.StringIO()) as out:
            ctx.fetch('https://fastdic.com/word/x')
        self.assertIn('HTTP 429 (too many requests) · worker 3 (socks5://127.0.0.1:10822) · waiting', out.getvalue())

    def test_gives_up_after_the_last_try(self):
        ctx = self.context(*[response(429)] * 3, rate_limit_retries=2)
        with redirect_stdout(io.StringIO()), self.assertRaises(requests.HTTPError) as caught:
            ctx.fetch('https://fastdic.com/word/x')
        self.assertEqual(caught.exception.response.status_code, 429)
        self.assertEqual(ctx.session.get.call_count, 3)

    def test_zero_wait_means_no_retry(self):
        ctx = self.context(response(429), rate_limit_wait_seconds=0)
        with self.assertRaises(requests.HTTPError):
            ctx.fetch('https://fastdic.com/word/x')
        self.assertEqual(ctx.session.get.call_count, 1)

    def test_retry_after_is_followed(self):
        ctx = self.context(response(429, retry_after='1'), response(200))
        started = time.monotonic()
        with redirect_stdout(io.StringIO()) as out:
            ctx.fetch('https://fastdic.com/word/x')
        self.assertGreaterEqual(time.monotonic() - started, 0.9)
        self.assertIn('waiting 1 s', out.getvalue())

    def test_skip_and_closing_a_worker_end_the_wait(self):
        class SkipWord(BaseException):
            pass
        ctx = self.context(response(429), rate_limit_wait_seconds=30)
        ctx.skip_check = Mock(side_effect=[None, SkipWord()])
        started = time.monotonic()
        with redirect_stdout(io.StringIO()), self.assertRaises(SkipWord):
            ctx.fetch('https://fastdic.com/word/x')
        ctx = self.context(response(429), rate_limit_wait_seconds=30)
        ctx.stop_event = threading.Event()
        ctx.stop_event.set()
        with redirect_stdout(io.StringIO()), self.assertRaises(TimeoutError):
            ctx.fetch('https://fastdic.com/word/x')
        self.assertLess(time.monotonic() - started, 5)


class Context:
    def __init__(self):
        self.errors, self.media, self.last_cache_hit, self.last_not_found = [], set(), False, False
        self.proxy, self.audio_downloads = '', 0
        self.session = type('Session', (), {'proxies': {}})()

    def issue(self, word, source, message):
        self.errors.append({'word': word, 'source': source, 'message': str(message)})

    def source_budget(self):
        return nullcontext()

    def close(self):
        pass


class RunTests(unittest.TestCase):
    """A word a site refused with HTTP 429 keeps its card and is tried again at the end of the run."""

    def setUp(self):
        import openpyxl
        import tomlkit
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.folder = Path(self.temp.name)
        book = openpyxl.Workbook()
        book.active.append(['Word'])
        for word in ['house', 'car', 'boat']:
            book.active.append([word])
        book.save(self.folder / 'words.xlsx')
        doc = tomlkit.parse((ROOT / 'config.toml').read_text(encoding='utf-8'))
        doc['language']['source'] = 'en'
        doc['input'].update(file='words.xlsx', sheet=0, header=True, word_column=0, max_words=0, order='excel')
        for key in ('first_row', 'last_row'):
            doc['input'][key] = 0
        doc['output'].update(formats=['json'], directory='out')
        doc['audio']['enabled'] = False
        doc['dictionary_cache']['enabled'] = False
        doc['media']['anki_directory'] = ''
        doc['meaning']['enabled'] = False
        doc['runtime'].update(word_delay_seconds=0, keep_awake=False, parallel_lookups=1, worker_proxies=[])
        doc['style']['file'] = str(ROOT / 'Styles' / 'cards.css')
        for name, source in doc['sources'].items():
            if hasattr(source, 'get') and 'enabled' in source:
                source['enabled'] = name == 'fastdic'
        (self.folder / 'config.toml').write_text(tomlkit.dumps(doc), encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def run_words(self, refusals):
        calls = []

        def lookup(name, word, number, ctx):
            calls.append(word)
            if word == 'car' and calls.count('car') <= refusals:
                ctx.issue(word, name, REFUSED)
                return ''
            return f'<p>{word} meaning</p>'
        context = Context()
        with patch('main.dictionary_content', side_effect=lookup), redirect_stdout(io.StringIO()) as out:
            main.run(load_config(self.folder / 'config.toml'), context_factory=lambda cfg: context)
        saved = json.loads(next((self.folder / 'out').glob('*[0-9].json')).read_text(encoding='utf-8'))
        return saved, context, out.getvalue(), calls

    def test_refused_word_is_found_on_the_second_try(self):
        saved, context, out, calls = self.run_words(refusals=1)
        self.assertEqual(calls, ['house', 'car', 'boat', 'car'])  # Tried again after the last word.
        self.assertIn('car meaning', json.dumps(saved, ensure_ascii=False))
        self.assertIn('without Fastdic · tried again at the end of this run', out)
        self.assertIn('car: found on the second try', out)
        self.assertFalse([e for e in context.errors if e['word'] == 'car' and e['source'] == 'fastdic'])

    def test_still_refused_word_keeps_its_card(self):
        saved, context, out, calls = self.run_words(refusals=2)
        self.assertEqual([row['Words'] for row in saved['words']], ['house', 'car', 'boat'])
        self.assertIn('car: failed again', out)
        self.assertTrue([e for e in context.errors if e['word'] == 'car' and 'HTTP 429' in e['message']])

    def test_other_failures_are_tried_again_too(self):
        calls = []

        def lookup(name, word, number, ctx):
            calls.append(word)
            if word == 'boat' and calls.count('boat') == 1:
                raise ConnectionError('Connection aborted')
            return f'<p>{word} meaning</p>'
        with patch('main.dictionary_content', side_effect=lookup), redirect_stdout(io.StringIO()) as out:
            main.run(load_config(self.folder / 'config.toml'), context_factory=lambda cfg: Context())
        self.assertEqual(calls, ['house', 'car', 'boat', 'boat'])
        self.assertIn('boat: found on the second try', out.getvalue())

    def test_helpers_download_the_recording_so_the_run_finds_it(self):
        """Parallel lookups: a helper downloads the headword recording with the dictionary page, so the run
        (worker 1) finds it in the Audio folder and does not pause after the word."""
        import tomlkit
        path = self.folder / 'config.toml'
        doc = tomlkit.parse(path.read_text(encoding='utf-8'))
        doc['runtime']['parallel_lookups'] = 2
        doc['dictionary_cache'].update(enabled=True, path=str(self.folder / 'c.sqlite3'))
        doc['audio']['enabled'] = True
        doc.setdefault('cards', {}).setdefault('normal', {})['audio'] = True
        path.write_text(tomlkit.dumps(doc), encoding='utf-8')
        saved, lock, by_run, by_helper = set(), threading.Lock(), [], []

        def lookup(name, word, number, ctx):
            if threading.current_thread() is threading.main_thread():
                time.sleep(0.3)  # Let the helper get ahead.
            return f'<p>{word} meaning</p>'

        def audio(word, number, ctx, spoken=None):
            with lock:
                if threading.current_thread() is threading.main_thread():
                    by_run.append(word)
                if word in saved:
                    return f'[sound:{word}.mp3]'  # Reused from the Audio folder.
                saved.add(word)
                if threading.current_thread() is not threading.main_thread():
                    by_helper.append(word)
            ctx.audio_downloads += 1
            return f'[sound:{word}.mp3]'
        with patch('main.dictionary_content', side_effect=lookup), patch('main.select_audio', side_effect=audio),                 redirect_stdout(io.StringIO()):
            main.run(load_config(path), context_factory=lambda cfg: Context())
        self.assertEqual(saved, {'house', 'car', 'boat'})
        self.assertTrue(by_helper)  # Downloaded by the helper, not by the run.
        self.assertEqual(sorted(by_run), ['boat', 'car', 'house'])  # The run still adds each recording to its card.

    def test_fastdic_recording_comes_from_the_page_just_looked_up(self):
        from app.sources import select_audio
        data = tomllib.loads((ROOT / 'config.toml').read_text(encoding='utf-8'))
        data['dictionary_cache'] = {'enabled': False}
        data['media'] = {'anki_directory': ''}
        data['audio'].update(enabled=True, cache=False, english_accent='us', directory=str(self.folder / 'Audio'))
        data['audio']['word'] = {'en': ['fastdic']}
        data['language']['source'] = 'en'
        ctx = SourceContext(Config(self.folder / 'config.toml', data))
        self.addCleanup(ctx.close)
        ctx.remember_page('fastdic', 'lord', [{'url': 'u', 'html': '<span class="audio js-audio" data-src="LORD" data-type="us"></span>'}])
        mp3 = requests.Response()
        mp3.status_code, mp3.url, mp3._content = 200, 'https://cdn.fastdic.com/x.mp3', b'ID3' + b'0' * 200
        ctx.session.get = Mock(return_value=mp3)
        self.assertTrue(select_audio('lord', 1, ctx).startswith('[sound:'))
        self.assertEqual([c.args[0] for c in ctx.session.get.call_args_list],
                         ['https://cdn.fastdic.com/c-en-audios/us/mp3/LORD.mp3'])  # Only the recording, not the page.


if __name__ == '__main__':
    unittest.main()
