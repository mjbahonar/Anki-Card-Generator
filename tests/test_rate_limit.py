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
                           ('rate_limit_wait_seconds', 301), ('rate_limit_retries', 11), ('rate_limit_retries', 1.5)):
            data = copy.deepcopy(self.data)
            data['runtime'][key] = value
            (self.root / 'config.toml').write_text(tomlkit.dumps(data), encoding='utf-8')
            with self.subTest(key=key, value=value), self.assertRaises(ConfigError):
                load_config(self.root / 'config.toml', check_files=False)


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
        doc['runtime'].update(word_delay_seconds=0, keep_awake=False, parallel_lookups=1)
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


if __name__ == '__main__':
    unittest.main()
