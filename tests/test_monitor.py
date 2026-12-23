import tempfile
import threading
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import tomlkit

from app import telegram
from app.app_config import ConfigError, load_config
from app.gui import monitor

ROOT = Path(__file__).resolve().parents[1]
TOKEN = '123456789:' + 'A' * 35


class FakeJob:
    def __init__(self, lines=(), progress=None, workers=3):
        self.lines, self.seen = list(lines), len(lines)
        self.progress, self.workers = progress, workers
        self.returncode, self.stopping = None, False
        self.ended = threading.Event()

    @property
    def running(self):
        return self.returncode is None

    def add_line(self, line):
        self.lines.append(line)
        self.seen += 1

    def recent(self, count):
        return list(self.lines[-count:]) if count > 0 else []


class FakeApp:
    def __init__(self, folder, settings=None):
        self.config_path = Path(folder) / 'config.toml'
        self.settings = settings or {}
        self.worker_tests = []

    def _settings(self):
        return self.settings


def config_copy(folder):
    doc = tomlkit.parse((ROOT / 'config.toml').read_text(encoding='utf-8'))
    doc['input']['file'] = str(ROOT / 'config.toml')
    path = Path(folder) / 'config.toml'
    path.write_text(tomlkit.dumps(doc), encoding='utf-8')
    return path


