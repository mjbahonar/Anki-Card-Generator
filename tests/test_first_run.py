"""First run: missing packages, the browser to use, the Setup page and the shortcuts."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from app import first_run
from app.app_config import Config, ConfigError, load_config
from app.gui import config_doc
from tests.test_gui import ServerTests as GuiCase

ROOT = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def requirements(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'requirements.txt'
        path.write_text(text, encoding='utf-8')
        return path

    def test_missing_and_too_old_packages_are_named(self):
        path = self.requirements('# comment\ntomlkit\nno-such-package-here\nrequests>=999.1  # newer\n\nrequests>=1.0\n')
        self.assertEqual(first_run.missing_packages(path), ['no-such-package-here', 'requests'])

    def test_every_real_requirement_is_recognised_here(self):
        self.assertEqual(first_run._needed(first_run.missing_packages()), [])

    def test_a_package_without_pip_record_counts_when_it_can_be_imported(self):
        error = first_run.metadata.PackageNotFoundError
        with mock.patch.object(first_run.metadata, 'version', side_effect=error):
            self.assertEqual(first_run.missing_packages(self.requirements('beautifulsoup4\nPillow\n')), [])

    def test_nothing_is_downloaded_when_all_is_there(self):
        with mock.patch.object(first_run, 'install_packages') as install, mock.patch.object(first_run, 'missing_packages', return_value=[]):
            first_run.ensure_packages()
        install.assert_not_called()

    def test_an_optional_package_is_tried_only_with_the_window_and_never_stops_the_program(self):
        with mock.patch.object(first_run, 'install_packages', return_value=1) as install, mock.patch('builtins.print'), \
                mock.patch.object(first_run, 'missing_packages', return_value=['xlrd']):
            with mock.patch.object(sys, 'argv', ['main.py']):
                first_run.ensure_packages()
            install.assert_not_called()
            with mock.patch.object(sys, 'argv', ['main.py', '--gui']):
                first_run.ensure_packages()
            install.assert_called_once()

    def test_missing_packages_are_installed_before_the_start(self):
        with mock.patch.object(first_run, 'missing_packages', side_effect=[['genanki'], []]), \
                mock.patch.object(first_run, 'install_packages', return_value=0) as install, mock.patch('builtins.print'):
            first_run.ensure_packages()
        install.assert_called_once()

    def test_a_failed_install_says_what_to_do(self):
        with mock.patch.object(first_run, 'missing_packages', return_value=['genanki']), \
                mock.patch.object(first_run, 'install_packages', return_value=1), mock.patch('builtins.print'):
            with self.assertRaisesRegex(SystemExit, 'genanki.*\n.*internet'):
                first_run.ensure_packages()

    def test_only_what_is_missing_is_given_to_pip(self):
        found = [{'name': 'openpyxl', 'needs': 'openpyxl>=3.1.5', 'version': '3.0', 'ok': False},
                 {'name': 'gTTS', 'needs': 'gTTS', 'version': '2.5', 'ok': True}]
        with mock.patch.object(first_run, 'packages', return_value=found), mock.patch.object(first_run, '_run', return_value=0) as run:
            first_run.install_packages()
        self.assertIn('openpyxl>=3.1.5', run.call_args[0][0])
        self.assertFalse({'gTTS', '-r'} & set(run.call_args[0][0]))

    def test_only_the_standard_library_is_needed_to_look(self):
        code = ("import sys\nclass Block:\n  def find_spec(self, name, path=None, target=None):\n"
                "    if name.split('.')[0] in ('tomlkit','pandas','requests','playwright','genanki','bs4'): raise ImportError(name)\n"
                "sys.meta_path.insert(0, Block())\nimport app.first_run\nprint('fine')")
        done = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.stdout.strip(), 'fine', done.stderr)


class DownloadTests(unittest.TestCase):
    def test_stop_ends_a_download_and_what_it_started(self):
        with tempfile.TemporaryDirectory() as folder:
            mark = Path(folder) / 'late.txt'
            child = f"import time, pathlib; time.sleep(4); pathlib.Path({str(mark)!r}).write_text('x')"
            parent = f'import subprocess, sys; subprocess.run([sys.executable, "-c", {child!r}])'
            started = time.time()
            with mock.patch('builtins.print'):
                self.assertEqual(first_run._run([sys.executable, '-c', parent], lambda: time.time() - started > 1), 2)
            time.sleep(4)
            self.assertFalse(mark.exists())

    def test_progress_bars_become_percentages(self):
        shown = []
        with mock.patch('builtins.print', lambda text, **_: shown.append(text)):
            code = first_run._run([sys.executable, '-X', 'utf8', '-c', "print('|■■■     |  40% of 172.8 MiB')\nprint('\x1b[2mdone\x1b[22m')"])
        self.assertEqual((code, shown), (0, ['  40% of 172.8 MiB', 'done']))

    def test_a_browser_that_is_there_is_not_downloaded(self):
        with mock.patch.object(first_run, 'chromium_ready', return_value='C:/x'), \
                mock.patch.object(first_run, 'install_browser') as install, mock.patch('builtins.print'):
            self.assertEqual(first_run.setup('browser'), 0)
        install.assert_not_called()

    def test_a_failed_download_is_a_failure(self):
        with mock.patch.object(first_run, 'chromium_ready', return_value=''), \
                mock.patch.object(first_run, 'install_browser', return_value=0), mock.patch('builtins.print'):
            self.assertEqual(first_run.setup('browser'), 1)

    def test_chromium_counts_only_when_every_part_is_complete(self):
        with tempfile.TemporaryDirectory() as folder:
            parts = [Path(folder) / name for name in ('chromium-1', 'ffmpeg-1')]
            for part in parts:
                part.mkdir()
            (parts[0] / 'INSTALLATION_COMPLETE').touch()
            with mock.patch.object(first_run, 'chromium_folders', return_value=parts):
                self.assertEqual(first_run.chromium_ready(), '')
                (parts[1] / 'INSTALLATION_COMPLETE').touch()
                self.assertEqual(first_run.chromium_ready(), str(parts[0]))
            for answers in ([[], parts], [OSError('busy'), parts]):  # Asked once more.
                with mock.patch.object(first_run, 'chromium_folders', side_effect=answers):
                    self.assertEqual(first_run.chromium_ready(), str(parts[0]))
        with mock.patch.object(first_run, 'chromium_folders', return_value=[]):
            self.assertIsNone(first_run.chromium_ready())


class BrowserChoiceTests(unittest.TestCase):
    def options(self, value):
        data = {'runtime': {} if value is None else {'browser': value}}
        return first_run.browser_options(Config(ROOT / 'config.toml', data))

    def test_each_choice(self):
        self.assertEqual(self.options(None), {})
        self.assertEqual(self.options('  '), {})
        self.assertEqual(self.options('msedge'), {'channel': 'msedge'})
        self.assertEqual(self.options('Chrome'), {'channel': 'chrome'})
        self.assertEqual(self.options('Tools/brave.exe'), {'executable_path': str((ROOT / 'Tools/brave.exe').resolve())})

    def test_config_accepts_it_and_older_files_get_it(self):
        text = (ROOT / 'config.toml').read_text(encoding='utf-8')
        older = '\n'.join(line for line in text.splitlines() if not line.startswith('browser ='))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.toml'
            path.write_text(older, encoding='utf-8')
            fields = {'.'.join(f['path']): f for tab in config_doc.describe(path)['tabs'] for g in tab['groups'] for f in g['fields']}
            self.assertEqual((fields['runtime.browser']['mode'], fields['runtime.browser']['browse']), ('path', 'browser'))
            self.assertEqual(fields['audio.directory']['browse'], 'folder')
            config_doc.save(path, [{'path': ['runtime', 'browser'], 'value': 'msedge'}], None, config_doc.version(config_doc.read_text(path)))
            self.assertEqual(load_config(path, check_files=False).section('runtime')['browser'], 'msedge')
            path.write_text(older.replace('[runtime]', '[runtime]\nbrowser = 3'), encoding='utf-8')
            with self.assertRaisesRegex(ConfigError, 'runtime.browser'):
                load_config(path, check_files=False)


class SetupPageTests(unittest.TestCase):
    setUp, tearDown, request = GuiCase.setUp, GuiCase.tearDown, GuiCase.request

    def set(self, section, line, new):
        text = self.path.read_text(encoding='utf-8')
        self.assertIn(line, text)
        self.path.write_text(text.replace(line, new, 1), encoding='utf-8')

    def api(self, *args):
        import json
        status, data = self.request(*args)[:2]
        return status, data if isinstance(data, dict) else json.loads(data)

    def test_state_lists_what_is_needed(self):
        with mock.patch.object(first_run, 'chromium_ready', return_value=''):
            status, data = self.api('GET', '/api/setup')
        self.assertEqual(status, 200)
        self.assertEqual((data['chromium'], data['browser'], data['browser_ok']), ('', '', False))
        self.assertIn('genanki', [item['name'] for item in data['packages'] if item['ok']])
        self.assertEqual(data['input_missing'], 'Input.xlsx')

    def test_the_first_word_list_is_a_copy_of_the_template_and_replaces_nothing(self):
        self.assertEqual(self.api('POST', '/api/setup/input', {}), (200, {'name': 'Input.xlsx'}))
        made = self.path.parent / 'Input.xlsx'
        self.assertEqual(made.read_bytes(), (ROOT / 'Template.xlsx').read_bytes())
        made.write_bytes(b'my words')
        self.assertEqual(self.api('POST', '/api/setup/input', {})[0], 400)
        self.assertEqual(made.read_bytes(), b'my words')

    def test_paths(self):
        self.assertEqual(self.api('GET', '/api/path?check=config.toml')[1]['folder'], False)
        self.assertTrue(self.api('GET', '/api/path?check=.')[1]['folder'])
        self.assertFalse(self.api('GET', '/api/path?check=nothing-here')[1]['exists'])
        self.assertFalse(self.api('GET', '/api/path?check=')[1]['exists'])

    def test_the_browser_is_downloaded_at_the_first_start_only_when_it_is_the_one_to_use(self):
        with mock.patch.object(first_run, 'chromium_ready', return_value=''), mock.patch.object(self.app, 'start') as start:
            self.assertTrue(self.app.first_download())
            start.assert_called_once_with('setup', ['--setup', 'browser'])
            self.set('runtime', 'browser = ""', 'browser = "msedge"')
            self.assertFalse(self.app.first_download())
            start.assert_called_once()
        with mock.patch.object(first_run, 'chromium_ready', return_value='C:/x'), mock.patch.object(self.app, 'start') as start:
            self.set('runtime', 'browser = "msedge"', 'browser = ""')
            self.assertFalse(self.app.first_download())
            start.assert_not_called()

    def test_nothing_is_downloaded_when_the_check_itself_fails(self):
        with mock.patch.object(first_run, 'chromium_ready', return_value=None), mock.patch.object(self.app, 'start') as start:
            self.assertFalse(self.app.first_download())
            start.assert_not_called()

    def test_unknown_requests_are_refused(self):
        self.assertEqual(self.api('POST', '/api/setup/shortcut', {'where': 'C:/Windows', 'on': True})[0], 400)
        self.assertEqual(self.api('POST', '/api/browse', {'kind': 'anything'})[0], 400)
        self.assertEqual(self.request('GET', '/api/setup', None, False)[0], 403)

    @unittest.skipUnless(os.name == 'nt', 'Windows shortcuts')
    def test_a_shortcut_is_made_and_removed(self):
        folder = Path(self.temp.name) / "Dèsk top's"
        folder.mkdir()
        with mock.patch.object(first_run, 'shortcut_folders', return_value={'desktop': folder}):
            self.assertEqual(first_run.set_shortcut('desktop', True), {'desktop': True})
            self.assertEqual(first_run.set_shortcut('desktop', False), {'desktop': False})
            self.assertEqual(first_run.set_shortcut('desktop', False), {'desktop': False})


if __name__ == '__main__':
    unittest.main()
