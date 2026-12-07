"""Local settings GUI: a small HTTP server on 127.0.0.1 plus a browser page.

Only the Python standard library and tomlkit are needed. Runs, checks and cache
maintenance start ``main.py`` as a separate process, exactly like the command
line, so every run reads config.toml from disk and nothing about running
cards changes. The page talks to the server with a random per-session token,
and requests from other hosts or origins are refused.
"""
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from urllib.parse import parse_qs, unquote
import webbrowser

from app.app_config import ConfigError
from app.gui import config_doc, i18n

STATIC = Path(__file__).with_name('static')
STATIC_FILES = {'index.html': 'text/html', 'app.css': 'text/css', 'app.js': 'text/javascript'}
# Persian interface font (OFL), shared with the cards: fonts/ next to main.py.
FONT_FILES = {'Vazirmatn.ttf': '_Vazirmatn.ttf', 'Vazirmatn-Bold.ttf': '_Vazirmatn-Bold.ttf'}
PROGRESS = re.compile(r'^\[(\d+)/(\d+)\] (.*)$')
MAX_LINES = 20000


PARALLEL_JOBS = ('run', 'fetch_lexin')  # Jobs whose parallel lookups can change while they run.
WORKER_SETTINGS = (['runtime', 'parallel_lookups'], ['runtime', 'worker_proxies'])


def self_settings_audio(app):
    """The open database's audio folder, Audio/<database name>, from config.toml as saved."""
    from app.app_config import database_audio_dir
    try:
        settings = app._settings()
    except Exception:
        settings = {}
    return database_audio_dir(app.resolve(settings.get('audio', {}).get('directory', 'Audio') or 'Audio'),
                              settings.get('dictionary_cache', {}).get('path'))


def workers_only(job, changes, body):
    """During a run only the parallel lookups card may be saved: the run reads it at the next word."""
    return (job.kind in PARALLEL_JOBS and bool(changes) and not body.get('sources_order')
            and all(isinstance(c, dict) and c.get('path') in WORKER_SETTINGS and 'decks' not in c for c in changes))


class Job:
    def __init__(self, kind, process):
        self.kind = kind
        self.process = process
        self.lines = []
        self.returncode = None
        self.progress = None
        self.stopping = False
        self.stop_file = None
        self.skip_file = None
        self.workers_file = None  # Parallel lookups asked for during a run (app.parallel.WORKERS_FILE_ENV).
        self.workers = None
        self.started = time.time()

    def read(self):
        for line in self.process.stdout:
            line = line.rstrip('\r\n')
            match = PROGRESS.match(line.strip())
            if match:
                self.progress = {'current': int(match[1]), 'total': int(match[2]), 'word': match[3]}
            self.lines.append(line)
            if len(self.lines) > MAX_LINES:
                del self.lines[:1000]
        self.returncode = self.process.wait()
        for path in (self.stop_file, self.skip_file, self.workers_file):
            if path is not None:
                path.unlink(missing_ok=True)

    @property
    def running(self):
        return self.returncode is None


