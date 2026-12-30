"""What the program needs before it can run: Python packages, a browser and, on Windows, its shortcuts.

Only the standard library is used at the top, because main.py calls ensure_packages() before it imports
anything that may still be missing. The Setup page of the settings window shows the same things.
"""
from importlib import metadata
import importlib
import importlib.util
import os
from pathlib import Path
import re
import signal
import site
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / 'requirements.txt'
IMPORT_NAMES = {'beautifulsoup4': 'bs4', 'pillow': 'PIL', 'python-dotenv': 'dotenv', 'gtts': 'gtts'}
OPTIONAL = ('xlrd', 'wakepy')  # Old .xls files; keeping the computer awake. The program starts without them.
SHORTCUT = 'Anki Card Generator.lnk'
BROWSERS = ('chrome', 'msedge')  # runtime.browser: these, a browser's own path, or '' = the downloaded Chromium.


# Python packages -------------------------------------------------------------
def _numbers(version):
    return tuple(int(part) for part in re.findall(r'\d+', version)[:4])


def packages(requirements=REQUIREMENTS):
    """[{'name', 'needs', 'version', 'ok'}] for every line of requirements.txt; version is '' when it is missing."""
    found = []
    for line in Path(requirements).read_text(encoding='utf-8').splitlines():
        match = re.match(r'\s*([A-Za-z0-9._-]+)\s*(?:>=\s*([\d.]+))?', line.split('#')[0])
        if not match:
            continue
        name, minimum = match[1], match[2]
        try:
            version = metadata.version(name) or '?'
        except metadata.PackageNotFoundError:
            module = IMPORT_NAMES.get(name.lower(), name.replace('-', '_'))
            version = '?' if importlib.util.find_spec(module) else ''  # There, but without pip's record of it.
        ok = bool(version) and (not minimum or version == '?' or _numbers(version) >= _numbers(minimum))
        found.append({'name': name, 'needs': name + (f'>={minimum}' if minimum else ''), 'version': version, 'ok': ok})
    return found


def missing_packages(requirements=REQUIREMENTS):
    return [item['name'] for item in packages(requirements) if not item['ok']]


def _needed(names):
    return [name for name in names if name.lower() not in OPTIONAL]


def install_packages():
    """pip install what is missing, with this Python. Only that: the whole of requirements.txt would also make pip
    replace versions other programs of this Python use. Returns pip's exit code."""
    needs = [item['needs'] for item in packages() if not item['ok']]
    code = _run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '--retries', '2', *needs]) if needs else 0
    importlib.invalidate_caches()
    if site.ENABLE_USER_SITE and os.path.isdir(site.getusersitepackages()):
        site.addsitedir(site.getusersitepackages())  # pip may just have made this folder.
    return code


def ensure_packages():
    """Called first by main.py: install what requirements.txt names and this Python does not have yet."""
    if sys.version_info < (3, 11):
        raise SystemExit(f'Python 3.11 or newer is needed; this is {sys.version.split()[0]}. '
                         'Get it from https://www.python.org/downloads/')
    missing = missing_packages()
    if not missing or not _needed(missing) and '--gui' not in sys.argv:  # Only when the window starts, not at every run.
        return
    print(f'Downloading the Python packages this program needs ({", ".join(missing)}) ...', flush=True)
    code = install_packages()
    missing = missing_packages()
    if missing and not _needed(missing):
        print(f'Going on without {", ".join(missing)}; the Setup page can download it later.\n', flush=True)
        return
    if missing:
        raise SystemExit(f'These packages could not be installed (pip ended with {code}): {", ".join(missing)}.\n'
                         f'Check the internet connection and start the program again, or run:\n'
                         f'  "{sys.executable}" -m pip install -r "{REQUIREMENTS}"')
    print('Packages are ready.\n', flush=True)


# Browser ---------------------------------------------------------------------
def browser_options(config):
    """How Playwright starts the browser of runtime.browser: keyword arguments for chromium.launch()."""
    chosen = str(config.data.get('runtime', {}).get('browser', '') or '').strip()
    if not chosen:
        return {}
    if chosen.lower() in BROWSERS:
        return {'channel': chosen.lower()}
    return {'executable_path': str(config.resolve(chosen))}


