"""Parallel lookups: helper workers look the next words up ahead of a run and save them in the dictionary
cache; the run itself stays one word at a time and finds them saved. Card order, the report, Skip and Stop
therefore work as before. Each worker has its own browser and HTTP session, optionally through its own proxy
(runtime.worker_proxies). The number of workers can change while a run goes on (WORKERS_FILE_ENV)."""
import os
import random
import threading
import time
from pathlib import Path

MAX_WORKERS = 10  # Each has its own browser (about 200-300 MB) and, best, its own proxy.
WORKERS_FILE_ENV = 'ANKI_CARD_GENERATOR_WORKERS_FILE'
LOOKAHEAD = 200  # Words helpers may run ahead of the run (runtime.lookahead); they are saved as they go.
MAX_LOOKAHEAD = 5000
PROXY_SCHEMES = ('http://', 'https://', 'socks5://')


def worker_count(config):
    return min(MAX_WORKERS, max(1, int(config.section('runtime').get('parallel_lookups', 1))))


def worker_proxy(config, number):
    """Proxy URL of worker number (0 = the run itself), '' for a direct connection."""
    proxies = config.section('runtime').get('worker_proxies', [])
    return proxies[number].strip() if number < len(proxies) else ''


def requests_proxies(proxy):
    """proxies= for requests ({} = direct); socks5 becomes socks5h, so names are also looked up through the proxy."""
    if not proxy:
        return {}
    if proxy.lower().startswith('socks5://'):
        proxy = 'socks5h://' + proxy[len('socks5://'):]
    return {'http': proxy, 'https': proxy}


def browser_proxy(proxy):
    """proxy= for Playwright's browser, which ignores a user name and password inside the address."""
    from urllib.parse import unquote, urlsplit
    parts = urlsplit(proxy)
    if parts.username is None:
        return {'server': proxy}
    if parts.scheme.lower().startswith('socks'):
        raise ValueError('The browser cannot use a SOCKS5 proxy with a password; use an http:// address of that proxy, '
                         'or a local proxy program without a password')
    return {'server': f"{parts.scheme}://{parts.netloc.rsplit('@', 1)[1]}",
            'username': unquote(parts.username), 'password': unquote(parts.password or '')}


def apply_proxy(context, proxy):
    """Send a SourceContext's requests and browser through proxy ('' = direct). Call before its first lookup."""
    context.proxy = proxy
    if proxy:
        context.session.proxies = requests_proxies(proxy)
    return context


def switch_proxy(context, proxy):
    """Send a SourceContext through another connection from its next lookup: downloads at once, the browser
    by closing it (the next browser lookup starts one through the new proxy)."""
    context.proxy = proxy
    context.session.proxies = requests_proxies(proxy)
    for close in (lambda: context.browser.close(), lambda: context.playwright.stop()):
        try:
            close()
        except Exception:
            pass
    context.browser = context.playwright = None
    context.browser_error = None  # Perhaps the old proxy was the reason.


class LiveProxies:
    """runtime.worker_proxies and runtime.lookahead as config.toml has them now: the settings GUI may save new
    ones during a run. The file is read again only when it changed; a file that cannot be read or has wrong
    values keeps the previous ones."""

    def __init__(self, config):
        self.path = Path(config.path)
        self.stamp = self._stamp()
        self.proxies = list(config.section('runtime').get('worker_proxies', []))
        self.ahead = config.section('runtime').get('lookahead', LOOKAHEAD)
        self.lock = threading.Lock()

    def _stamp(self):
        try:
            return self.path.stat().st_mtime_ns
        except OSError:
            return None

    def _refresh(self):
        stamp = self._stamp()
        if stamp == self.stamp:
            return
        self.stamp = stamp
        try:
            import tomllib
            runtime = tomllib.loads(self.path.read_text(encoding='utf-8')).get('runtime', {})
        except (OSError, ValueError):
            return
        proxies = runtime.get('worker_proxies', [])
        if (isinstance(proxies, list) and len(proxies) <= MAX_WORKERS
                and all(isinstance(p, str) and (not p.strip() or p.strip().lower().startswith(PROXY_SCHEMES))
                        for p in proxies)):
            self.proxies = proxies
        ahead = runtime.get('lookahead', LOOKAHEAD)
        if type(ahead) is int and 1 <= ahead <= MAX_LOOKAHEAD:
            self.ahead = ahead

    def proxy(self, number):
        """Proxy URL of worker number (0 = the run itself), '' for a direct connection."""
        with self.lock:
            self._refresh()
            return self.proxies[number].strip() if number < len(self.proxies) else ''

    def lookahead(self):
        """How many words helpers may look up ahead of the run."""
        with self.lock:
            self._refresh()
            return self.ahead


def requested_workers(default):
    """The worker count the settings GUI asked for during the run, or default."""
    path = os.environ.get(WORKERS_FILE_ENV)
    if not path:
        return default
    try:
        value = int(Path(path).read_text(encoding='utf-8').strip())
    except (OSError, ValueError):
        return default
    return min(MAX_WORKERS, max(1, value))