class TelegramTests(unittest.TestCase):
    def test_token_is_kept_in_env_next_to_config_and_other_lines_stay(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'config.toml'
            env = Path(folder) / '.env'
            env.write_text('ADDRESS=C:/somewhere\n', encoding='utf-8')
            telegram.save_token(config, TOKEN)
            self.assertEqual(telegram.read_token(config), TOKEN)
            self.assertIn('ADDRESS=C:/somewhere', env.read_text(encoding='utf-8'))
            with self.assertRaises(telegram.TelegramError):
                telegram.save_token(config, 'not a token')
            telegram.save_token(config, '')
            self.assertEqual(telegram.read_token(config), '')
            self.assertIn('ADDRESS=C:/somewhere', env.read_text(encoding='utf-8'))

    def test_errors_never_show_the_token(self):
        import requests
        with mock.patch('requests.post', side_effect=requests.ConnectionError(f'https://api.telegram.org/bot{TOKEN}/x')):
            with self.assertRaises(telegram.TelegramError) as caught:
                telegram.send(TOKEN, '-100', 'hi', 'socks5://127.0.0.1:10808')
        self.assertNotIn(TOKEN, str(caught.exception))
        self.assertIn('127.0.0.1:10808', str(caught.exception))

    def test_send_goes_through_the_proxy_and_long_text_is_cut(self):
        answer = mock.Mock(status_code=200, json=lambda: {'ok': True, 'result': {}})
        with mock.patch('requests.post', return_value=answer) as post:
            telegram.send(TOKEN, '-100', 'x' * 5000, 'socks5://127.0.0.1:10808')
        self.assertEqual(post.call_args.kwargs['proxies']['https'], 'socks5h://127.0.0.1:10808')
        self.assertEqual(len(post.call_args.kwargs['data']['text']), telegram.MAX_TEXT)
        with self.assertRaises(telegram.TelegramError):
            telegram.send(TOKEN, '', 'no group')

    def test_find_chats_lists_groups_the_bot_heard_from(self):
        updates = [{'my_chat_member': {'chat': {'id': -100111, 'title': 'Words', 'type': 'supergroup'}}},
                   {'message': {'chat': {'id': 55, 'first_name': 'Sara', 'type': 'private'}}},
                   {'message': {'chat': {'id': -100111, 'title': 'Words', 'type': 'supergroup'}}}]
        answer = mock.Mock(status_code=200, json=lambda: {'ok': True, 'result': updates})
        with mock.patch('requests.post', return_value=answer):
            chats = telegram.find_chats(TOKEN)
        self.assertEqual([(c['id'], c['title']) for c in chats], [('-100111', 'Words'), ('55', 'Sara')])


class MonitorSettingsTests(unittest.TestCase):
    def test_config_checks_the_monitor_section(self):
        with tempfile.TemporaryDirectory() as folder:
            path = config_copy(folder)
            base = path.read_text(encoding='utf-8')
            for section, ok in (('', True),
                                ('[monitor]\ntest_every_minutes = 10\nreport_every_minutes = 0\ntelegram_chat_id = "-100"\n'
                                 'telegram_proxy = "socks5://127.0.0.1:10808"\n', True),
                                ('[monitor]\ntest_every_minutes = -1\n', False),
                                ('[monitor]\ntelegram_proxy = "ftp://x"\n', False),
                                ('[monitor]\ncolour = "red"\n', False)):
                with self.subTest(section=section):
                    path.write_text(base + '\n' + section, encoding='utf-8')
                    if ok:
                        load_config(path, check_files=False)
                    else:
                        with self.assertRaises(ConfigError):
                            load_config(path, check_files=False)

    def test_card_saves_the_section_with_comments_and_the_token_in_env(self):
        with tempfile.TemporaryDirectory() as folder:
            path = config_copy(folder)
            before = path.read_text(encoding='utf-8')
            app = FakeApp(folder)
            version = monitor.save_card(app, {'test_every_minutes': 5, 'report_every_minutes': 20,
                                              'telegram_chat_id': ' -100123 ', 'telegram_proxy': '', 'token': TOKEN})
            text = path.read_text(encoding='utf-8')
            self.assertTrue(text.startswith(before.rstrip('\n')))  # Everything else is kept as it was.
            self.assertIn("# Test every worker's connection", text)
            saved = tomllib.loads(text)['monitor']
            self.assertEqual(saved, {'test_every_minutes': 5, 'report_every_minutes': 20,
                                     'telegram_chat_id': '-100123', 'telegram_proxy': ''})
            self.assertNotIn(TOKEN, text)
            self.assertEqual(telegram.read_token(path), TOKEN)
            from app.gui.config_doc import read_text, version as file_version
            self.assertEqual(version, file_version(read_text(path)))  # The settings page's Save stays valid.
            monitor.save_card(app, {'test_every_minutes': 0, 'report_every_minutes': 15,
                                    'telegram_chat_id': '-100123', 'telegram_proxy': ''})  # No token: kept.
            self.assertEqual(tomllib.loads(path.read_text(encoding='utf-8'))['monitor']['test_every_minutes'], 0)
            self.assertEqual(telegram.read_token(path), TOKEN)
            with self.assertRaises(ValueError):
                monitor.save_card(app, {'test_every_minutes': 'often'})


class RunMonitorTests(unittest.TestCase):
    def test_report_has_progress_speed_workers_problems_and_last_lines(self):
        job = FakeJob(['[1/400] bok', '  ✓ Lexin found', '[2/400] hus', '  ✗ Lexin failed: 429 (Too Many Requests)'],
                      {'current': 100, 'total': 400, 'word': 'hus'})
        with tempfile.TemporaryDirectory() as folder:
            watcher = monitor.RunMonitor(FakeApp(folder), job)
            watcher.started = time.time() - 600
            watcher.samples = [(time.time() - 300, 50)]
            watcher.tests = [{'worker': 1, 'proxy': '', 'ok': True, 'ms': 900, 'ip': '51.175.4.30', 'error': '',
                              'at': time.time(), 'sites': [{'title': 'Lexin', 'ok': True, 'ms': 900, 'error': ''}]},
                             {'worker': 2, 'proxy': 'socks5://127.0.0.1:10808', 'ok': False, 'ms': 0, 'ip': '',
                              'at': time.time(), 'error': 'refused', 'sites': []}]
            text = watcher.report('Run progress')
        self.assertIn('<b>Progress</b>  100 / 400 · <b>25%</b>', text)
        self.assertIn('▰▰▰▱▱▱▱▱▱▱▱▱', text)
        self.assertIn('<code>hus</code>', text)
        self.assertIn('10 words/min · ⏳ about 30 min left', text)
        self.assertIn('✓  1  direct           Lexin 900 ms      51.175.4.30', text)  # In a <pre> table.
        self.assertIn('✗  2  127.0.0.1:10808  refused', text)
        self.assertIn('Problems since the last report: 1</b>', text)
        self.assertIn('1 × 429 (Too Many Requests)\n       hus', text)
        self.assertIn('<b>📜 Last lines</b>\n<pre>[1/400] bok', text)
        self.assertEqual(watcher.reported_lines, job.seen)
        job.add_line('[3/400] ord')
        with tempfile.TemporaryDirectory() as folder:
            self.assertIn('✅ <b>No problems</b>', watcher.report('Run progress'))

    def test_problems_are_grouped_by_kind_with_their_words(self):
        lines = ['[1/9] FAIL  strikke | Page.goto: net::ERR_CONNECTION_CLOSED at https://lexin.oslomet.no/#/x?q=strikke',
                 '[2/9] OK    strid',
                 '  strime: tried again later (Page.goto: net::ERR_CONNECTION_CLOSED at https://lexin.oslomet.no/#/y)',
                 '[3/9] FAIL  strikkejakke | Source time limit exceeded; skipped',
                 '[4/9] avsi', '  ! Note          lexin_table_audio: 429 (Too Many Requests) from TTS API.',
                 '  Worker 3 set aside for 5 min: 3 words failed in a row (127.0.0.1:10809)']
        found = monitor.problems(lines)
        self.assertEqual(found[0], ('Page.goto: net::ERR_CONNECTION_CLOSED', 2, ['strikke', 'strime']))
        self.assertIn(('Source time limit exceeded; skipped', 1, ['strikkejakke']), found)
        self.assertIn(('lexin_table_audio: 429 (Too Many Requests) from TTS API.', 1, ['avsi']), found)
        self.assertTrue(any(kind.startswith('Worker 3 set aside') for kind, _, _ in found))

    def test_text_in_the_report_is_escaped(self):
        job = FakeJob(['[1/2] <b>x</b> & y'], {'current': 1, 'total': 2, 'word': '<b>x</b> & y'})
        with tempfile.TemporaryDirectory() as folder:
            text = monitor.RunMonitor(FakeApp(folder), job).report('Run <progress>')
        self.assertIn('Run &lt;progress&gt;', text)
        self.assertIn('<code>&lt;b&gt;x&lt;/b&gt; &amp; y</code>', text)

    def test_a_worker_set_aside_is_told_at_once(self):
        job = FakeJob()
        sent = []
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(monitor.RunMonitor, 'send', lambda self, text: sent.append(text)):
            watcher = monitor.RunMonitor(FakeApp(folder), job)
            job.add_line('[5/9] OK    ord')
            watcher.check_log()
            self.assertEqual(sent, [])
            job.add_line('  Worker 3 set aside for 5 min: 3 words failed in a row (127.0.0.1:10809)')
            watcher.check_log()
            watcher.check_log()  # Told once.
        self.assertEqual(len(sent), 1)
        self.assertIn('Worker 3 set aside for 5 min', sent[0])

    def test_tests_workers_alerts_once_and_reports_the_end(self):
        job = FakeJob(progress={'current': 3, 'total': 3, 'word': 'ord'}, workers=2)
        with tempfile.TemporaryDirectory() as folder:
            app = FakeApp(folder, {'monitor': {'test_every_minutes': 1, 'report_every_minutes': 0},
                                   'runtime': {'worker_proxies': ['', 'socks5://127.0.0.1:10808']}})
            results = iter([{'ok': True, 'ms': 5, 'ip': '1.1.1.1', 'error': '', 'sites': []},
                            {'ok': False, 'ms': 0, 'ip': '', 'error': 'refused', 'sites': []}] * 3)
            sent = []
            with mock.patch('app.gui.tools.test_proxy', side_effect=lambda proxy, path: next(results)), \
                    mock.patch.object(monitor.RunMonitor, 'send', lambda self, text: sent.append(text)):
                watcher = monitor.RunMonitor(app, job)
                watcher.check_workers()
                watcher.check_workers()  # Still failing: no second alert.
                job.returncode = 0
                job.ended.set()
                watcher.started = time.time() - 120
                watcher.run()
        self.assertEqual([t['worker'] for t in app.worker_tests], [1, 2])
        self.assertTrue(any('Worker test' in line and 'IP 1.1.1.1' in line for line in job.lines))
        alerts = [s for s in sent if s.startswith('<b>⚠️')]
        self.assertEqual(len(alerts), 1)
        self.assertIn('127.0.0.1:10808  refused', alerts[0])
        self.assertIn('✅ Run finished', sent[-1])

    def test_public_ip_tries_the_next_service(self):
        from app.gui.tools import public_ip
        answers = iter([mock.Mock(text='<html>busy</html>'), mock.Mock(text='104.28.165.67\n')])
        with mock.patch('requests.get', side_effect=lambda *a, **k: next(answers)) as get:
            self.assertEqual(public_ip('socks5://127.0.0.1:10808'), '104.28.165.67')
        self.assertEqual(get.call_args.kwargs['proxies']['https'], 'socks5h://127.0.0.1:10808')


class MonitorFixTests(unittest.TestCase):
    def test_429_in_a_time_or_count_is_not_a_problem(self):
        lines = ['  Worker test 20:10: 1 direct · Lexin 429 ms · IP 1.2.3.4 | 2 x · Lexin 1429 ms',
                 '  ! Note          lexin_table_audio: 429 (Too Many Requests) from TTS API.',
                 '  ✗ Fastdic failed: HTTP 429']
        kinds = [kind for kind, _, _ in monitor.problems(lines)]
        self.assertFalse(any(kind.startswith('Worker test') for kind in kinds))
        self.assertEqual(len(kinds), 2)

    def test_a_proxy_password_is_never_in_a_telegram_error(self):
        import requests
        from app import telegram
        with mock.patch('requests.post', side_effect=requests.ConnectionError('x')):
            with self.assertRaises(telegram.TelegramError) as caught:
                telegram.send('1:' + 'a' * 35, '-100', 'hi', 'socks5://user:secret@10.0.0.1:1080')
        self.assertNotIn('secret', str(caught.exception))
        self.assertIn('10.0.0.1:1080', str(caught.exception))


    def test_the_log_loses_no_line_when_old_lines_are_dropped(self):
        from app.gui import server
        app = server.GuiApp(Path('config.toml'), Path('main.py'))
        app.job = job = server.Job('run', None)
        shown = []
        since = 0
        with mock.patch.object(server, 'MAX_LINES', 3000):  # Drops the oldest 1000 lines past 3000.
            for n in range(5000):
                job.add_line(f'line {n}')
                if n % 7 == 0:  # The page asks now and then; old lines are dropped in between.
                    state = app.job_state(since)
                    shown += state['lines']
                    since = state['next']
            shown += app.job_state(since)['lines']
        self.assertEqual(shown, [f'line {n}' for n in range(5000)])  # Each line once, none skipped.
        self.assertEqual(app.job_state(0)['lines'][0], job.lines[0])  # A new page gets what is kept.

    def test_the_fetch_progress_word_is_the_word_only(self):
        import io
        from app.gui import server
        for kind in ('fetch_lexin', 'fetch_lexin_audio'):
            job = server.Job(kind, type('P', (), {'stdout': io.StringIO(
                '[3/9] FAIL  strikke | Page.goto: closed' + chr(10) + '[4/9] OK    stripet' + chr(10)), 'wait': lambda self: 0})())
            job.read()
            self.assertEqual(job.progress, {'current': 4, 'total': 9, 'word': 'stripet'})
            self.assertIn(kind, server.PARALLEL_JOBS)


if __name__ == '__main__':
    unittest.main()