class GuiApp:
    def __init__(self, config_path, launcher):
        self.config_path = Path(config_path).resolve()
        self.launcher = Path(launcher).resolve()
        self.token = secrets.token_urlsafe(24)
        self.job = None
        self.lock = threading.Lock()
        self.dialog_lock = threading.Lock()
        self.lookup_lock = threading.Lock()  # One dictionary lookup (and browser) at a time.
        self.extra_lookup_lock = threading.Lock()  # Saving a new word in the other Lexin languages, one at a time.

    # Tasks -----------------------------------------------------------------
    def start(self, kind, extra=()):
        with self.lock:
            if self.job and self.job.running:
                raise RuntimeError('busy')
            command = [sys.executable, '-u', str(self.launcher), '--config', str(self.config_path), *extra]
            # Stop creates this file; main.py finishes the current step, saves and exits (see StopRequest).
            stop_file = Path(tempfile.gettempdir()) / f'anki-card-generator-stop-{self.token[:12]}-{time.time_ns()}'
            skip_file = stop_file.with_name(stop_file.name.replace('-stop-', '-skip-'))  # Skip: the current word only.
            workers_file = stop_file.with_name(stop_file.name.replace('-stop-', '-workers-'))
            env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1',
                       ANKI_CARD_GENERATOR_STOP_FILE=str(stop_file), ANKI_CARD_GENERATOR_SKIP_FILE=str(skip_file),
                       ANKI_CARD_GENERATOR_WORKERS_FILE=str(workers_file))
            flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
            process = subprocess.Popen(command, cwd=self.launcher.parent, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                       encoding='utf-8', errors='replace', env=env, creationflags=flags,
                                       start_new_session=os.name != 'nt')
            self.job = Job(kind, process)
            self.job.stop_file = stop_file
            self.job.skip_file = skip_file
            self.job.workers_file = workers_file
            if kind in PARALLEL_JOBS:
                try:
                    self.job.workers = min(5, max(1, int(self._settings().get('runtime', {}).get('parallel_lookups', 1))))
                except (OSError, ValueError, TypeError, tomllib.TOMLDecodeError):
                    self.job.workers = 1
            threading.Thread(target=self.job.read, daemon=True).start()
            return self.job

    def stop(self):
        job = self.job
        if not job or not job.running:
            return False
        if job.stopping:  # Second press: end it now.
            job.process.kill()
            return True
        job.stopping = True
        if job.stop_file is not None:
            # A file, not a console signal: a signal would also reach the browser and could hang the run.
            job.stop_file.write_text('stop', encoding='utf-8')
        else:
            # Jobs started without a stop file (for example by projects that subclass GuiApp): Ctrl+Break / SIGINT.
            job.process.send_signal(signal.CTRL_BREAK_EVENT if os.name == 'nt' else signal.SIGINT)
        return True

    def skip(self):
        """Leave the current word of a run out; the run goes on with the next word."""
        job = self.job
        if not job or not job.running or job.kind != 'run' or job.stopping or job.skip_file is None:
            return False
        job.skip_file.write_text('skip', encoding='utf-8')
        return True

    def set_workers(self, count):
        """Change how many words a run (or Lexin in other languages) looks up at once, while it runs."""
        job = self.job
        if not job or not job.running or job.kind not in PARALLEL_JOBS or job.workers_file is None:
            return False
        count = min(5, max(1, int(count)))
        job.workers_file.write_text(str(count), encoding='utf-8')
        job.workers = count
        return True

    def job_state(self, since=0):
        job = self.job
        if not job:
            return {'kind': None, 'running': False, 'lines': [], 'next': 0}
        lines = job.lines
        since = max(0, min(since, len(lines)))
        return {'kind': job.kind, 'running': job.running, 'returncode': job.returncode,
                'stopping': job.stopping, 'progress': job.progress, 'workers': job.workers,
                'lines': lines[since:], 'next': len(lines)}

    # Settings --------------------------------------------------------------
    def _settings(self):
        with self.config_path.open('rb') as stream:
            return tomllib.load(stream)

    def cache(self):
        from app.dictionary_cache import DictionaryCache
        cache = self._settings().get('dictionary_cache', {})
        return DictionaryCache(self.resolve(cache.get('path', 'Cache/dictionaries.sqlite3')))

    def resolve(self, value):
        path = Path(str(value)).expanduser()
        return path if path.is_absolute() else (self.config_path.parent / path)

    def files(self, check=None):
        state = {'input_files': self.input_files(), 'style_files': self.style_files()}
        if check is not None:
            state['exists'] = bool(check.strip()) and self.resolve(check.strip()).is_file()
        return state

    def style_files(self):
        folder = self.config_path.parent
        return sorted(p.relative_to(folder).as_posix() for p in folder.glob('Styles/*.css'))

    def browse(self, kind, current=''):
        """Native "Open file" dialog on this computer; returns a path relative to config.toml when possible."""
        import tkinter as tk
        from tkinter import filedialog
        types = ([('Excel workbooks', '*.xlsx *.xlsm *.xls'), ('All files', '*.*')] if kind == 'input'
                 else [('Style sheets', '*.css'), ('All files', '*.*')])
        start = self.resolve(current).parent if current else self.config_path.parent
        if not start.is_dir():
            start = self.config_path.parent
        with self.dialog_lock:
            root = tk.Tk()
            try:
                root.withdraw()
                root.attributes('-topmost', True)
                chosen = filedialog.askopenfilename(parent=root, initialdir=str(start), filetypes=types,
                                                    title='Choose a workbook' if kind == 'input' else 'Choose a style sheet')
            finally:
                root.destroy()
        if not chosen:
            return None
        path = Path(chosen).resolve()
        try:
            return path.relative_to(self.config_path.parent).as_posix()
        except ValueError:
            return path.as_posix()

    def choose_database(self, create):
        """Pick another database file (or a new one) in a native dialog and use it from now on:
        dictionary_cache.path in config.toml changes. Returns the path as written there, or None."""
        import tkinter as tk
        from tkinter import filedialog
        current = self.cache().path
        start = current.parent if current.parent.is_dir() else self.config_path.parent
        types = [('SQLite databases', '*.sqlite3 *.sqlite *.db'), ('All files', '*.*')]
        with self.dialog_lock:
            root = tk.Tk()
            try:
                root.withdraw()
                root.attributes('-topmost', True)
                if create:
                    chosen = filedialog.asksaveasfilename(parent=root, initialdir=str(start), filetypes=types,
                                                          defaultextension='.sqlite3', confirmoverwrite=False,
                                                          initialfile='dictionaries-new.sqlite3', title='New database')
                else:
                    chosen = filedialog.askopenfilename(parent=root, initialdir=str(start), filetypes=types,
                                                        title='Open a database')
            finally:
                root.destroy()
        if not chosen:
            return None
        return self.use_database(chosen, create)

    def use_database(self, chosen, create=False):
        from app.dictionary_cache import DictionaryCache
        path = Path(chosen).resolve()
        if create:
            DictionaryCache(path).create()
        elif not path.is_file():
            raise ValueError(f'{path.name} does not exist')
        else:
            from contextlib import closing
            with closing(sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)) as check:
                check.execute('SELECT 1 FROM results LIMIT 1')  # Not a database of this program: refuse it.
        try:
            value = path.relative_to(self.config_path.parent).as_posix()
        except ValueError:
            value = path.as_posix()
        text = config_doc.read_text(self.config_path)
        config_doc.save(self.config_path, [{'path': ['dictionary_cache', 'path'], 'value': value}], None,
                        config_doc.version(text))
        return value

    MEDIA_TYPES = {'.mp3': 'audio/mpeg', '.ogg': 'audio/ogg', '.wav': 'audio/wav', '.m4a': 'audio/mp4',
                   '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif',
                   '.webp': 'image/webp'}

    def media(self, name):
        """(bytes, content type) of a sound or image file in the audio folder or the output media folder;
        only plain file names with a known media extension (never a path, never SVG or HTML)."""
        kind = self.MEDIA_TYPES.get(Path(name).suffix.lower())
        if not kind or not name or name != Path(name).name or name.startswith('.') or '\\' in name:
            return None
        settings = self._settings()
        folders = [self_settings_audio(self),
                   self.resolve(settings.get('output', {}).get('directory', 'Output')) / 'media']
        for folder in folders:
            path = folder / name
            if path.is_file() and path.resolve().parent == folder.resolve():
                return path.read_bytes(), kind
        return None

    def dictionary(self, word, dictionary=None):
        from app.gui.tools import lookup_word
        with self.lookup_lock:
            result = lookup_word(self.config_path, word, dictionary=dictionary)
        others = result.pop('other_lexins', [])
        if others:  # In the background, so the result shows at once.
            threading.Thread(target=self._save_other_lexins, args=(result['word'], others), daemon=True).start()
        settings = self._settings()
        style = self.resolve(settings.get('style', {}).get('file', 'Styles/cards.css'))
        result['css'] = style.read_text(encoding='utf-8') if style.is_file() else ''
        return result

    def _save_other_lexins(self, word, translations):
        from app.gui.tools import save_other_lexins
        with self.extra_lookup_lock:
            try:
                save_other_lexins(self.config_path, word, translations)
            except Exception:  # Best effort: a later search or Database > Lexin in other languages saves it.
                pass

    def input_files(self):
        folder = self.config_path.parent
        found = []
        for pattern in ('*.xlsx', '*.xlsm', '*.xls', 'Input Excels/*.xlsx', 'Input Excels/*.xls'):
            found.extend(p.relative_to(folder).as_posix() for p in folder.glob(pattern)
                         if not p.name.startswith('~$'))
        return sorted(set(found), key=str.lower)

    def state(self, language):
        from app import __version__
        from app.sources import SOURCE_SPECS
        return {'strings': i18n.strings(language), 'languages': i18n.languages(),
                'config_path': str(self.config_path), 'app_version': __version__,
                'schema': config_doc.describe(self.config_path), 'input_files': self.input_files(),
                'style_files': self.style_files(),
                'cache_sources': list(SOURCE_SPECS), 'job': self.job_state()}

    def open_folder(self, what):
        settings = self._settings()
        folder = self.resolve(settings['output']['directory']) if what == 'output' else self.config_path.parent
        folder.mkdir(parents=True, exist_ok=True)
        if os.name == 'nt':
            os.startfile(folder)  # noqa: S606 - opens Explorer on a local folder
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(folder)])