def shown_proxy(proxy):
    """host:port only, so a user name or password in the URL is never printed."""
    return proxy.rsplit('@', 1)[-1] if proxy else 'direct'


def word_pause(config):
    """Seconds to wait after a word that asked a site: runtime.word_delay_seconds, plus a random 0-1 s
    when runtime.random_delay is on (an even rhythm looks less like a person to some sites)."""
    runtime = config.section('runtime')
    return runtime['word_delay_seconds'] + (random.uniform(0, 1) if runtime.get('random_delay', False) else 0)


FAILS_TO_REST = 3  # Words in a row a worker may fail before it is set aside.
REST_SECONDS = (300, 600, 1200, 1800)  # Set aside again soon after it came back: a longer rest.


class WorkerHealth:
    """Sets a worker aside for a while when its words keep failing (a proxy that stopped working, for
    example), so the others go on instead of the whole run stopping. The last worker that can still work is
    never set aside: when every connection fails, the run's own rule (words failed in a row) decides."""

    def __init__(self, log=print):
        self.lock = threading.Lock()
        self.fails, self.until, self.rests = {}, {}, {}
        self.last = {}  # Worker -> its last word's outcome (True / False); unknown after a rest.
        self.log = log

    def resting(self, number):
        """True while worker number is set aside; when its rest is over it tries again (a first failure
        then sets it aside at once, for longer)."""
        with self.lock:
            until = self.until.get(number)
            if until is None:
                return False
            if time.monotonic() < until:
                return True
            if until == float('inf'):
                return True  # Stopped for good (retire).
            del self.until[number]
            self.fails[number] = FAILS_TO_REST - 1
            self.last.pop(number, None)  # Not "failing" until it has tried again.
        self.log(f'  Worker {number + 1} is back: trying again', flush=True)
        return False

    def record(self, number, ok, error='', proxy='', active=()):
        """One word's outcome for worker number. active: the workers in use now."""
        with self.lock:
            self.last[number] = bool(ok)
            if ok:
                self.fails[number] = self.rests[number] = 0
                return False
            self.fails[number] = self.fails.get(number, 0) + 1
            if self.fails[number] < FAILS_TO_REST:
                return False
            if not any(n != number and n not in self.until for n in active):
                return False  # The last worker that can still work goes on.
            level = self.rests.get(number, 0)
            seconds = REST_SECONDS[min(level, len(REST_SECONDS) - 1)]
            self.rests[number], self.fails[number] = level + 1, 0
            self.until[number] = time.monotonic() + seconds
        self.log(f'  Worker {number + 1} set aside for {seconds // 60} min: {FAILS_TO_REST} words failed in a row '
                 f'({shown_proxy(proxy)}){": " + error if error else ""}', flush=True)
        return True

    def retire(self, number):
        """Worker number stopped (its browser could not start, for example): the others no longer wait for it."""
        with self.lock:
            self.until[number] = float('inf')

    def available(self, active):
        """The workers in active that are not set aside."""
        with self.lock:
            return [n for n in active if n not in self.until]

    def all_failing(self, active):
        """Every worker in use is set aside or stopped, or its last word failed: no connection works."""
        with self.lock:
            return all(n in self.until or self.last.get(n) is False for n in active)


def connection_error(exc):
    """exc looks like a connection problem (refused, reset, timeout, HTTP error, time limit), not like
    "this word is not in the dictionary" (Ordbøkene and Dict.com raise ValueError for that)."""
    try:
        import requests
        if isinstance(exc, requests.RequestException):
            return True
    except ImportError:
        pass
    text = f'{type(exc).__name__}: {exc}'
    return isinstance(exc, (TimeoutError, ConnectionError, OSError)) or any(
        mark in text for mark in ('Timeout', 'net::ERR', 'time limit', 'HTTP 4', 'HTTP 5', 'SSL', 'Connection'))


def word_failed(errors):
    """A word's lookup failed when a dictionary itself reported an error (not only a missing recording).
    Used only when the lookup does not say itself (context.lookup_failed)."""
    return any('audio' not in str(e.get('source', '')) for e in errors)


