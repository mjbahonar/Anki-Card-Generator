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
import zipfile

from app.app_config import ConfigError
from app.card_style import read_style, style_name
from app.gui import config_doc, i18n
from app.parallel import MAX_WORKERS

STATIC = Path(__file__).with_name('static')
STATIC_FILES = {'index.html': 'text/html', 'app.css': 'text/css', 'rail.css': 'text/css', 'calm.css': 'text/css', 'mac.css': 'text/css',
                'app.js': 'text/javascript', 'theme.js': 'text/javascript'}
# Persian interface font (OFL), shared with the cards: fonts/ next to main.py.
FONT_FILES = {'Vazirmatn.ttf': '_Vazirmatn.ttf', 'Vazirmatn-Bold.ttf': '_Vazirmatn-Bold.ttf'}
# The window's own look, kept in Cache/gui.json (the browser's storage changes with the port or can be cleared).
LOOK = {'theme': 'calm|classic|mac', 'mode': 'auto|light|dark', 'log': 'open|closed', 'lang': '[a-z]{2,3}'}
PROGRESS = re.compile(r'^\[(\d+)/(\d+)\] (.*)$')
FETCH_STATUS = re.compile(r'^(?:OK|EMPTY|FAIL)\s+(.*?)(?: \| .*)?$')  # --fetch-lexin: "[3/9] FAIL  bok | why".
MAX_LINES = 20000


PARALLEL_JOBS = ('run', 'fetch_lexin', 'fetch_lexin_audio')  # Jobs whose parallel lookups can change while they run.
WORKER_SETTINGS = (['runtime', 'parallel_lookups'], ['runtime', 'worker_proxies'])


def self_settings_audio(app, database=None):
    """The audio folder, Audio/<database name>, of the open database (or of database, a path), from
    config.toml as saved."""
    from app.app_config import database_audio_dir
    try:
        settings = app._settings()
    except Exception:
        settings = {}
    return database_audio_dir(app.resolve(settings.get('audio', {}).get('directory', 'Audio') or 'Audio'),
                              database or settings.get('dictionary_cache', {}).get('path'))