def make_handler(app, port_holder):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'AnkiCardGeneratorGUI'

        def log_message(self, *args):  # Keep the terminal for useful messages.
            pass

        def _send(self, status, body, content_type='application/json', filename=None):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', content_type + '; charset=utf-8')
            if filename:
                self.send_header('X-Filename', filename)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'max-age=86400' if content_type == 'font/ttf' else 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy',
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
            self.end_headers()
            self.wfile.write(data)

        def _allowed_host(self):
            port = port_holder['port']
            host = self.headers.get('Host', '')
            origin = self.headers.get('Origin')
            hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
            return host in hosts and (origin is None or origin in {'http://' + h for h in hosts})

        def _authorized(self):
            return self._allowed_host() and secrets.compare_digest(
                self.headers.get('X-GUI-Token', ''), app.token)

        def _body(self):
            length = int(self.headers.get('Content-Length') or 0)
            if length > 2_000_000:
                raise ValueError('Request too large')
            return json.loads(self.rfile.read(length) or b'{}')

        def do_GET(self):
            if not self._allowed_host():
                return self._send(HTTPStatus.FORBIDDEN, {'error': 'Forbidden host'})
            route, _, query = self.path.partition('?')
            if route.startswith('/fonts/'):
                source = FONT_FILES.get(route[len('/fonts/'):])
                path = app.launcher.parent / 'fonts' / source if source else None
                if not path or not path.is_file():
                    return self._send(HTTPStatus.NOT_FOUND, {'error': 'Not found'})
                return self._send(HTTPStatus.OK, path.read_bytes(), 'font/ttf')
            if route.startswith('/media/'):
                # Pronunciations and images a dictionary result plays or shows (the Dictionary page).
                # Plain GET without the token, like the fonts: <audio> cannot send headers.
                found = app.media(unquote(route[len('/media/'):]))
                if found is None:
                    return self._send(HTTPStatus.NOT_FOUND, {'error': 'Not found'})
                return self._send(HTTPStatus.OK, *found)
            if route == '/' or route.startswith('/static/'):
                name = 'index.html' if route == '/' else route[len('/static/'):]
                if name not in STATIC_FILES:
                    return self._send(HTTPStatus.NOT_FOUND, {'error': 'Not found'})
                return self._send(HTTPStatus.OK, (STATIC / name).read_bytes(), STATIC_FILES[name])
            if not self._authorized():
                return self._send(HTTPStatus.FORBIDDEN, {'error': 'Missing or wrong session token'})
            params = {key: values[0] for key, values in parse_qs(query).items()}
            try:
                if route == '/api/state':
                    return self._send(HTTPStatus.OK, app.state(params.get('lang')))
                if route == '/api/files':
                    return self._send(HTTPStatus.OK, app.files(params.get('check')))
                if route == '/api/db/stats':
                    from app.gui.tools import audio_folder
                    stats = app.cache().stats()
                    stats['audio_folder'] = audio_folder(self_settings_audio(app))
                    return self._send(HTTPStatus.OK, stats)
                if route == '/api/db/search':
                    status = params.get('status') or None
                    if status not in (None, 'found', 'indirect', 'offline', 'not_found'):
                        raise ValueError('Unknown status filter')
                    return self._send(HTTPStatus.OK, app.cache().search(
                        params.get('q', ''), params.get('source') or None, status,
                        limit=min(int(params.get('limit', 100)), 500), offset=max(0, int(params.get('offset', 0)))))
                if route == '/api/db/forms':
                    return self._send(HTTPStatus.OK, app.cache().form_info(params.get('q', '').strip()[:200]))
                if route == '/api/db/entry':
                    entry = app.cache().entry(params.get('key', ''))
                    return self._send(HTTPStatus.OK if entry else HTTPStatus.NOT_FOUND, entry or {'error': 'Not found'})
                if route == '/api/job':
                    return self._send(HTTPStatus.OK, app.job_state(int(params.get('since', 0))))
            except (OSError, ValueError, ConfigError, sqlite3.Error) as exc:
                return self._send(HTTPStatus.BAD_REQUEST, {'error': str(exc)})
            return self._send(HTTPStatus.NOT_FOUND, {'error': 'Not found'})

        def do_POST(self):
            if not self._authorized():
                # Read the unwanted body first: replying with it unread can reset the connection on Windows.
                length = int(self.headers.get('Content-Length') or 0)
                if 0 < length <= 2_000_000:
                    self.rfile.read(length)
                return self._send(HTTPStatus.FORBIDDEN, {'error': 'Missing or wrong session token'})
            try:
                body = self._body()
                if self.path == '/api/save':
                    changes = body.get('changes', [])
                    if app.job and app.job.running and not workers_only(app.job, changes, body):
                        return self._send(HTTPStatus.CONFLICT, {'error': 'busy'})
                    new_version, warning = config_doc.save(
                        app.config_path, changes, body.get('sources_order'), body.get('version'))
                    if app.job and app.job.running:  # Worker settings during a run: count now, proxies at the next word.
                        for change in changes:
                            if change.get('path') == ['runtime', 'parallel_lookups']:
                                app.set_workers(change.get('value', 1))
                    return self._send(HTTPStatus.OK, {'version': new_version, 'warning': warning})
                if self.path == '/api/run':
                    kind = body.get('kind')
                    if kind == 'run':
                        extra = ['--database-only'] if body.get('database_only') else []
                    elif kind == 'check':
                        extra = ['--check']
                    elif kind == 'refresh_word':
                        from app.sources import SOURCE_SPECS
                        word, source = str(body.get('word') or '').strip(), body.get('source')
                        if not word or '\n' in word:
                            raise ValueError('Word must not be blank')
                        if source is not None and source not in SOURCE_SPECS:
                            raise ValueError('Unknown dictionary')
                        extra = ['--refresh-word=' + word] + (['--source', source] if source else [])
                        translation = body.get('translation')
                        if translation is not None:
                            from app.lexin_scraper import LEXIN_TRANSLATIONS
                            if source != 'lexin' or translation not in LEXIN_TRANSLATIONS:
                                raise ValueError('Unknown Lexin language')
                            extra += ['--lexin-translation', translation]
                    elif kind == 'refresh_offline':
                        extra = ['--refresh-offline']
                    elif kind == 'fetch_lexin':
                        if body.get('translation') not in ('persian', 'ukrainian'):
                            raise ValueError('Unknown Lexin language')
                        extra = ['--fetch-lexin', body['translation']]
                    elif kind == 'upgrade_cache':
                        extra = ['--upgrade-cache']
                    elif kind == 'clear_cache':
                        from app.sources import SOURCE_SPECS
                        source = body.get('source')
                        if source not in SOURCE_SPECS:
                            raise ValueError('Unknown dictionary')
                        extra = ['--clear-source-cache', source]
                    else:
                        raise ValueError('Unknown task')
                    app.start(kind, extra)
                    return self._send(HTTPStatus.OK, app.job_state())
                if self.path.startswith('/api/db/'):
                    if app.job and app.job.running:  # A run writes to the same database.
                        return self._send(HTTPStatus.CONFLICT, {'error': 'busy'})
                    cache = app.cache()
                    if self.path == '/api/db/delete':
                        keys = body.get('keys')
                        if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
                            raise ValueError('keys must be a list')
                        return self._send(HTTPStatus.OK, {'removed': cache.delete_keys(keys)})
                    if self.path == '/api/db/delete_matching':
                        status = body.get('status') or None
                        if status not in (None, 'found', 'indirect', 'offline', 'not_found'):
                            raise ValueError('Unknown status filter')
                        return self._send(HTTPStatus.OK, {'removed': cache.delete_matching(
                            str(body.get('q') or ''), body.get('source') or None, status)})
                    if self.path == '/api/db/forget_not_found':
                        return self._send(HTTPStatus.OK, {'removed': cache.delete_not_found(
                            body.get('source') or None, body.get('translation') or None)})
                    if self.path == '/api/db/not_found_audio':
                        from app.gui.tools import not_found_recordings
                        return self._send(HTTPStatus.OK, not_found_recordings(app.config_path, bool(body.get('delete'))))
                    if self.path == '/api/db/compact':
                        before, after = cache.compact()
                        return self._send(HTTPStatus.OK, {'before': before, 'after': after})
                if self.path == '/api/stop':
                    return self._send(HTTPStatus.OK, {'stopped': app.stop()})
                if self.path == '/api/skip':
                    return self._send(HTTPStatus.OK, {'skipped': app.skip()})
                if self.path == '/api/workers':
                    return self._send(HTTPStatus.OK, {'changed': app.set_workers(body.get('count', 1))})
                if self.path == '/api/settings/export':
                    from app.gui.tools import export_settings
                    return self._send(HTTPStatus.OK, export_settings(app.config_path), 'application/toml',
                                      f'{app.config_path.stem}-{time.strftime("%Y-%m-%d")}.toml')
                if self.path == '/api/settings/import':
                    if app.job and app.job.running:
                        return self._send(HTTPStatus.CONFLICT, {'error': 'busy'})
                    from app.gui.tools import import_settings
                    return self._send(HTTPStatus.OK, {'backup': import_settings(app.config_path, body.get('text'))})
                if self.path == '/api/template':
                    from app.gui.tools import XLSX, template_bytes
                    return self._send(HTTPStatus.OK, template_bytes(app.launcher.parent), XLSX, 'Template.xlsx')
                if self.path == '/api/db/export':
                    from app.gui.tools import word_list
                    status = body.get('status') or None
                    if status not in (None, 'found', 'indirect', 'offline', 'not_found'):
                        raise ValueError('Unknown status filter')
                    data, name, kind = word_list(app.cache(), body.get('scope'), body.get('format', 'xlsx'),
                                                 str(body.get('q') or ''), body.get('source') or None, status)
                    return self._send(HTTPStatus.OK, data, kind, name)
                if self.path == '/api/db/choose':
                    if app.job and app.job.running:
                        return self._send(HTTPStatus.CONFLICT, {'error': 'busy'})
                    return self._send(HTTPStatus.OK, {'path': app.choose_database(bool(body.get('create')))})
                if self.path == '/api/dictionary':
                    return self._send(HTTPStatus.OK, app.dictionary(str(body.get('word') or ''), body.get('dictionary')))
                if self.path == '/api/proxy/test':
                    from app.gui.tools import test_proxy
                    return self._send(HTTPStatus.OK, test_proxy(body.get('proxy', ''), app.config_path))
                if self.path == '/api/dictionary/choices':
                    from app.gui.tools import dictionary_choices
                    return self._send(HTTPStatus.OK, {'choices': dictionary_choices(app.config_path)})
                if self.path == '/api/browse':
                    kind = body.get('kind')
                    if kind not in ('input', 'style'):
                        raise ValueError('Unknown file kind')
                    return self._send(HTTPStatus.OK, {'path': app.browse(kind, str(body.get('current') or ''))})
                if self.path == '/api/open':
                    app.open_folder(body.get('what'))
                    return self._send(HTTPStatus.OK, {})
            except config_doc.ConflictError:
                return self._send(HTTPStatus.CONFLICT, {'error': 'conflict'})
            except RuntimeError as exc:
                return self._send(HTTPStatus.CONFLICT, {'error': str(exc)})
            except (OSError, ValueError, KeyError, ConfigError, sqlite3.Error) as exc:
                return self._send(HTTPStatus.BAD_REQUEST, {'error': str(exc)})
            return self._send(HTTPStatus.NOT_FOUND, {'error': 'Not found'})

    return Handler


def create_server(config_path, launcher, port=0):
    app = GuiApp(config_path, launcher)
    holder = {'port': port}
    server = ThreadingHTTPServer(('127.0.0.1', port), make_handler(app, holder))
    holder['port'] = server.server_address[1]
    server.daemon_threads = True
    return server, app


def serve(config_path, launcher, port=0, open_browser=True):
    server, app = create_server(config_path, launcher, port)
    url = f'http://127.0.0.1:{server.server_address[1]}/#token={app.token}'
    print(f'Settings GUI: {url}\nKeep this window open while you use the GUI. Press Ctrl+C here to close it.', flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if app.job and app.job.running:
            app.job.process.kill()
        server.server_close()
    return 0