class Prefetcher:
    """Helper workers 1..count-1 look words up ahead of the run (worker 0). items: [(number, word)] in run
    order; lookup(context, number, word) does one word's lookups with that worker's context and returns
    True when it asked a dictionary (False: everything was saved already)."""

    def __init__(self, config, items, lookup, context_factory, count, log=print):
        self.config, self.items, self.lookup, self.factory, self.log = config, items, lookup, context_factory, log
        self.count = count
        self.position = 0  # Index into items of the word the run is on.
        self.claimed = {}  # Item index -> threading.Event, set when that word is done.
        self.fetched_by = {}  # Item index -> (worker number, proxy it used) when it asked a dictionary.
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.threads = {}
        self.live = LiveProxies(config)  # Proxies saved in the settings GUI during the run.
        self.health = WorkerHealth(log)  # A helper whose words keep failing rests; the run itself never does.
        self.resize(count)

    def resize(self, count):
        count = min(MAX_WORKERS, max(1, count))
        if count != self.count:
            self.log(f'Parallel lookups: {count}', flush=True)
        with self.lock:  # Together with _work's exit check, so a worker is never lost between the two.
            self.count = count
            for number in range(1, count):
                if number not in self.threads and not self.stopping.is_set():
                    thread = threading.Thread(target=self._work, args=(number,), daemon=True,
                                              name=f'lookup-worker-{number}')
                    self.threads[number] = thread
                    thread.start()

    def claim(self, index):
        """The run is at items[index]: returns the Event to wait for when a helper has it, else None (the
        run looks it up itself)."""
        with self.lock:
            self.position = index
            event = self.claimed.get(index)
            if event is None:
                self.claimed[index] = done = threading.Event()
                done.set()
                return None
            return event

    def _next(self):
        ahead = self.live.lookahead()
        with self.lock:
            for index in range(self.position + 1, min(len(self.items), self.position + 1 + ahead)):
                if index not in self.claimed:
                    self.claimed[index] = threading.Event()
                    return index, self.claimed[index]
        return None, None

    def _work(self, number):
        proxy = self.live.proxy(number)
        context, closing = None, False
        try:
            context = apply_proxy(self.factory(self.config), proxy)
            context.copy_to_anki = False  # Helpers only save to the database; the run copies what its deck uses.
            context.stop_event = self.stopping  # A wait after HTTP 429 ends when the run does.
            context.worker_label = f'worker {number + 1} ({shown_proxy(proxy)})'
            self.log(f'  Worker {number + 1} started ({shown_proxy(proxy)})', flush=True)
            while not self.stopping.is_set():
                with self.lock:
                    if number >= self.count:  # Fewer workers asked for: close its browser (frees memory);
                        del self.threads[number]  # resize starts a new one when it is asked for again.
                        closing = True
                        break
                proxy = self.live.proxy(number)
                if proxy != context.proxy:  # Saved in the settings GUI during the run.
                    switch_proxy(context, proxy)
                    context.worker_label = f'worker {number + 1} ({shown_proxy(proxy)})'
                    self.log(f'  Worker {number + 1}: new connection ({shown_proxy(proxy)})', flush=True)
                if self.health.resting(number):
                    self.stopping.wait(2)
                    continue
                index, done = self._next()
                if index is None:
                    if self.position + 1 >= len(self.items):
                        break
                    self.stopping.wait(0.3)
                    continue
                fresh, error = True, ''
                context.lookup_failed = None  # The lookup sets it: a dictionary itself failed for this word.
                try:
                    fresh = self.lookup(context, *self.items[index]) is not False
                    if fresh:
                        self.fetched_by[index] = (number, context.proxy)  # The proxy it really used.
                    said = getattr(context, 'lookup_failed', None)
                    errors = [e for e in context.errors if word_failed([e])]
                    failed = bool(errors) if said is None else bool(said)
                    error = (str(said) if isinstance(said, str) else
                             str(errors[0].get('message', '')) if errors else '') if failed else ''
                except BaseException as exc:  # The run looks the word up again and reports what went wrong.
                    said = getattr(context, 'lookup_failed', None)
                    failed = True if said is None else bool(said)  # "Not in this dictionary" is no failure.
                    error = str(said) if isinstance(said, str) else str(exc)
                finally:
                    done.set()
                    del context.errors[:]
                self.health.record(number, not failed, error[:160], context.proxy, range(self.count))
                if fresh:  # Saved results need no pause: no site was asked.
                    self.stopping.wait(word_pause(self.config))
        except Exception as exc:
            self.log(f'  Worker {number + 1} stopped: {exc}', flush=True)
        finally:
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if closing:
                self.log(f'  Worker {number + 1} closed', flush=True)

    def help_once(self, context):
        """While the run waits for a helper: the run (worker 1) looks the next free word up with its own
        context. Returns False when there was none. Skip and Stop (BaseException) still reach the run; a
        failed word is left for the run to look up again and report."""
        index, done = self._next()
        if index is None:
            return False
        errors = len(context.errors)
        fresh = True
        try:
            fresh = self.lookup(context, *self.items[index]) is not False
            if fresh:
                self.fetched_by[index] = (0, getattr(context, 'proxy', ''))
        except Exception:
            pass
        finally:
            done.set()
            del context.errors[errors:]
        if fresh:
            self.stopping.wait(word_pause(self.config))
        return True

    def helper_of(self, index):
        """'worker 2 (127.0.0.1:10808)' when a helper looked items[index] up, else ''."""
        found = self.fetched_by.get(index)  # The proxy that worker used then (it can change during a run).
        return '' if found is None else f'worker {found[0] + 1} ({shown_proxy(found[1])})'

    def close(self, timeout=120):
        """Let the helpers finish their current word and close their browsers."""
        self.stopping.set()
        deadline = time.monotonic() + timeout
        with self.lock:
            threads = list(self.threads.values())
        for thread in threads:
            thread.join(max(0.1, deadline - time.monotonic()))