def search_sources(dictionary):
    """The Dictionary page's dictionary choice as a search_index source filter: None for every dictionary."""
    from app.search_index import LEXIN_LANGUAGES
    choice = str(dictionary or 'all')
    if choice == 'all':
        return None
    name, _, translation = choice.partition(':')
    if name == 'lexin' and translation and translation != 'all':
        return [('lexin', LEXIN_LANGUAGES.get(translation, translation))]
    return [(name, None)]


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
        self.seen = 0  # Lines added so far (self.lines keeps only the last MAX_LINES).
        self.ended = threading.Event()
        self.line_lock = threading.Lock()

    def add_line(self, line):
        with self.line_lock:
            self.lines.append(line)
            self.seen += 1
            if len(self.lines) > MAX_LINES:
                del self.lines[:1000]

    def recent(self, count):
        with self.line_lock:
            return list(self.lines[-count:]) if count > 0 else []

    def read(self):
        for line in self.process.stdout:
            line = line.rstrip('\r\n')
            match = PROGRESS.match(line.strip())
            if match:
                status = FETCH_STATUS.match(match[3]) if self.kind.startswith('fetch_lexin') else None
                self.progress = {'current': int(match[1]), 'total': int(match[2]),
                                 'word': status[1] if status else match[3]}
            self.add_line(line)
        self.returncode = self.process.wait()
        self.ended.set()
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
        self.look_file = self.launcher.parent / 'Cache' / 'gui.json'
        self.look_lock = threading.Lock()
        self.job = None
        self.lock = threading.Lock()
        self.dialog_lock = threading.Lock()
        self.lookup_lock = threading.Lock()  # One dictionary lookup (and browser) at a time.
        self.lookup_cancel = threading.Event()  # Set by Stop on the Dictionary page.
        self.extra_lookup_lock = threading.Lock()  # Saving a new word in the other Lexin languages, one at a time.
        self._dictionaries = {}  # Database path -> (file stamp, dictionaries saved in it).
        self.indexing = {}  # Database name -> what the search indexer is doing there (shown on the Dictionary page).
        self.worker_tests = []  # The run monitor's last test of each worker (app.gui.monitor).
        self._chromium = None  # Folder of the downloaded browser once found; looking for it takes a second.

    # Tasks -----------------------------------------------------------------
    def look(self):
        """Theme, light/dark, log column and language the window was last used with; {} when nothing is saved."""
        try:
            saved = json.loads(self.look_file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        return {key: saved[key] for key, allowed in LOOK.items()
                if isinstance(saved, dict) and re.fullmatch(allowed, str(saved.get(key, '')))}

    def save_look(self, changes):
        for key, value in changes.items():
            if key not in LOOK or not re.fullmatch(LOOK[key], str(value)):
                raise ValueError('Unknown look setting')
        with self.look_lock:  # Two quick changes arrive on two threads; neither may undo the other.
            look = {**self.look(), **changes}
            self.look_file.parent.mkdir(exist_ok=True)
            self.look_file.write_text(json.dumps(look), encoding='utf-8')
        return look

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
                    self.job.workers = min(MAX_WORKERS, max(1, int(self._settings().get('runtime', {}).get('parallel_lookups', 1))))
                except (OSError, ValueError, TypeError, tomllib.TOMLDecodeError):
                    self.job.workers = 1
            threading.Thread(target=self.job.read, daemon=True).start()
            if kind in PARALLEL_JOBS:  # Worker tests and Telegram reports while it runs.
                from app.gui.monitor import RunMonitor
                self.worker_tests = []
                RunMonitor(self, self.job).start()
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
        count = min(MAX_WORKERS, max(1, int(count)))
        job.workers_file.write_text(str(count), encoding='utf-8')
        job.workers = count
        return True

    def job_state(self, since=0):
        job = self.job
        if not job:
            return {'kind': None, 'running': False, 'lines': [], 'next': 0}
        with job.line_lock:  # Positions count every line added (job.seen): the oldest are dropped after MAX_LINES.
            first = job.seen - len(job.lines)
            lines = job.lines[max(0, since - first):] if since <= job.seen else list(job.lines)
            seen = job.seen
        return {'kind': job.kind, 'running': job.running, 'returncode': job.returncode,
                'stopping': job.stopping, 'progress': job.progress, 'workers': job.workers,
                'worker_tests': self.worker_tests, 'lines': lines, 'next': seen}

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
        state = {'input_files': self.input_files(), 'style_files': self.style_files(), 'style_names': self.style_names()}
        if check is not None:
            state['exists'] = bool(check.strip()) and self.resolve(check.strip()).is_file()
        return state

    def input_form(self, body):
        """(path, input settings) of the word list as the form has it, saved or not."""
        number = lambda value: int(value) if str(value).strip().isdigit() else str(value)  # As config_doc saves it.
        file = str(body.get('file') or '').strip()
        path = self.resolve(file)
        if not path.is_file():
            raise ValueError(f'File not found: {path.name}')
        return path, {'file': file, 'sheet': number(body.get('sheet', 0)), 'word_column': number(body.get('word_column', 0)),
                      'header': bool(body.get('header', True)), 'deduplicate': bool(body.get('deduplicate', True))}

    def input_info(self, body):
        """What is in the word list the form names (app.input_info)."""
        from app.app_config import Config, load_config
        from app.input_info import input_info
        path, form = self.input_form(body)
        saved = load_config(self.config_path, check_files=False)
        try:
            return input_info(Config(saved.path, {**saved.data, 'input': {**saved.section('input'), **form}}))
        except PermissionError:
            raise ValueError(f'{path.name} cannot be read now; close it in Excel') from None

    def last_mark(self, body):
        """How far the runs got in the word list the form names (app.input_progress)."""
        from app.app_config import Config
        from app.input_progress import progress
        path, form = self.input_form(body)
        try:
            last_row = str(body.get('last_row') or 0)
            return progress(Config(self.config_path, {'input': form}), int(last_row) if last_row.isdigit() else 0)
        except PermissionError:
            raise ValueError(f'{path.name} cannot be read now; close it in Excel') from None
        except (KeyError, zipfile.BadZipFile) as exc:
            raise ValueError(f'{path.name} cannot be read: {exc}') from None

    def style_files(self):
        folder = self.config_path.parent
        return sorted((p.relative_to(folder).as_posix() for p in folder.glob('Styles/*.css')),
                      key=lambda name: (name != 'Styles/cards.css', name.lower()))  # Classic, the base, first.

    def style_names(self):
        return {name: style_name(self.config_path.parent / name) for name in self.style_files()}

    BROWSE = {  # What /api/browse can choose: the dialog's title and file types.
        'input': ('Choose a workbook or a text file', ('Word lists (Excel or text)', '*.xlsx *.xlsm *.xls *.txt')),
        'style': ('Choose a style sheet', ('Style sheets', '*.css')),
        'database': ('Choose a database', ('SQLite databases', '*.sqlite3 *.sqlite *.db')),
        'browser': ('Choose a browser (Chrome, Edge or another Chromium)', *([('Programs', '*.exe')] if os.name == 'nt' else [])),
        'folder': ('Choose a folder',),
    }

    def setup_state(self):
        """What the Setup page shows: packages, browser, files and folders, shortcuts (app.first_run)."""
        from app import first_run
        settings = self._settings()
        if not self._chromium:
            self._chromium = first_run.chromium_ready()
        file = self.resolve(settings.get('input', {}).get('file', '')) if settings.get('input', {}).get('file') else None
        return {'python': sys.version.split()[0], 'python_path': sys.executable, 'packages': first_run.packages(),
                'chromium': self._chromium, 'browsers': first_run.installed_browsers(),
                'browser': str(settings.get('runtime', {}).get('browser', '') or ''),
                'browser_ok': self.browser_ok(settings), 'shortcuts': first_run.shortcuts(),
                'input_missing': file.name if file and not file.is_file() and file.suffix.lower() == '.xlsx' else ''}

    def browser_ok(self, settings=None):
        """Whether the browser runtime.browser names is there; None when that could not be checked."""
        from app import first_run
        chosen = str((settings or self._settings()).get('runtime', {}).get('browser', '') or '').strip()
        if not chosen:
            if not self._chromium:
                self._chromium = first_run.chromium_ready()
            return None if self._chromium is None else bool(self._chromium)
        if chosen.lower() in first_run.BROWSERS:
            return chosen.lower() in first_run.installed_browsers()
        return self.resolve(chosen).is_file()

    def path_state(self, value):
        """{'exists', 'folder', 'bytes'} of a path as the form has it."""
        path = self.resolve(value) if value.strip() else None
        found = bool(path and path.exists())
        return {'exists': found, 'folder': bool(found and path.is_dir()),
                'bytes': path.stat().st_size if found and path.is_file() else 0}

    def make_input(self):
        """The first word list: a copy of Template.xlsx under the name in input.file. Never replaces a file."""
        path = self.resolve(self._settings()['input']['file'])
        if path.suffix.lower() != '.xlsx':
            raise ValueError('The input file must end with .xlsx')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write((self.launcher.parent / 'Template.xlsx').read_bytes())
        return path.name

    def first_download(self):
        """At the start of the window: download the browser when the one to use is Chromium and it is not there."""
        try:
            if not str(self._settings().get('runtime', {}).get('browser', '') or '').strip() and self.browser_ok() is False:
                self.start('setup', ['--setup', 'browser'])
                return True
        except (OSError, ValueError, RuntimeError):
            pass
        return False

    def browse(self, kind, current=''):
        """Native "Open file" dialog on this computer; returns a path relative to config.toml when possible."""
        import tkinter as tk
        from tkinter import filedialog
        title, *types = self.BROWSE[kind]
        start = self.resolve(current) if current else self.config_path.parent
        if kind != 'folder':
            start = start.parent
        if not start.is_dir():
            start = self.config_path.parent
        with self.dialog_lock:
            root = tk.Tk()
            try:
                root.withdraw()
                root.attributes('-topmost', True)
                if kind == 'folder':
                    chosen = filedialog.askdirectory(parent=root, initialdir=str(start), title=title)
                else:
                    chosen = filedialog.askopenfilename(parent=root, initialdir=str(start), title=title,
                                                        filetypes=[*types, ('All files', '*.*')])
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

    def media(self, name, database=None):
        """(bytes, content type) of a sound or image file in the audio folder (of database, a name from
        search_databases, or the open one) or the output media folder; only plain file names with a known
        media extension (never a path, never SVG or HTML)."""
        kind = self.MEDIA_TYPES.get(Path(name).suffix.lower())
        if not kind or not name or name != Path(name).name or name.startswith('.') or '\\' in name:
            return None
        settings = self._settings()
        folders = [self_settings_audio(self, self.search_database(database) if database else None),
                   self.resolve(settings.get('output', {}).get('directory', 'Output')) / 'media']
        for folder in folders:
            path = folder / name
            if path.is_file() and path.resolve().parent == folder.resolve():
                return path.read_bytes(), kind
        if kind.startswith('audio/'):  # Kept only inside the database (its audio folder moved or emptied).
            from app.dictionary_cache import DictionaryCache
            path = self.search_database(database) if database else self.cache().path
            if path and Path(path).is_file():
                data = DictionaryCache(path).stored_sound(name) or DictionaryCache(path).archived(name)
                if data:
                    return data, kind
        return None

    def chosen_databases(self, databases=None):
        """The databases the Dictionary page reads: those named (None: all of them), in search order."""
        paths = self.search_databases()
        return paths if databases is None else [path for path in paths if path.stem in set(databases)]

    def dictionary(self, word, dictionary=None, databases=None):
        """The Dictionary page's answer for a word from the chosen databases. The open database (the one in
        config.toml) answers like a run, looking up what is not saved yet, but only when it is chosen and the
        dictionary can be looked up online for this language; every chosen database adds what it has saved
        (a dictionary or Lexin language the lookup did not cover). Each section names its database (db)."""
        from app.gui.tools import dictionary_choices, lookup_word
        from app.lexin_scraper import split_lookup
        from app.search_index import find_sound, saved_cards
        from app.sources import SOURCE_SPECS
        from app.app_config import database_audio_dir
        choice = str(dictionary or 'all')
        chosen = self.chosen_databases(databases)
        current = self.cache().path.resolve()
        online = {c['id'] for c in dictionary_choices(self.config_path)}
        if current in chosen and (choice in ('all', 'lexin:all') or choice in online):
            with self.lookup_lock:
                self.lookup_cancel.clear()  # A Stop pressed before this lookup began is not for it.
                result = lookup_word(self.config_path, word, dictionary=choice, cancel=self.lookup_cancel)
            for source in result['sources']:
                source['db'] = current.stem
            result['audio_db'] = current.stem
        else:
            text = ' '.join(str(word).split())
            if not text or len(text) > 200:
                raise ValueError('Type a word to look up')
            settings = self._settings()
            result = {'word': text, 'lookup': split_lookup(text, settings.get('language', {}).get('source', 'no'))[0],
                      'sources': [], 'suggestions': [], 'audio': '', 'audio_db': '', 'other_lexins': []}
        # One card per dictionary (each Lexin language apart): the one looked up just now, else the newest saved
        # in a chosen database (a copy such as Template may keep an older version of the same word).
        tried = {(s['name'], s['translation'] or '') for s in result['sources'] if s['status'] == 'ok'}
        name, _, translation = choice.partition(':')
        wanted = None if choice == 'all' else {(name, None if translation in ('', 'all') else translation)}
        audio_root = self.resolve(self._settings().get('audio', {}).get('directory', 'Audio') or 'Audio')
        word_text = result['lookup'] or result['word']
        best = {}
        for order, path in enumerate(chosen):
            for card in saved_cards(path, word_text, wanted, database_audio_dir(audio_root, path)):
                ident = (card['source'], card['translation'] if card['source'] == 'lexin' else '')
                if ident in tried:
                    continue
                rank = (card['saved_at'], -order)
                if ident not in best or rank > best[ident][0]:
                    best[ident] = (rank, card, path)
        for _, card, path in sorted(best.values(), key=lambda item: -item[0][1]):  # In database order.
            spec = SOURCE_SPECS.get(card['source'])
            result['sources'].append({
                'name': card['source'], 'title': spec.title if spec else card['source'], 'rtl': bool(spec and spec.rtl),
                'status': 'ok', 'html': card['html'], 'message': '', 'cached': True, 'offline': False,
                'translation': card['translation'], 'db': path.stem})
            if not result['audio'] and card['sound']:
                result['audio'], result['audio_db'] = card['sound'], path.stem
        if not result['audio']:  # The headword recording saved in a chosen database's audio folder.
            accent = self._settings().get('audio', {}).get('english_accent', 'us')
            for path in chosen:
                from app.dictionary_cache import DictionaryCache
                sound = find_sound(database_audio_dir(audio_root, path), word_text, accent, DictionaryCache(path).has_sound)
                if sound:
                    result['audio'], result['audio_db'] = sound, path.stem
                    break
        if any(s['status'] == 'ok' for s in result['sources']):
            result['suggestions'] = []
        from app.form_notes import page_links
        for source in result['sources']:
            source['html'] = page_links(source['html'])
        others = result.pop('other_lexins', [])
        if others:  # In the background, so the result shows at once.
            threading.Thread(target=self._save_other_lexins, args=(result['word'], others), daemon=True).start()
        settings = self._settings()
        style = self.resolve(settings.get('style', {}).get('file', 'Styles/cards.css'))
        result['css'] = read_style(style) if style.is_file() else ''
        return result

    # Full-text search (search_index) -------------------------------------
    def dictionary_list(self, databases=None):
        """The Dictionary page's dictionary picker: every dictionary saved in the chosen databases (Lexin once per
        translation language) and every dictionary that can be looked up online for the source language.
        Each: {id, source, translation, enabled (on in the settings), saved, online}."""
        from app.gui.tools import dictionary_choices
        from app.search_index import dictionaries
        choices = {c['id']: dict(c, saved=False, online=True) for c in dictionary_choices(self.config_path)}
        for path in self.chosen_databases(databases):
            stamp = (str(path), path.stat().st_mtime if path.is_file() else 0)
            if self._dictionaries.get(str(path), (None,))[0] != stamp:
                self._dictionaries[str(path)] = (stamp, dictionaries(path))
            for source, translation in self._dictionaries[str(path)][1]:
                ident = f'lexin:{translation}' if source == 'lexin' else source
                choices.setdefault(ident, {'id': ident, 'source': source, 'translation': translation,
                                           'enabled': False, 'saved': False, 'online': False})['saved'] = True
        return list(choices.values())

    def search_databases(self):
        from app import search_index
        return search_index.databases(self.cache().path)

    def search_database(self, name):
        """The path of a database by its name (file name without extension); only databases searched."""
        for path in self.search_databases():
            if path.stem == name:
                return path
        raise ValueError('Unknown database')

    def search(self, query, databases=None, dictionary=None):
        """Full-text search. databases: the names to search (None: all of them); dictionary: the Dictionary
        page's choice ('all', 'lexin:all', 'lexin:persian', 'oxford' ...), which dictionaries' rows to show."""
        from app import search_index
        query = str(query or '').strip()[:200]
        paths = self.search_databases()
        if databases is not None:
            paths = [path for path in paths if path.stem in set(databases)]
        sources = search_sources(dictionary)
        result = search_index.search(paths, query, sources=sources) if query else {'query': '', 'sections': []}
        result['status'] = self.search_status()
        return result

    def search_status(self):
        from app import search_index
        found = search_index.status(self.search_databases())
        for item in found:
            item['state'] = self.indexing.get(item['db'], '')
        return found

    def search_card(self, database, ref):
        from app import search_index
        from app.form_notes import page_links
        found = search_index.card(self.search_database(database), ref)
        if found is None:
            return None
        settings = self._settings()
        style = self.resolve(settings.get('style', {}).get('file', 'Styles/cards.css'))
        found['css'] = read_style(style) if style.is_file() else ''
        found['db'] = database
        found['html'] = page_links(found['html'])
        if not found.get('audio'):
            from app.app_config import database_audio_dir
            root = self.resolve(settings.get('audio', {}).get('directory', 'Audio') or 'Audio')
            from app.dictionary_cache import DictionaryCache
            path = self.search_database(database)
            found['audio'] = search_index.find_sound(database_audio_dir(root, path), found.get('word', ''),
                                                     settings.get('audio', {}).get('english_accent', 'us'),
                                                     DictionaryCache(path).has_sound if path else None)
        return found

    def index_forever(self, pause=0.2, idle=30):
        """Background search indexer (one thread while the GUI is open): index_once again and again, quickly
        while there is work, every idle seconds when there is none."""
        while True:
            time.sleep(pause if self.index_once(pause) else idle)

    def index_once(self, pause=0):
        """One pass over the databases. The index is created in a database once (after a backup copy) while
        no run is going; then what waits in its queue is indexed in a small batch. During a run the batches
        are smaller, so the run's own saves wait as little as possible. True when there was work."""
        from app import search_index
        busy = bool(self.job and self.job.running)
        worked = False
        try:
            paths = self.search_databases()
        except Exception:
            paths = []
        for path in paths:
            name = path.stem
            try:
                db = search_index.connect(path)
                try:
                    if not search_index.has_index(db):
                        if busy:
                            self.indexing[name] = 'waiting'
                            continue
                        self.indexing[name] = 'backup'
                        search_index.back_up(path)
                        search_index.create(db)
                    elif not busy:
                        search_index.upgrade(db)  # An index from an earlier version: queue what changed.
                    if search_index.queued(db):
                        self.indexing[name] = 'indexing'
                        search_index.update(db, limit=10 if busy else 100)
                        worked = True
                    else:
                        self.indexing.pop(name, None)
                finally:
                    db.close()
            except Exception as exc:  # Busy file, full disk ...: tried again later.
                self.indexing[name] = f'error: {exc}'
                worked = False
            time.sleep(pause if not busy else max(pause, 1))
        return worked

    def start_indexer(self):
        threading.Thread(target=self.index_forever, daemon=True, name='search-indexer').start()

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
        for pattern in ('*.xlsx', '*.xlsm', '*.xls', '*.txt', 'Input Excels/*.xlsx', 'Input Excels/*.xls',
                        'Input Excels/*.txt'):
            found.extend(p.relative_to(folder).as_posix() for p in folder.glob(pattern)
                         if not p.name.startswith('~$') and p.name.lower() != 'requirements.txt')
        return sorted(set(found), key=str.lower)

    def state(self, language):
        from app import __version__
        from app.gui.tools import SITE_URLS
        from app.sources import SOURCE_SPECS
        return {'strings': i18n.strings(language), 'languages': i18n.languages(),
                'config_path': str(self.config_path), 'app_version': __version__,
                'schema': config_doc.describe(self.config_path), 'input_files': self.input_files(),
                'style_files': self.style_files(), 'style_names': self.style_names(),
                'cache_sources': list(SOURCE_SPECS), 'source_titles': {name: spec.title for name, spec in SOURCE_SPECS.items()},
                'site_urls': SITE_URLS, 'job': self.job_state()}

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
                media_query = {key: values[0] for key, values in parse_qs(query).items()}
                try:
                    found = app.media(unquote(route[len('/media/'):]), media_query.get('db') or None)
                except ValueError:
                    found = None
                if found is None:
                    return self._send(HTTPStatus.NOT_FOUND, {'error': 'Not found'})
                return self._send(HTTPStatus.OK, *found)
            if route == '/' or route.startswith('/static/'):
                name = 'index.html' if route == '/' else route[len('/static/'):]
                if name not in STATIC_FILES:
                    return self._send(HTTPStatus.NOT_FOUND, {'error': 'Not found'})
                data = (STATIC / name).read_bytes()
                if name == 'index.html':  # The saved look goes with the page, so it is right from the first paint.
                    saved = ''.join(f' data-saved-{key}="{value}"' for key, value in app.look().items())
                    data = data.replace(b'<html ', f'<html{saved} '.encode(), 1)
                return self._send(HTTPStatus.OK, data, STATIC_FILES[name])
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
                if route == '/api/search':
                    names = params.get('dbs')
                    return self._send(HTTPStatus.OK, app.search(
                        params.get('q', ''), None if names is None else [n for n in names.split('|') if n],
                        params.get('dict')))
                if route == '/api/search/status':
                    return self._send(HTTPStatus.OK, {'status': app.search_status()})
                if route == '/api/search/card':
                    found = app.search_card(params.get('db', ''), params.get('ref', ''))
                    return self._send(HTTPStatus.OK if found else HTTPStatus.NOT_FOUND, found or {'error': 'Not found'})
                if route == '/api/job':
                    return self._send(HTTPStatus.OK, app.job_state(int(params.get('since', 0))))
                if route == '/api/setup':
                    return self._send(HTTPStatus.OK, app.setup_state())
                if route == '/api/path':
                    return self._send(HTTPStatus.OK, app.path_state(params.get('check', '')))
                if route == '/api/monitor':
                    from app.gui import monitor
                    return self._send(HTTPStatus.OK, monitor.card_state(app))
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
                    elif kind == 'fetch_lexin_audio':
                        if body.get('which') not in ('missing', 'input', 'all'):
                            raise ValueError('Unknown choice of forms')
                        extra = ['--fetch-lexin-audio', body['which']]
                    elif kind == 'setup':
                        extra = ['--setup']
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
                if self.path == '/api/look':
                    return self._send(HTTPStatus.OK, app.save_look(body))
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
                    return self._send(HTTPStatus.OK, import_settings(app.config_path, body.get('text')))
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
                    names = body.get('databases')
                    return self._send(HTTPStatus.OK, app.dictionary(str(body.get('word') or ''), body.get('dictionary'),
                                                                    names if isinstance(names, list) else None))
                if self.path == '/api/proxy/test':
                    from app.gui.tools import test_proxy
                    return self._send(HTTPStatus.OK, test_proxy(body.get('proxy', ''), app.config_path))
                if self.path.startswith('/api/monitor/'):  # The Telegram card (app.gui.monitor).
                    from app.gui import monitor
                    from app import telegram
                    config = monitor.settings(app)
                    token = str(body.get('token') or '').strip() or telegram.read_token(app.config_path)
                    proxy = str(body.get('telegram_proxy', config['telegram_proxy']) or '').strip()
                    try:
                        if self.path == '/api/monitor/save':
                            version = monitor.save_card(app, body)
                            return self._send(HTTPStatus.OK, {'version': version, **monitor.card_state(app)})
                        if self.path == '/api/monitor/chats':
                            return self._send(HTTPStatus.OK, {'chats': telegram.find_chats(token, proxy)})
                        if self.path == '/api/monitor/message':
                            chat = str(body.get('telegram_chat_id', config['telegram_chat_id']) or '').strip()
                            telegram.send(token, chat, '✅ Anki Card Generator: test message. Reports of runs '
                                                       'will come here.', proxy)
                            return self._send(HTTPStatus.OK, {'sent': True})
                    except telegram.TelegramError as exc:
                        return self._send(HTTPStatus.BAD_REQUEST, {'error': str(exc)})
                if self.path == '/api/dictionary/stop':
                    app.lookup_cancel.set()
                    return self._send(HTTPStatus.OK, {})
                if self.path == '/api/dictionary/choices':
                    names = body.get('databases')
                    return self._send(HTTPStatus.OK, {'choices': app.dictionary_list(names if isinstance(names, list) else None)})
                if self.path == '/api/input/mark':
                    return self._send(HTTPStatus.OK, app.last_mark(body))
                if self.path == '/api/input/info':
                    return self._send(HTTPStatus.OK, app.input_info(body))
                if self.path == '/api/browse':
                    kind = body.get('kind')
                    if kind not in app.BROWSE:
                        raise ValueError('Unknown file kind')
                    return self._send(HTTPStatus.OK, {'path': app.browse(kind, str(body.get('current') or ''))})
                if self.path == '/api/setup/shortcut':
                    from app.first_run import set_shortcut
                    return self._send(HTTPStatus.OK, {'shortcuts': set_shortcut(body.get('where'), body.get('on') is True)})
                if self.path == '/api/setup/input':
                    return self._send(HTTPStatus.OK, {'name': app.make_input()})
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
    downloading = app.first_download()
    if downloading:
        url = url.replace('/#', '/?page=setup#')
    print(f'Settings GUI: {url}\nKeep this window open while you use the GUI. Press Ctrl+C here to close it.', flush=True)
    app.start_indexer()
    if downloading:
        print('Downloading the browser the program needs; its progress is in the window.', flush=True)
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
