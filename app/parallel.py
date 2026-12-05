"""Parallel lookups: helper workers look the next words up ahead of a run and save them in the dictionary
cache; the run itself stays one word at a time and finds them saved. Card order, the report, Skip and Stop
therefore work as before. Each worker has its own browser and HTTP session, optionally through its own proxy
(runtime.worker_proxies). The number of workers can change while a run goes on (WORKERS_FILE_ENV)."""
import os
import random
import threading
import time
from pathlib import Path

MAX_WORKERS = 3
WORKERS_FILE_ENV = 'ANKI_CARD_GENERATOR_WORKERS_FILE'
LOOKAHEAD = 30  # Words a helper may run ahead of the run.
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


def apply_proxy(context, proxy):
    """Send a SourceContext's requests and browser through proxy ('' = direct). Call before its first lookup."""
    context.proxy = proxy
    if proxy:
        context.session.proxies = requests_proxies(proxy)
    return context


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


class Prefetcher:
    """Helper workers 1..count-1 look words up ahead of the run (worker 0). items: [(number, word)] in run
    order; lookup(context, number, word) does one word's lookups with that worker's context and returns
    True when it asked a dictionary (False: everything was saved already)."""

    def __init__(self, config, items, lookup, context_factory, count, log=print):
        self.config, self.items, self.lookup, self.factory, self.log = config, items, lookup, context_factory, log
        self.count = count
        self.position = 0  # Index into items of the word the run is on.
        self.claimed = {}  # Item index -> threading.Event, set when that word is done.
        self.fetched_by = {}  # Item index -> number of the helper that asked a dictionary for it.
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.threads = {}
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
        with self.lock:
            for index in range(self.position + 1, min(len(self.items), self.position + 1 + LOOKAHEAD)):
                if index not in self.claimed:
                    self.claimed[index] = threading.Event()
                    return index, self.claimed[index]
        return None, None

    def _work(self, number):
        proxy = worker_proxy(self.config, number)
        context, closing = None, False
        try:
            context = apply_proxy(self.factory(self.config), proxy)
            context.stop_event = self.stopping  # A wait after HTTP 429 ends when the run does.
            self.log(f'  Worker {number + 1} started ({shown_proxy(proxy)})', flush=True)
            while not self.stopping.is_set():
                with self.lock:
                    if number >= self.count:  # Fewer workers asked for: close its browser (frees memory);
                        del self.threads[number]  # resize starts a new one when it is asked for again.
                        closing = True
                        break
                index, done = self._next()
                if index is None:
                    if self.position + 1 >= len(self.items):
                        break
                    self.stopping.wait(0.3)
                    continue
                fresh = True
                try:
                    fresh = self.lookup(context, *self.items[index]) is not False
                    if fresh:
                        self.fetched_by[index] = number
                except BaseException:  # The run looks the word up again and reports what went wrong.
                    pass
                finally:
                    done.set()
                    del context.errors[:]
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
                self.fetched_by[index] = 0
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
        number = self.fetched_by.get(index)
        return '' if number is None else f'worker {number + 1} ({shown_proxy(worker_proxy(self.config, number))})'

    def close(self, timeout=120):
        """Let the helpers finish their current word and close their browsers."""
        self.stopping.set()
        deadline = time.monotonic() + timeout
        with self.lock:
            threads = list(self.threads.values())
        for thread in threads:
            thread.join(max(0.1, deadline - time.monotonic()))