def chromium_folders():
    """The folders Playwright keeps its own Chromium in, for the installed Playwright version."""
    done = subprocess.run([sys.executable, '-m', 'playwright', 'install', '--dry-run', 'chromium'],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
    return [Path(found.strip()) for found in re.findall(r'^\s*Install location:\s*(.+)$', done.stdout, re.M)]


def chromium_ready():
    """The folder of the downloaded Chromium, '' when a part of it is missing, None when Playwright did not say where
    it should be (a busy computer): not known to be missing, so the window does not download it by itself."""
    folders = []
    for _ in range(2):
        try:
            folders = chromium_folders()
        except (OSError, subprocess.SubprocessError):
            pass
        if folders:
            break
    if not folders:
        return None
    if not all((folder / 'INSTALLATION_COMPLETE').is_file() for folder in folders):
        return ''
    return str(folders[0])


def installed_browsers():
    """{'chrome': path, 'msedge': path} of the browsers already on this computer, where Playwright looks for them."""
    if os.name == 'nt':
        places = {'chrome': r'Google\Chrome\Application\chrome.exe', 'msedge': r'Microsoft\Edge\Application\msedge.exe'}
        roots = [os.environ.get(name) for name in ('LOCALAPPDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)')]
        candidates = {name: [Path(root) / place for root in roots if root] for name, place in places.items()}
    elif sys.platform == 'darwin':
        candidates = {'chrome': [Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')],
                      'msedge': [Path('/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge')]}
    else:
        candidates = {'chrome': [Path('/opt/google/chrome/chrome')], 'msedge': [Path('/opt/microsoft/msedge/msedge')]}
    return {name: str(path) for name, paths in candidates.items() for path in paths[::-1] if path.is_file()}


def install_browser(stop=lambda: False):
    """Download Playwright's Chromium (about 300 MB on Windows). Returns the exit code; 2 when stopped."""
    return _run([sys.executable, '-m', 'playwright', 'install', 'chromium'], stop)


def setup(what='all', stop=lambda: False):
    """main.py --setup: download what is missing. Returns an exit code."""
    code = 0
    if what in ('all', 'packages'):
        if missing_packages():
            print('Downloading Python packages ...', flush=True)
            code = install_packages()
        print('FAIL Python packages: ' + ', '.join(missing_packages()) if missing_packages() else 'OK Python packages', flush=True)
        code = code if missing_packages() else 0
    if what in ('all', 'browser') and not code:
        if not chromium_ready():
            print('Downloading the browser (Chromium) ...', flush=True)
            code = install_browser(stop)
            if code == 2 and stop():
                print('Run stopped: the browser is not downloaded', flush=True)
                return 2
        ready = chromium_ready()
        if not ready:
            print('FAIL browser: the download did not finish. Check the internet connection and try again, or choose '
                  'the Chrome or Edge of this computer (runtime.browser)', flush=True)
            return code or 1
        print(f'OK browser: {ready}', flush=True)
        code = 0
    return code


def _run(command, stop=lambda: False):
    """Run a download and pass its lines on; progress bars become plain percentages. 2 when stop() asked to end it."""
    import threading
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding='utf-8', errors='replace', start_new_session=os.name != 'nt')

    def show():
        for line in process.stdout:
            line = re.sub(r'\x1b\[[0-9;]*m', '', line)
            bar = re.search(r'\|\s*(\d+% of .+)$', line.rstrip())
            text = '  ' + bar[1] if bar else line.rstrip()
            if text.strip():
                print(text, flush=True)

    reader = threading.Thread(target=show, daemon=True)
    reader.start()
    try:
        while True:
            try:
                code = process.wait(0.5)
                break
            except subprocess.TimeoutExpired:
                if stop():
                    _end(process)
                    reader.join(5)
                    return 2
    except KeyboardInterrupt:
        _end(process)
        raise
    reader.join(5)
    return code


def _end(process):
    """End a download and the processes it started."""
    if os.name == 'nt':
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(10)


# Shortcuts with the program's icon (Windows) ---------------------------------
def shortcut_folders():
    """{'start': Start menu, 'desktop': Desktop, 'folder': this program's folder}; {} where there are no .lnk files."""
    if os.name != 'nt':
        return {}
    import ctypes
    found = {}
    for name, number in (('start', 2), ('desktop', 16)):  # CSIDL_PROGRAMS, CSIDL_DESKTOPDIRECTORY (also in OneDrive).
        buffer = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, number, None, 0, buffer) == 0 and buffer.value:
            found[name] = Path(buffer.value)
    return {**found, 'folder': ROOT}


def shortcuts():
    return {name: (folder / SHORTCUT).is_file() for name, folder in shortcut_folders().items()}


def set_shortcut(where, on):
    """Make or remove one shortcut with add-shortcut.ps1. Returns shortcuts()."""
    folders = shortcut_folders()
    if where not in folders:
        raise ValueError('Shortcuts are made on Windows only' if not folders else 'Unknown place for a shortcut')
    if on:
        done = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'add-shortcut.ps1'),
                               '-Folder', str(folders[where]), '-Python', sys.executable],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        if done.returncode or not (folders[where] / SHORTCUT).is_file():
            raise ValueError('The shortcut could not be made: ' + (done.stderr.strip() or done.stdout.strip())[:300])
    else:
        (folders[where] / SHORTCUT).unlink(missing_ok=True)
    return shortcuts()
