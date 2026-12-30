"""Source registry and adapters. User choices live only in config.toml."""

from contextlib import contextmanager
from dataclasses import dataclass
import html
import json
import re
import hashlib
from io import BytesIO
from pathlib import Path
import shutil
import sqlite3
import xml.etree.ElementTree as ET
import time
from urllib.parse import quote, urljoin, urlparse

from bs4 import BeautifulSoup
from PIL import UnidentifiedImageError
import requests

from app.lexin_scraper import audio_filename, normalize_headword, scrape_and_process_lexin


@dataclass(frozen=True)
class SourceSpec:
    title: str
    languages: tuple = ()        # Empty means any language.
    rtl: bool = False


# This order defines the permanent V4 Anki schema, independent of enabled/order settings.
SOURCE_SPECS = {
    'lexin': SourceSpec('Lexin · Norwegian–English', ('no', 'nb', 'nn')),
    'google_translate': SourceSpec('Google Translate'),
    'dict_com': SourceSpec('Dict.com', ('no', 'nb', 'en')),
    'fastdic': SourceSpec('Fastdic', ('en',), True),
    'faraazin': SourceSpec('Faraazin', ('en',), True),
    'b_amooz': SourceSpec('B-Amooz', ('en',), True),
    'dictionary_com': SourceSpec('Dictionary.com', ('en',)),
    'thesaurus': SourceSpec('Thesaurus.com', ('en',)),
    'google_dictionary': SourceSpec('Google Dictionary', ('en',)),
    'cambridge': SourceSpec('Cambridge Dictionary', ('en',)),
    'images': SourceSpec('Images'),
    'oxford': SourceSpec("Oxford Learner's Dictionary", ('en',)),
    'bokmalsordboka': SourceSpec('Bokmålsordboka', ('no', 'nb', 'nn')),
    'nynorskordboka': SourceSpec('Nynorskordboka', ('no', 'nb', 'nn')),
}


def supported(name, language):
    return not SOURCE_SPECS[name].languages or language in SOURCE_SPECS[name].languages


def clean_html(markup, extra_tags=(), extra_attributes=()):
    soup = BeautifulSoup(str(markup), 'html.parser')
    for tag in soup.select('script, style, iframe, svg, button, input, form, link, audio, mtab, .ex-tooltip'):
        tag.decompose()
    allowed = {'div', 'span', 'p', 'br', 'hr', 'b', 'strong', 'em', 'i', 'ul', 'ol', 'li',
               'dl', 'dt', 'dd', 'table', 'caption', 'thead', 'tbody', 'tr', 'td', 'th', 'h2', 'h3', 'h4', 'sup', 'sub', 'img', 'a'} | set(extra_tags)
    for tag in list(soup.find_all(True)):
        if tag.name == 'sense':
            tag.name = 'div'
            tag['class'] = ['dc-sense']
        if tag.name not in allowed:
            tag.unwrap()
            continue
        tag.attrs = {k: v for k, v in tag.attrs.items()
                     if k in {'class', 'lang', 'colspan', 'rowspan', 'src', 'alt', 'dir', 'href', *extra_attributes}}
        if tag.name == 'a' and not str(tag.get('href', '')).startswith(('https://', 'http://')):
            tag.unwrap()
            continue
        if re.search(r'url\s*\(|expression|@import|javascript:', str(tag.get('style', '')), re.I):
            tag.attrs.pop('style')  # Inline styles may set colors/fonts, never load resources.
        if tag.get('dir') not in ('ltr', 'rtl', 'auto'):
            tag.attrs.pop('dir', None)
        if tag.name == 'img':
            src = tag.get('src', '')
            if not src or '/' in src or '\\' in src or ':' in src:
                tag.decompose()
    return str(soup)


def block(name, content, rtl=None):
    content = clean_html(content)
    parsed = BeautifulSoup(content, 'html.parser')
    if not parsed.get_text(strip=True) and not parsed.find('img'):
        raise ValueError('No usable dictionary content received')
    direction = SOURCE_SPECS[name].rtl if rtl is None else rtl
    return (f'<div class="gt-container source-container" dir="{"rtl" if direction else "ltr"}">'
            f'<div class="gt-title">{html.escape(SOURCE_SPECS[name].title)}</div>'
            f'<hr class="gt-separator"><div class="source-content">{content}</div></div>')


def rate_limit_seconds(runtime):
    """First wait after HTTP 429, in seconds: runtime.rate_limit_wait_minutes (default 0.5). Settings saved by
    v5.19.0 may still give rate_limit_wait_seconds instead."""
    if 'rate_limit_wait_minutes' in runtime:
        return runtime['rate_limit_wait_minutes'] * 60
    return runtime.get('rate_limit_wait_seconds', 30)


def wait_text(seconds):
    """'45 s', '2 min', '1.5 min'."""
    return f'{seconds:g} s' if seconds < 60 else f'{round(seconds / 60, 1):g} min'


class SourceContext:
    def __init__(self, config):
        self.config = config
        self.language = config.section('language')['source']
        self.request_timeout = config.section('runtime')['timeout_seconds']
        self.source_deadline = None
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': 'Mozilla/5.0'})
        self.browser = self.playwright = None
        self.browser_error = None
        self.audio_dir = config.audio_dir()
        self.images_dir = config.resolve(config.section('output')['directory']) / 'media'
        self.media = set()
        self.errors = []
        self.lexin_results = {}
        self.lexin_audio_attempted = set()
        self.store_skipped, self.offline_reason = False, ''
        from app.dictionary_cache import DictionaryCache
        cache = config.data.get('dictionary_cache', {})
        self.dictionary_cache = (DictionaryCache(config.resolve(cache.get('path', 'Cache/dictionaries.sqlite3')))
                                 if cache.get('enabled', True) else None)
        self.cache_capture = None
        self.last_cache_hit = False
        self.definitely_absent = False  # Set by a dictionary that answered "not in it"; reset before each lookup.
        self.proxy = ''  # runtime.worker_proxies (app.parallel.apply_proxy).
        self.worker_label = ''  # Names the worker in the HTTP 429 line when several look words up.
        self.audio_downloads = 0  # Recordings fetched from a site (not reused from the Audio folder).
        self.fastdic_pages = {}  # word -> the Fastdic page just looked up or read from the database (headword audio).
        self.dictionary_pages = {}  # (oxford|cambridge, word) -> the saved pages of the word (headword audio).
        self.recent_archives = {}  # filename -> data of the files of pages just looked up (keep_archive).
        self.copy_to_anki = True  # False: [media].anki_directory is left alone (database-only runs, helpers).
        self.kept_sounds = set()  # Recordings known to be kept in the database (keep_sound).

    def archive_image(self, remote, data, image_format, caption):
        if self.cache_capture is None:
            return
        suffix = {'JPEG': '.jpg', 'PNG': '.png', 'GIF': '.gif', 'WEBP': '.webp'}.get(image_format, '.bin')
        filename = hashlib.sha256(data).hexdigest() + suffix
        self.keep_archive(filename, data)
        self.cache_capture['documents'].append({'url': remote, 'caption': caption, 'assets': {remote: filename}})

    RECENT_ARCHIVES = 400  # Files of pages just looked up, also when not saved (their recordings, play buttons).

    def keep_archive(self, filename, data):
        """A file of the page being saved: stored in the database with its result, never in a folder."""
        self.cache_capture['archive'][filename] = data
        if len(self.recent_archives) >= self.RECENT_ARCHIVES:
            self.recent_archives.pop(next(iter(self.recent_archives)))
        self.recent_archives[filename] = data

    def archived(self, filename):
        """A file archived with a saved page: one just looked up, else the one in the database; None."""
        data = self.recent_archives.get(filename)
        if data is None and self.dictionary_cache is not None:
            try:
                data = self.dictionary_cache.archived(filename) or self.dictionary_cache.stored_sound(filename)
            except sqlite3.Error:
                data = None
        return data

    def restore_audio(self, path):
        """True when path (a file of the audio folder) is there, taken back from the database if needed."""
        path = Path(path)
        if path.is_file():
            return True
        if self.dictionary_cache is None:
            return False
        try:
            data = self.dictionary_cache.stored_sound(path.name)
        except sqlite3.Error:
            return False
        if not data:
            return False
        from app.dictionary_cache import write_file
        write_file(path, data)
        self.kept_sounds.add(path.name)  # Already in the database.
        return True

    def keep_sound(self, path):
        """Keep a recording of the audio folder inside the database too (once per run and name)."""
        if (self.dictionary_cache is None or path.name in self.kept_sounds or path.suffix.lower() != '.mp3'
                or path.parent != self.audio_dir.resolve()):
            return
        self.kept_sounds.add(path.name)
        try:
            if not self.dictionary_cache.has_sound(path.name):
                self.dictionary_cache.store_sound(path.name, path.read_bytes())
        except (OSError, sqlite3.Error) as exc:
            self.kept_sounds.discard(path.name)
            self.issue(path.name, 'sound_store', exc)

    def capture_entry(self, markup, url):
        """Archive original entry HTML and its directly exposed image/audio files."""
        if self.cache_capture is None:
            return
        url = str(url)
        from app.dictionary_cache import SLIM_SOURCES, slim_page
        page = slim_page(markup) if self.cache_capture.get('source') in SLIM_SOURCES else str(markup)
        document = {'url': url, 'html': page, 'assets': {}}
        self.cache_capture['documents'].append(document)
        soup = BeautifulSoup(page, 'html.parser')  # Media of removed parts (ads) is not archived.
        urls = []
        for node in soup.select('img[src], audio[src], audio source[src], [data-src-mp3]'):
            if node.name == 'img' and node.find_parent(class_='tts-btn'):
                continue  # Replay icons are UI controls, not dictionary illustrations.
            value = node.get('data-src-mp3') or node.get('src')
            if value:
                urls.append((urljoin(url, value), 'image' if node.name == 'img' else 'audio'))
        for remote, kind in dict.fromkeys(urls):
            if not remote.startswith(('https://', 'http://')):
                continue
            try:
                if remote in self.cache_capture['urls']:
                    filename = self.cache_capture['urls'][remote]
                else:
                    response = self.session.get(remote, timeout=self.timeout)
                    response.raise_for_status()
                    data = response.content
                    self.check_budget()
                    if kind == 'audio':
                        if len(data) < 128 or not (data.startswith(b'ID3') or (data[0] == 255 and data[1] & 224 == 224)):
                            raise ValueError('Dictionary audio is not MP3')
                        suffix = '.mp3'
                    elif data.lstrip().startswith((b'<svg', b'<?xml')):
                        root = ET.fromstring(data)
                        if root.tag.rsplit('}', 1)[-1] != 'svg':
                            raise ValueError('Dictionary image response is not SVG')
                        suffix = '.svg'
                    else:
                        from PIL import Image
                        with Image.open(BytesIO(data)) as image:
                            suffix = {'JPEG': '.jpg', 'PNG': '.png', 'GIF': '.gif', 'WEBP': '.webp'}.get(image.format)
                            image.verify()
                        if not suffix:
                            raise ValueError('Unsupported dictionary image format')
                    filename = hashlib.sha256(remote.encode()).hexdigest() + suffix
                    self.keep_archive(filename, data)
                    self.cache_capture['urls'][remote] = filename
                document['assets'][remote] = filename
            except Exception as exc:
                document.setdefault('media_errors', []).append({'url': remote, 'message': str(exc)})
                message = (f'Could not archive {kind}: {remote} | '
                           + ('Response is not a supported image' if isinstance(exc, UnidentifiedImageError)
                              else str(exc)))
                self.issue(self.cache_capture['word'], 'dictionary_media', message)

    def cache_result(self, name, word, loader, audio=False, key_extra=None, alias=None):
        """word is what is looked up; alias is the text as written (e.g. "en skål") for audio bookkeeping."""
        from app.dictionary_cache import cache_key
        self.last_cache_hit = False
        self.last_not_found = False
        self.last_offline = False
        self.store_skipped = False  # An answer built because the dictionary could not be reached: not saved.
        self.offline_reason = ''
        self.last_lexin_missed = False
        self.last_other_bases = False
        if self.dictionary_cache is None:
            return loader()
        key = cache_key(name, word, self.config, audio, key_extra)
        written = alias or word
        try:
            cached = (None if self.config.data.get('dictionary_cache', {}).get('refresh', False)
                      else self.dictionary_cache.get(key, self))
            if (cached is None and name == 'lexin' and self.config.section('sources').get('lexin', {}).get('entries', 2) == 1
                    and not self.config.data.get('dictionary_cache', {}).get('refresh', False)):
                # Pre-multiple-entry caches hold one entry, so they only satisfy entries = 1.
                import json
                legacy = json.loads(key)
                legacy[3].pop('adapter_revision', None)
                legacy[3].pop('entries', None)
                legacy_key = json.dumps(legacy, sort_keys=True, ensure_ascii=False)
                cached = self.dictionary_cache.get(legacy_key, self)
            form_entries = self.config.section('sources').get('lexin', {}).get('form_entries')
            outdated_absence = (cached is not None and not cached[0] and name == 'lexin'
                                and not lexin_absence_current(cached[2], self.config))
            if ((cached is None or outdated_absence) and name == 'lexin' and form_entries is not None
                    and not self.config.data.get('dictionary_cache', {}).get('refresh', False)):
                # Results saved by 5.8.0-5.9.0 had form_entries in their key; reuse them instead of refetching.
                import json
                older = json.loads(key)
                older[3]['form_entries'] = form_entries
                cached = self.dictionary_cache.get(json.dumps(older, sort_keys=True, ensure_ascii=False), self) or cached
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.issue(word, 'dictionary_cache', exc)
            cached = None
        if cached is not None and not cached[0] and name == 'lexin' and not lexin_absence_current(cached[2], self.config):
            cached = None  # Saved before inflected forms were checked (or with another form_entries): check again.
        if cached is not None and not cached[0] and name == 'oxford' and not oxford_absence_current(cached[2]):
            cached = None  # "Not in Oxford" decided with older headword matching: ask Oxford again.
        if cached is not None:
            content, sound, documents = cached
            self.last_not_found = not content
            self.remember_page(name, word, documents)
            if name == 'lexin':
                self.lexin_results[written] = (content, sound)
                if audio:
                    self.lexin_audio_attempted.add(written)
            self.last_cache_hit = True
            return content
        previous = self.cache_capture
        capture = {'word': word, 'source': name, 'documents': [], 'archive': {}, 'urls': {}, 'media': set()}
        self.cache_capture = capture
        errors = len(self.errors)
        self.definitely_absent = False
        self.absent_details = {}
        try:
            content = loader()
            self.check_budget()
            self.remember_page(name, word, capture['documents'])  # Also when not saved: its recordings.
            if (not content and self.definitely_absent
                    and not any(e['source'] not in ('media_copy', 'dictionary_media') for e in self.errors[errors:])):
                # The dictionary answered and the word is not in it: remember that, so later runs skip it.
                try:
                    details = dict(self.absent_details)
                    if name == 'oxford':  # Decided with this headword matching (oxford_absence_current).
                        from app.oxford_scraper import MATCH_RULES
                        details.setdefault('match_rules', MATCH_RULES)
                    self.dictionary_cache.put(key, name, word, '', '', [dict(not_found=True, **details)], [])
                except (OSError, sqlite3.Error) as exc:
                    self.issue(word, 'dictionary_cache', exc)
                return content
            # Optional archive failures must not discard valid card text/audio.
            # Incomplete dictionary/card fetches still retain the old good result.
            if (content and not self.store_skipped
                    and not any(e['source'] not in ('media_copy', 'dictionary_media') for e in self.errors[errors:])):
                sound = self.lexin_results.get(written, ('', ''))[1] if name == 'lexin' else ''
                media = [(p, 'audio' if p.suffix.lower() == '.mp3' else 'image') for p in capture['media']]
                media.extend((filename, 'archive', data) for filename, data in capture['archive'].items())
                try:
                    self.dictionary_cache.put(key, name, word, content, sound, capture['documents'], media)
                except (OSError, sqlite3.Error) as exc:
                    self.issue(word, 'dictionary_cache', exc)
            return content
        finally:
            self.cache_capture = previous

    def remember_page(self, name, word, documents):
        """Keep the Fastdic, Oxford or Cambridge page of the word being looked up, so its headword recording
        is found without asking the site for the same page again."""
        if name in ('oxford', 'cambridge') and isinstance(documents, list):
            if len(self.dictionary_pages) >= 40:
                self.dictionary_pages.pop(next(iter(self.dictionary_pages)))
            from app.dictionary_audio import _key
            self.dictionary_pages[(name, _key(word))] = documents
            return
        if name != 'fastdic' or not documents or not isinstance(documents[0], dict) or not documents[0].get('html'):
            return
        if len(self.fastdic_pages) >= 20:
            self.fastdic_pages.pop(next(iter(self.fastdic_pages)))
        self.fastdic_pages[word] = documents[0]['html']

    def pronunciation_buttons(self, name, word, content):
        """The Oxford, Cambridge or Fastdic card with a play button by each UK / US pronunciation (dictionary_audio),
        when audio is on. The saved result keeps the card without them."""
        audio = self.config.section('audio')
        if not audio['enabled'] or not self.config.data.get('cards', {}).get('normal', {}).get('audio', True):
            return content
        from app.dictionary_audio import add_play_buttons
        from app.dictionary_audio import _key
        documents = self.dictionary_pages.get((name, _key(word)))
        if name == 'fastdic':
            page = self.fastdic_pages.get(word)
            documents = [{'url': 'https://fastdic.com/', 'html': page}] if page else None
        return add_play_buttons(name, content, documents, self.audio_dir, self.archived,
                                fetch=lambda url: self.fetch(url).content, register=self.register_media, word=word)

    def check_budget(self):
        if getattr(self, 'skip_check', None) is not None:
            self.skip_check()  # Skip pressed in the settings GUI: leave this word at the next step.
        if self.source_deadline is not None and time.monotonic() >= self.source_deadline:
            raise TimeoutError('Source time limit exceeded; moving to the next source')

    @property
    def timeout(self):
        self.check_budget()
        if self.source_deadline is None:
            return self.request_timeout
        return min(self.request_timeout, max(.001, self.source_deadline - time.monotonic()))

    @contextmanager
    def source_budget(self):
        previous = self.source_deadline
        seconds = self.config.section('runtime').get('source_timeout_seconds', 30)
        self.source_deadline = time.monotonic() + seconds if seconds else None
        try:
            yield
            self.check_budget()
        finally:
            self.source_deadline = previous

    def pause(self, seconds):
        self.check_budget()
        if self.source_deadline is not None:
            seconds = min(seconds, max(0, self.source_deadline - time.monotonic()))
        time.sleep(seconds)
        self.check_budget()

    def issue(self, word, source, message):
        if isinstance(message, requests.HTTPError) and message.response is not None:
            status = message.response.status_code
            message = f'HTTP {status}' + (' (rate limited; try again later)' if status == 429 else ' (source unavailable)')
        self.errors.append({'word': word, 'source': source, 'message': str(message)})

    MAX_RATE_LIMIT_WAIT = 1800  # One wait is at most 30 minutes (also a site's Retry-After).

    def rate_limit_wait(self, response, attempt, url):
        """HTTP 429 (too many requests): wait runtime.rate_limit_wait_minutes, doubled each time (0.5, 1,
        2 minutes; each wait at most 30 minutes), or longer when the site's Retry-After asks for it. The wait does not use up the source's
        time budget. Skip and Stop still work during it, and so does closing a helper worker."""
        runtime = self.config.section('runtime')
        seconds = rate_limit_seconds(runtime) * 2 ** (attempt - 1)
        asked = (response.headers.get('Retry-After') or '').strip()
        if asked.isdigit():
            seconds = max(seconds, int(asked))
        seconds = min(seconds, self.MAX_RATE_LIMIT_WAIT)
        from app.console_report import line, source_label
        source = (self.cache_capture or {}).get('source')
        who = getattr(self, 'worker_label', '')  # 'worker 3 (socks5://…)' when several workers run.
        line('!', source_label(source) if source else urlparse(url).hostname or 'site',
             f'HTTP 429 (too many requests){" · " + who if who else ""} · waiting {wait_text(seconds)}, then trying again '
             f'({attempt} of {runtime.get("rate_limit_retries", 3)})')
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            if getattr(self, 'skip_check', None) is not None:
                self.skip_check()
            if getattr(self, 'stop_check', None) is not None:
                self.stop_check()
            stopping = getattr(self, 'stop_event', None)
            if stopping is not None and stopping.is_set():
                raise TimeoutError('Worker closed while waiting after HTTP 429')
            time.sleep(min(.5, left))
        if self.source_deadline is not None:
            self.source_deadline += seconds  # The wait is not the site being slow.

    def fetch(self, url, headers=None):
        runtime = self.config.section('runtime')
        retries = runtime.get('rate_limit_retries', 3) if rate_limit_seconds(runtime) > 0 else 0
        for attempt in range(1, retries + 2):
            response = self.session.get(url, timeout=self.timeout, headers=headers)
            if response.status_code != 429 or attempt > retries:
                break
            self.rate_limit_wait(response, attempt, url)
        response.raise_for_status()
        self.check_budget()
        # Oxford captures its entry itself; images archive only the chosen files,
        # never every thumbnail on a search results page.
        if (self.cache_capture is not None and self.cache_capture['source'] not in ('oxford', 'cambridge', 'images')
                and 'html' in response.headers.get('Content-Type', '')):
            soup = BeautifulSoup(response.text, 'html.parser')
            entries = soup.select('.entry, section.results__container, .container.mt-2, #id-sec-entry-group-dcom, section.synonym-antonym-panel')
            self.capture_entry(''.join(str(el) for el in entries) or response.text, response.url)
        return response

    MAX_BROWSER_RESTARTS = 5  # Per run; a browser that keeps dying is reported instead.

    def _launch_browser(self):
        # An expired source budget belongs to this source, not the browser.
        timeout = self.timeout
        try:
            from playwright.sync_api import sync_playwright, TimeoutError as LaunchTimeout
        except Exception as exc:
            self.browser_error = f'Browser unavailable; run pip install -r requirements.txt. {exc}'
            raise RuntimeError(self.browser_error) from exc
        try:
            if self.playwright is None:
                self.playwright = sync_playwright().start()
            proxy = getattr(self, 'proxy', '')  # runtime.worker_proxies, set by app.parallel.apply_proxy.
            from app.first_run import browser_options
            from app.parallel import browser_proxy
            self.browser = self.playwright.chromium.launch(
                headless=self.config.section('runtime')['headless'], timeout=timeout * 1000,
                **browser_options(self.config), **({'proxy': browser_proxy(proxy)} if proxy else {}))
        except LaunchTimeout as exc:
            # A slow cold start must not disable every later browser source.
            raise TimeoutError(f'Browser launch timed out: {exc}') from exc
        except ValueError as exc:  # browser_proxy: this proxy cannot be used with the browser.
            self.browser_error = str(exc)
            raise RuntimeError(self.browser_error) from exc
        except Exception as exc:
            self.browser_error = ('Browser unavailable; press Download on the Setup page, or run python main.py --setup '
                                  f'(python -m playwright install chromium), or set runtime.browser. {exc}')
            raise RuntimeError(self.browser_error) from exc

    def _browser_alive(self):
        try:
            return self.browser.is_connected()
        except Exception:
            return False

    @staticmethod
    def _browser_closed_error(exc):
        text = str(exc)
        return any(part in text for part in ('has been closed', 'Target closed', 'Connection closed',
                                             'Browser closed', 'browser has disconnected',
                                             'Event loop is closed', 'Playwright already stopped'))

    def _restart_browser(self):
        """The browser (or Playwright's driver) went away, e.g. after sleep or a crash: start fresh."""
        self.browser_restarts = getattr(self, 'browser_restarts', 0) + 1
        for close in (lambda: self.browser.close(), lambda: self.playwright.stop()):
            try:
                close()
            except Exception:
                pass
        self.browser, self.playwright = None, None
        if self.browser_restarts > self.MAX_BROWSER_RESTARTS:
            self.browser_error = 'The browser keeps closing unexpectedly; browser sources are skipped for this run'
            raise RuntimeError(self.browser_error)
        print('  WARN  browser: closed unexpectedly; restarting it', flush=True)

    @contextmanager
    def page(self):
        if self.browser_error:
            raise RuntimeError(self.browser_error)
        if self.browser is not None and not self._browser_alive():
            self._restart_browser()
        if self.browser is None:
            self._launch_browser()
        try:
            page = self.browser.new_page()
        except Exception as exc:
            if not self._browser_closed_error(exc):
                raise
            self._restart_browser()  # Closed between the check and the new page: one fresh attempt.
            self._launch_browser()
            page = self.browser.new_page()
        try:
            page.set_default_timeout(self.timeout * 1000)
            yield page
        finally:
            try:
                page.close()
            except Exception as exc:
                if not self._browser_closed_error(exc):
                    raise

    def browse(self, url, selector):
        with self.page() as page:
            page.goto(url, wait_until='domcontentloaded', timeout=self.timeout * 1000)
            page.locator(selector).first.wait_for(timeout=self.timeout * 1000)
            soup = BeautifulSoup(page.content(), 'html.parser')
            self.capture_entry(''.join(str(el) for el in soup.select(selector)), page.url)
            return soup

    def audio_language(self, provider):
        if provider in ('lexin', 'lexin_table'):
            variant = self.config.section('sources').get('lexin', {}).get(
                'variant', 'nynorsk' if self.language == 'nn' else 'bokmal')
            return 'nn' if variant == 'nynorsk' or (variant == 'both' and self.language == 'nn') else 'no'
        return 'no' if self.language == 'nb' or (provider == 'google_tts' and self.language == 'nn') else self.language

    def save_audio(self, word, provider, data):
        if len(data) < 128 or not (data.startswith(b'ID3') or (data[0] == 255 and data[1] & 224 == 224)):
            raise ValueError('Response is not a valid MP3')
        language = self.audio_language(provider)
        path = self.audio_dir / audio_filename(word, provider, language)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.audio_downloads += 1
        return self.register_audio(path)

    def register_audio(self, path):
        self.register_media(path)
        return f'[sound:{path.name}]'

    def register_media(self, path):
        path = Path(path).resolve()
        if not path.is_file() and path.parent == self.audio_dir.resolve():
            self.restore_audio(path)  # The audio folder was emptied or not copied along: take it from the database.
        self.media.add(path)
        if self.cache_capture is not None:
            self.cache_capture['media'].add(path)
        self.keep_sound(path)
        media = self.config.data.get('media', {})
        destination = (media.get('anki_directory', self.config.section('audio').get('copy_to', ''))
                       if self.copy_to_anki and media.get('copy', True) else '')
        if destination:
            try:
                target = self.config.resolve(destination) / path.name
                if target.resolve() != path.resolve():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, target)
            except OSError as exc:
                self.issue(path.name, 'media_copy', exc)
        return path

    def cached_audio(self, word, provider):
        language = self.audio_language(provider)
        path = self.audio_dir / audio_filename(word, provider, language)
        if self.config.section('audio')['cache'] and self.restore_audio(path):
            data = path.read_bytes()
            if len(data) > 128 and (data.startswith(b'ID3') or (data[0] == 255 and data[1] & 224 == 224)):
                return self.register_audio(path)
        return ''

    def table_audio_fallback(self, form, language):
        from app.exercises import exercise_audio
        return exercise_audio(form, language, self)

    def cached_table_audio_fallback(self, form, language):
        from app.exercises import cached_exercise_audio
        return cached_exercise_audio(form, language, self)

    def lexin(self, word, number, audio=False):
        """Lexin result for the text as written. "å", "en/ei/et" and a final "!" or "." are removed before
        the lookup and never filter meanings, so "å lese" shares the cached result of "lese"."""
        from app.lexin_scraper import merge_form_notes, split_lookup
        lookup, marker = split_lookup(word, self.language)
        a_infinitive = marker == 'verb' and len(lookup) > 2 and lookup.endswith('a')
        content = self.cache_result(
            'lexin', lookup,
            lambda: self._lexin_with_index(lookup, number, audio, a_infinitive, word),
            audio, key_extra='a_infinitive' if a_infinitive else None, alias=word)
        if content and not a_infinitive:
            content = self._lexin_other_bases(lookup, word, content)
        variant = self.config.section('sources').get('lexin', {}).get('variant')
        if variant == 'both':  # Bokmål then nynorsk: each part keeps its own notes.
            return content
        return merge_form_notes(content)  # One "var → være" line per base word, saved results too.

    def _lexin_other_bases(self, word, written, content):
        """The word's own entries plus saved words it is also an inflected form of: "var" is an adjective
        and the past tense of "være". Entries already shown (same visible text) are not repeated.
        Added when the result is shown, so saved results are unchanged and follow the index."""
        settings = self.config.section('sources').get('lexin', {})
        variant = settings.get('variant', 'nynorsk' if self.language == 'nn' else 'bokmal')
        if (self.dictionary_cache is None or not settings.get('also_forms', True) or variant == 'both'
                or not lexin_form_entries(self.config)):
            return content
        try:
            entries = self.dictionary_cache.form_entries(word, lexin_store_variant(variant, lexin_translation(self.config)),
                                                         other_bases=True)
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.issue(written, 'dictionary_cache', exc)
            return content
        from app.dictionary_cache import visible_text
        from app.lexin_scraper import clean_entry, form_note
        shown = visible_text(content)
        extra = []
        for entry in entries:
            html = clean_entry(entry['html'])
            text = visible_text(html)
            if text in shown:
                continue
            shown += ' ' + text
            self._restore_entry_audio(entry)
            extra.append(form_note(word, entry['headword']) + html)
        if not extra:
            return content
        content += ''.join(extra)
        sound = self.lexin_results.get(written, ('', ''))[1]
        self.lexin_results[written] = (content, sound)
        self.last_other_bases = True
        return content

    def saved_forms(self, name, word, fallback=None):
        """word answered from saved results whose pages list it as a form (Fastdic: ran -> run), '' when
        none does. fallback: the error that kept the dictionary from answering; the answer is then used for
        this run only and not saved, so the next run with internet asks the dictionary again."""
        if self.dictionary_cache is None or self.config.data.get('dictionary_cache', {}).get('refresh', False):
            return ''
        from app.dictionary_cache import cache_key
        from app.lexin_scraper import form_note, normalize_headword
        import json
        settings = json.loads(cache_key(name, word, self.config))[3]
        try:
            rows = [row for row in self.dictionary_cache.form_results(name, word)
                    if json.loads(row['key'])[3] == settings][:3]
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.issue(word, 'dictionary_cache', exc)
            return ''
        if not rows:
            return ''
        content = ''.join(('' if normalize_headword(row['headword']) == normalize_headword(word)
                           else form_note(word, row['headword'])) + row['content'] for row in rows)
        if fallback is not None:
            self.store_skipped = True
            self.offline_reason = f'{type(fallback).__name__}: {fallback}'[:200]
        elif self.cache_capture is not None:
            self.cache_capture['documents'].append({'offline_forms': True, 'results': [row['key'] for row in rows]})
        self.last_offline = True
        return content

    BASE_CARD_SOURCES = ('fastdic', 'oxford')

    def base_cards(self, name, word, content):
        """A word with its own page that is also a form of another word (absorbed: an adjective, and the past
        of absorb): the saved cards of those words, after its own, as "absorbed → absorb". Only for single
        words, from saved results (no lookup); '' when there are none."""
        if (name not in self.BASE_CARD_SOURCES or not content or 'lexin-form-note' in content
                or self.dictionary_cache is None or not re.fullmatch(r"[A-Za-z]+(?:'[A-Za-z]+)?", word)):
            return ''
        from app.dictionary_cache import cache_key
        from app.lexin_scraper import form_note
        try:
            settings = json.loads(cache_key(name, word, self.config))[3]
            rows = [row for row in self.dictionary_cache.form_results(name, word)
                    if json.loads(row['key'])[3] == settings and row['headword'].strip().lower() != word.lower()
                    and re.fullmatch(r"[A-Za-z]+", row['headword'].strip())][:2]
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.issue(word, 'dictionary_cache', exc)
            return ''
        return ''.join(form_note(word, row['headword']) + row['content'] for row in rows)

    def _restore_entry_audio(self, entry):
        for filename, kind, data in entry['media']:  # Table pronunciations the entry plays.
            if kind != 'audio' or Path(filename).name != filename:
                continue
            path = self.audio_dir / filename
            if not path.is_file():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            self.register_audio(path)

    def _lexin_with_index(self, word, number, audio, a_infinitive, written):
        """Form index first when offline_forms is on; otherwise Lexin, and the index only when Lexin
        answered and has no match for an inflected form the saved entries know (grip -> gripe)."""
        if not a_infinitive:
            content = self._lexin_offline(word, written)
            if content:
                return content
        content = self._lexin(word, number, audio, a_infinitive, written)
        if not content and self.definitely_absent and not a_infinitive:  # Never after an error or timeout.
            fallback = self._lexin_offline(word, written, lexin_missed=True)
            if fallback:
                self.definitely_absent = False
                return fallback
        return content

    def _lexin_offline(self, word, written, lexin_missed=False):
        """An inflected form answered from stored entries (gikk -> the saved entries of gå), without
        opening Lexin. '' when the form index cannot answer; the word is then looked up as usual.
        lexin_missed: Lexin was asked and found nothing, so offline_forms does not apply."""
        settings = self.config.section('sources').get('lexin', {})
        variant = settings.get('variant', 'nynorsk' if self.language == 'nn' else 'bokmal')
        if (self.dictionary_cache is None or not (lexin_missed or settings.get('offline_forms', True)) or variant == 'both'
                or not lexin_form_entries(self.config)
                or self.config.data.get('dictionary_cache', {}).get('refresh', False)):
            return ''
        try:
            entries = self.dictionary_cache.form_entries(word, lexin_store_variant(variant, lexin_translation(self.config)))
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.issue(written, 'dictionary_cache', exc)
            return ''
        if not entries:
            return ''
        from app.lexin_scraper import clean_entry, form_note
        for entry in entries:
            self._restore_entry_audio(entry)
        content = ''.join(form_note(word, entry['headword']) + clean_entry(entry['html']) for entry in entries)
        self.lexin_results[written] = (content, '')
        self.lexin_audio_attempted.add(written)
        if self.cache_capture is not None:
            self.cache_capture['documents'].append({'offline_forms': True, 'lexin_missed': lexin_missed,
                                                    'entries': [e['id'] for e in entries]})
        self.last_lexin_missed = lexin_missed
        self.last_offline = True
        return content

    def _lexin(self, word, number, audio=False, a_infinitive=False, written=None):
        written = written or word
        if audio:
            self.lexin_audio_attempted.add(written)
        cached = self.cached_audio(word, 'lexin') if audio else ''
        content, sound, definite = self._lexin_scrape(word, number, audio, cached, written)
        if a_infinitive:
            # "å kjøpa": an a-infinitive. Lexin's bokmål lists the verb as "kjøpe" (while "kjøpa" is also a
            # noun form), so the e-infinitive is added after whatever "kjøpa" itself found.
            e_form = word[:-1] + 'e'
            verb, _, verb_absent = self._lexin_scrape(e_form, number, False, cached, written)
            if verb:
                from app.lexin_scraper import form_note
                content += form_note(word, e_form) + verb
            definite = definite and verb_absent
        if sound:
            sound = self.register_audio(self.audio_dir / sound[7:-1])
        self.lexin_results[written] = (content, cached or sound)
        if not content and definite:
            self.definitely_absent = True  # Every selected Lexin variant answered "not there".
            self.absent_details = {'form_entries': lexin_form_entries(self.config)}
        return content

    def _lexin_scrape(self, word, number, audio, cached, written):
        """One Lexin search per selected variant; returns (content, sound tag, every variant said "not there")."""
        variant = self.config.section('sources').get('lexin', {}).get(
            'variant', 'nynorsk' if self.language == 'nn' else 'bokmal')
        variants = ('bokmal', 'nynorsk') if variant == 'both' else (variant,)
        primary = variant if variant != 'both' else ('nynorsk' if self.language == 'nn' else 'bokmal')
        contents, sound, absent = [], '', []
        for selected in variants:
            with self.page() as page:
                content, selected_sound = scrape_and_process_lexin(
                    word, number, page, download_audio=audio and selected == primary and not bool(cached),
                    audio_directory=self.audio_dir, copy_to='', timeout_seconds=self.timeout,
                    verbose=False, on_error=lambda source, error: self.issue(written, source, error),
                    remaining_timeout=lambda: self.timeout, variant=selected,
                    table_audio=(self.config.section('audio')['enabled'] and
                                 self.config.data.get('cards', {}).get('normal', {}).get('audio', True) and
                                 self.config.section('sources').get('lexin', {}).get('table_audio', False)),
                    on_table_media=self.register_audio,
                    audio_cache=self.config.section('audio')['cache'],
                    table_fallback=self.table_audio_fallback,
                    table_cached_fallback=self.cached_table_audio_fallback,
                    on_entry=lambda markup: self.capture_entry(markup, page.url),
                    max_entries=self.config.section('sources').get('lexin', {}).get('entries', 2),
                    form_entries=lexin_form_entries(self.config),
                    also_forms=self.config.section('sources').get('lexin', {}).get('also_forms', True),
                    translation=lexin_translation(self.config),
                    fetch_audio=not getattr(self, 'lexin_text_only', False),
                    on_not_found=lambda selected=selected: absent.append(selected))
            contents.append(content)
            sound = selected_sound or sound
        content = ''.join(contents)
        return content, sound, not content and len(absent) == len(variants)

    def close(self):
        try:
            if self.browser:
                try:
                    self.browser.close()
                except Exception as exc:
                    if not self._browser_closed_error(exc):  # Already gone: nothing to close.
                        raise
        finally:
            try:
                if self.playwright:
                    try:
                        self.playwright.stop()
                    except Exception as exc:
                        if not self._browser_closed_error(exc):
                            raise
            finally:
                self.session.close()


def lexin_translation(config):
    """Lexin's translation language for the Lexin field: english (default), persian or ukrainian."""
    return config.section('sources').get('lexin', {}).get('translation', 'english')


def lexin_store_variant(variant, translation='english'):
    """The variant name saved entries of this Lexin dictionary carry: bokmal, nynorsk, or for other
    translation languages bokmal-persian, nynorsk-ukrainian, ... so the languages never mix."""
    return variant if translation == 'english' else f'{variant}-{translation}'


def lexin_form_entries(config):
    """How many Lexin results are checked for an inflected form when no headword matches (0 = off)."""
    return config.section('sources').get('lexin', {}).get('form_entries', 3)


def oxford_absence_current(documents):
    """A saved "not in Oxford" still holds if it was decided with today's headword matching (blackberrytm,
    bird-s-nest-soup and a-cappella were missed before)."""
    from app.oxford_scraper import MATCH_RULES
    marker = next((d for d in documents if isinstance(d, dict) and d.get('not_found')), None)
    return bool(marker) and marker.get('match_rules') == MATCH_RULES


def lexin_absence_current(documents, config):
    """A saved Lexin "not found" still holds if it was decided with today's form_entries setting."""
    marker = next((d for d in documents if isinstance(d, dict) and d.get('not_found')), None)
    return bool(marker) and marker.get('form_entries') == lexin_form_entries(config)


def hyphen_variants(word):
    """"address-bar" -> ["address bar", "addressbar"]: the spellings tried when a dictionary does not have a
    word written with a hyphen. [] for a word without one."""
    text = str(word)
    if '-' not in text.strip('-'):
        return []
    spaced, joined = ' '.join(text.replace('-', ' ').split()), text.replace('-', '')
    return [v for v in dict.fromkeys((spaced, joined)) if v.strip() and v != text]


NO_SPELLING_RETRY = ('images', 'google_translate')  # Never "not found": nothing to try again.


def cambridge_page(url, selector, ctx):
    """Cambridge's page of a word, downloaded like Oxford's (several times faster than the browser); the
    browser only when the download is refused or the page is not the usual one. None: not in Cambridge."""
    def in_browser(reason):
        try:
            return ctx.browse(url, selector)
        except Exception as exc:
            if 'wait_for' not in str(exc):
                raise
            raise ValueError(f'Cambridge: {reason}; the browser showed no meaning either '
                             f'(waited {ctx.timeout:g} s): {url}') from exc

    try:
        response = ctx.fetch(url)
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status == 429:
            raise  # Already waited for; the browser would be refused too.
        return in_browser(f'download refused (HTTP {status})')
    except (requests.ConnectionError, requests.Timeout) as exc:
        return in_browser(f'download failed ({type(exc).__name__})')
    soup = BeautifulSoup(response.text, 'html.parser')
    entries = soup.select(selector)
    if entries:
        ctx.capture_entry(''.join(str(el) for el in entries), response.url)
        return soup
    if response.history and urlparse(response.url).path.rstrip('/') == '/dictionary/english':
        return None  # An unknown word is sent to the dictionary's start page.
    collocation = soup.select_one('.superentry')
    if collocation is not None and collocation.select_one('.c_hh'):  # abrasion-resistance: two words used together.
        phrase = re.sub(r'\s+collocation\s*\|.*$', '', soup.title.get_text(' ', strip=True) if soup.title else '')
        if phrase:  # Kept with the page: Cambridge may explain only one of the words (abscisic acid).
            title = soup.new_tag('div', attrs={'class': 'cam-colloc-title'})
            title.string = phrase
            collocation.insert(0, title)
        ctx.capture_entry(str(collocation), response.url)
        return soup
    examples = soup.select_one('.cpexamps')
    if examples is not None and examples.select_one('.dexamp'):  # abaxial: "isn't in the Cambridge Dictionary yet".
        ctx.capture_entry(str(examples), response.url)
        return soup
    if soup.title and re.search(r'Error\s*-\s*\d{3}', soup.title.get_text()):
        return soup  # Refused below as an error page.
    title = soup.title.get_text(' ', strip=True)[:80] if soup.title else 'no title'
    if soup.select_one('link[rel="canonical"][href*="dictionary.cambridge.org"]'):
        # Cambridge's own page, only laid out unlike any known one: the browser would show the same.
        raise ValueError(f'Cambridge: the page has a layout the program does not know ("{title}"): {url}')
    return in_browser(f'the page has a layout the program does not know ("{title}")')


def dictionary_content(name, word, number, ctx):
    """The dictionary's card for word ('' when it has none), as shown and put on Anki cards."""
    from app.form_notes import describe_forms
    return describe_forms(_shown_content(name, word, number, ctx))


def _shown_content(name, word, number, ctx):
    if name == 'lexin':
        content = _dictionary_content(name, word, number, ctx)
        for variant in hyphen_variants(word) if not content else ():
            content = _dictionary_content(name, variant, number, ctx)  # e-post: also "e post", "epost".
            if content:
                break
        return content
    from app.lexin_scraper import split_lookup
    word = split_lookup(word, getattr(ctx, 'language', None))[0]  # "en skål!" -> "skål" for every dictionary.
    if isinstance(ctx, SourceContext):
        content = ctx.cache_result(name, word, lambda: _dictionary_content(name, word, number, ctx))
        for variant in hyphen_variants(word) if not content and name not in NO_SPELLING_RETRY else ():
            # Not found as written: address-bar is "address bar" in Oxford, e-mail may be "email".
            content = ctx.cache_result(name, variant, lambda v=variant: _dictionary_content(name, v, number, ctx))
            if content:
                word = variant
                break
        content += ctx.base_cards(name, word, content)
        if name in ('oxford', 'cambridge', 'fastdic') and content:
            content = ctx.pronunciation_buttons(name, word, content)
        if name == 'fastdic':  # Parts turned off are left out of the card; the saved result keeps them.
            from app.card_parts import without_parts
            content = without_parts(content, hidden_fastdic_parts(ctx.config))
            if ctx.config.data.get('sources', {}).get('fastdic', {}).get('english_only', False) is True:
                from app.card_parts import english_only
                content = english_only(content)
    else:
        content = _dictionary_content(name, word, number, ctx)
    return restore_separators(name, content)


# The dictionary sites draw these separators with their own CSS, which cards do not include.
COMMA_SOURCES = ('bokmalsordboka', 'nynorskordboka')
SPACED_CLASSES = ('lex_ful_entr', 'lex_ful_morf')


def restore_separators(name, content):
    """Write the separators the sites only show through CSS: Ordbøkene's alternative forms
    (husa, husene) and the space between Dict.com's headword and word class (hus n).
    Idempotent, so fresh and cached results give the same text."""
    if not content or (name not in COMMA_SOURCES and name != 'dict_com'):
        return content
    from bs4 import NavigableString
    soup = BeautifulSoup(content, 'html.parser')
    changed = False

    def next_tag(element):
        sibling = element.next_sibling
        while isinstance(sibling, NavigableString) and not sibling.strip():  # Blank text and <!-- --> markers.
            sibling = sibling.next_sibling
        return sibling

    if name in COMMA_SOURCES:
        for span in soup.select('span.comma'):
            following = next_tag(span)
            if getattr(following, 'name', None) == 'span' and 'comma' in following.get('class', []):
                span.insert_after(NavigableString(', '))
                changed = True
    else:
        for span in soup.select(', '.join('.' + name for name in SPACED_CLASSES)):
            following = span.next_sibling
            if following is not None and not isinstance(following, NavigableString):
                span.insert_after(NavigableString(' '))
                changed = True
    return str(soup) if changed else content


def _dictionary_content(name, word, number, ctx):
    encoded = quote(word, safe='')
    if name in ('bokmalsordboka', 'nynorskordboka'):
        from app.ordbokene_scraper import ordbokene_content
        return block(name, ordbokene_content(word, 'bm' if name == 'bokmalsordboka' else 'nn', ctx))
    if name == 'oxford':
        from app.oxford_scraper import NotInOxford, oxford_content
        if ctx.config.section('sources')[name].get('offline_forms', False):
            offline = ctx.saved_forms(name, word)  # went: from the saved result of go, without Oxford.
            if offline:
                return offline
        try:
            return block(name, oxford_content(word, ctx))
        except NotInOxford:
            ctx.definitely_absent = True  # Oxford answered: not in it (left out, saved as not found).
            return ''
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError, TimeoutError) as exc:
            # No internet or Oxford unreachable: a form of a saved word (went -> go) is still answered.
            # Not for "not found" (HTTP 404): Oxford did answer then.
            status = exc.response.status_code if isinstance(exc, requests.HTTPError) and exc.response is not None else None
            offline = ctx.saved_forms(name, word, fallback=exc) if status is None or status == 429 or status >= 500 else ''
            if offline:
                return offline
            raise
    if name == 'lexin':
        priority = word_audio_priority(ctx.config)
        audio = (ctx.config.section('audio')['enabled'] and priority and priority[0] == 'lexin'
                 and ctx.config.data.get('cards', {}).get('normal', {}).get('audio', True))
        return ctx.lexin(word, number, audio=audio)
    if name == 'google_translate':
        runtime = ctx.config.section('runtime')
        target = ctx.config.section('language')['translation_target']
        for attempt in range(runtime['translation_attempts']):
            try:
                if target == ctx.language:
                    translated = word
                else:
                    response = ctx.session.get('https://translate.google.com/m',
                                               params={'sl': ctx.language, 'tl': target, 'q': word}, timeout=ctx.timeout)
                    response.raise_for_status()
                    soup = BeautifulSoup(response.text, 'html.parser')
                    element = soup.select_one('.result-container, .t0')
                    if element:
                        ctx.capture_entry(str(element), response.url)
                    translated = element.get_text(strip=True) if element else ''
                if not translated:
                    raise ValueError('Empty translation')
                return block(name, html.escape(translated), rtl=target in ['fa', 'ar', 'he', 'ur'])
            except Exception:
                if attempt + 1 == runtime['translation_attempts']:
                    raise
                ctx.pause(runtime['retry_delay_seconds'] * (attempt + 1))
    if name == 'dict_com':
        # This is the same bidirectional pair for both input languages. An unknown
        # English route can silently fall back to the site's German dictionary.
        soup = ctx.browse(f'https://dict.com/engelsk-norsk/{encoded}', '#entry-body .main-body sense')
        headword = soup.select_one('#entry-header .lex_ful_entr')
        # Dict.com marks irregular English verbs with a trailing asterisk (eat*).
        if not headword or normalize_headword(headword.get_text().rstrip('*')) != normalize_headword(word):
            raise ValueError('No exact dictionary entry')
        content = ''.join(str(el) for el in soup.select('#entry-header .lex_ful_entr, #entry-rest .lex_ful_morf, #entry-body > .main-body'))
        return '<div class="dc-container"><div class="gt-title">Dict.com</div><hr class="gt-separator"><div class="dc-content">' + clean_html(content) + '</div></div>'
    if name in ['fastdic', 'b_amooz', 'thesaurus', 'dictionary_com']:
        routes = {
            'fastdic': (f'https://fastdic.com/word/{encoded}', 'section.results__container'),
            'b_amooz': (f'https://dic.b-amooz.com/en/dictionary/w?word={encoded}', '.container.mt-2'),
            'thesaurus': (f'https://www.thesaurus.com/browse/{encoded}', 'section.synonym-antonym-panel'),
            'dictionary_com': (f'https://www.dictionary.com/browse/{encoded}', '#id-sec-entry-group-dcom'),
        }
        url, selector = routes[name]
        if name == 'fastdic' and ctx.config.section('sources')[name].get('offline_forms', False):
            offline = ctx.saved_forms(name, word)  # ran: from the saved result of run, without Fastdic.
            if offline:
                return offline
        try:
            response = ctx.fetch(url)
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError, TimeoutError) as exc:
            # No internet or Fastdic unreachable: a form of a saved word (ran -> run) is still answered.
            # Not for "not found" (HTTP 404/410): Fastdic did answer then.
            status = exc.response.status_code if isinstance(exc, requests.HTTPError) and exc.response is not None else None
            unreachable = status is None or status == 429 or status >= 500
            offline = ctx.saved_forms(name, word, fallback=exc) if name == 'fastdic' and unreachable else ''
            if offline:
                return offline
            if name == 'fastdic' and status in (404, 410):
                ctx.definitely_absent = True  # Fastdic answered: not in it (410 and its spelling page).
                return ''
            raise
        soup = BeautifulSoup(response.text, 'html.parser')
        elements = soup.select(selector)
        if not elements:
            raise ValueError('Dictionary definition not found (site may have changed)')
        for el in soup.select('#faqs, #cite, .fd-sidebar, .relevant, .suggestion-form-btn, .tab-wrapper.tab-big'):
            el.decompose()
        if name == 'fastdic':
            return block(name, render_fastdic(soup, ctx.config.section('sources')[name].get('examples_per_definition', 3)))
        return block(name, ''.join(str(el) for el in elements))
    if name in ['faraazin', 'cambridge', 'google_dictionary']:
        routes = {
            'faraazin': (f'https://www.faraazin.ir/?q={encoded}', '.translate-details'),
            'cambridge': (f'https://dictionary.cambridge.org/dictionary/english/{encoded}', '.entry-body, .pr.idiom-block'),
            'google_dictionary': (f'https://www.google.com/search?hl=en&q=define+{encoded}', '.lr_container'),
        }
        url, selector = routes[name]
        soup = cambridge_page(url, selector, ctx) if name == 'cambridge' else ctx.browse(url, selector)
        if soup is None:
            ctx.definitely_absent = True  # Cambridge answered: not in it (its search page instead of an entry).
            return ''
        if name == 'cambridge':
            if soup.title and re.search(r'Error\s*-\s*\d{3}', soup.title.get_text()):
                raise RuntimeError('Cambridge answered with an error page; try again later')  # Not saved.
            from app.cambridge_card import render_cambridge
            limit = ctx.config.section('sources')[name].get('examples_per_definition', 3)
            try:
                return block(name, render_cambridge(BeautifulSoup(str(soup), 'html.parser'), limit))
            except ValueError:
                pass  # Not the usual page: the plain list of meanings below.
            pieces, seen = [], set()
            for definition in soup.select('.entry-body .def-block'):
                text_node = definition.select_one('.def')
                if not text_node:
                    continue
                text = text_node.get_text(' ', strip=True)
                if text in seen:
                    continue
                seen.add(text)
                pieces.append('<div class="definition-group"><p><strong>' + html.escape(text) + '</strong></p>')
                for example in definition.select('.examp')[:limit]:
                    pieces.append('<div class="example">' + html.escape(example.get_text(' ', strip=True)) + '</div>')
                pieces.append('</div>')
            if not pieces:
                raise ValueError('Cambridge definitions not found')
            return block(name, ''.join(pieces))
        return block(name, ''.join(str(el) for el in soup.select(selector)))
    if name == 'images':
        from app.image_sources import download_images
        return block(name, download_images(word, ctx))
    raise ValueError(f'No adapter for {name}')


def render_fastdic(soup, limit):
    """A Fastdic page as a card: headword, US/UK pronunciation and the word's other forms (ran, runs,
    plural, comparative ...), then the meanings grouped by part of speech, each group in its colour,
    with grammar, CEFR and subject tags and up to limit examples (English, then Persian)."""
    from collections import OrderedDict
    from app import card_parts as cp
    root = soup.select_one('section.results__container') or soup
    pieces = []
    header = root.select_one('header.results__header')
    if header:
        title = header.select_one('h1')
        accents = {'us': 'US', 'uk': 'UK'}
        sounds = []
        for span in header.select('.results__header--audios span.audio'):
            ipa = ' '.join(str(t) for t in span.find_all(string=True, recursive=False)).strip()
            sounds.append((accents.get(span.get('data-type'), span.get('data-type', '')), f'/{ipa}/' if ipa else ''))
        extra = [(item.select_one('p').get_text(' ', strip=True).rstrip(':') if item.select_one('p') else '',
                  item.select_one('strong').get_text(' ', strip=True) if item.select_one('strong') else '')
                 for item in header.select('.results__extra-item')]
        pieces.append('<div class="dict-head">'
                      + (f'<div class="dict-hw" dir="ltr">{cp.esc(title.get_text(" ", strip=True).lower())}</div>' if title else '')
                      + cp.phonetics(sounds) + cp.forms(extra) + '</div>')
    groups = OrderedDict()
    for meaning in root.select('.meaning'):
        definition = meaning.find('p', recursive=False)
        if not definition:
            continue
        labels = [span.get_text(' ', strip=True) for span in definition.find_all('span')]
        for span in definition.find_all('span'):
            span.extract()
        text = definition.get_text(' ', strip=True)
        if not text:
            continue
        parts = meaning.select('.pos .p')
        main = next((p for p in parts if cp.pos_class(p.get_text()) != 'pos-other'), parts[0] if parts else None)
        english = main.get_text(' ', strip=True).split(' - ')[0].strip() if main else ''
        persian = cp.POS_FA.get(english.lower()) or (main.get('data-tooltip', '').strip() if main else '') or 'دیگر'
        items = []
        for part in parts:
            words = part.get_text(' ', strip=True)
            if ' - ' in words:
                items.append((words.split(' - ', 1)[1], 'sub'))
            elif part is not main:
                items.append((words, 'sub'))
        countable = meaning.select_one('.pos .countable-uncountable')
        items += [(countable.get_text(' ', strip=True) if countable else '', 'sub')]
        register = meaning.select_one('.pos .formal-informal')  # formal, informal
        items += [(register.get_text(' ', strip=True) if register else '', 'label')]
        items += [(label, 'label ' + cp.PERSIAN) for label in labels]  # Subject labels are Persian (شیمی).
        cefr = meaning.select_one('.pos .cefr')
        items.append((cefr.get_text(' ', strip=True) if cefr else '', 'cefr'))
        examples = []
        for sentence in meaning.select('.result__sentences')[:limit]:
            lines = sentence.select('.sentence p')
            if lines:
                examples.append(cp.example(lines[0].get_text(' ', strip=True),
                                           lines[1].get_text(' ', strip=True) if len(lines) > 1 else ''))
        group = groups.setdefault(english.lower(), {'english': english, 'persian': persian, 'senses': []})
        note = meaning.select_one('.meaning-description')  # "British spelling: annexe"
        note = (f'<div class="dict-note {cp.PERSIAN}" dir="rtl">{cp.esc(note.get_text(" ", strip=True))}</div>'
                if note and note.get_text(strip=True) else '')
        group['senses'].append('<div class="dict-sense">' + cp.tags(items)
                               + f'<div class="dict-def {cp.PERSIAN}">{cp.esc(text)}</div>' + note + ''.join(examples) + '</div>')
    if not groups:
        raise ValueError('Fastdic definitions not found')
    extras = fastdic_extras(root)
    for group in groups.values():
        pieces.append(f'<div class="dict-group {cp.pos_class(group["english"])}">'
                      + f'<div class="dict-pos">{cp.pos_pill(group["english"], group["persian"])}</div>'
                      + ''.join(group['senses']) + '</div>')
    pieces.extend(cp.extra(part, extras[part]) for part, _ in cp.FASTDIC_PARTS if part in extras)
    return f'<div class="{cp.CARD_MARK} {cp.FASTDIC_MARK} dict-fastdic">' + ''.join(pieces) + '</div>'


def fastdic_extras(root):
    """Fastdic's other parts, {part: html} (card_parts.FASTDIC_PARTS): word family, English meanings (each
    meaning in English with its synonyms and antonyms), collocations, phrasal verbs and idioms."""
    from app import card_parts as cp
    rows = []
    for item in root.select('#synonyms-antonyms .result__synonyms_antonyms'):
        definition = item.select_one('.definition')
        pos = definition.select_one('.pos') if definition else None
        english = pos.get_text(' ', strip=True) if pos else ''
        if pos:
            pos.extract()
        meaning = definition.get_text(' ', strip=True) if definition else ''
        lists = []
        for block in item.select('.synonyms_antonyms'):
            kind = 'ant' if 'synonyms_antonyms--antonyms' in (block.get('class') or []) else 'syn'
            label = block.select_one('.synonyms_antonyms--title')
            words = [w.get_text(' ', strip=True) for w in block.select('.synonyms_antonyms--content > span')]
            lists.append(cp.chips(label.get_text(' ', strip=True).rstrip(':') if label else
                                  ('Antonyms' if kind == 'ant' else 'Synonyms'), words[:cp.SYNONYMS_SHOWN], kind))
        if meaning or any(lists):
            rows.append(f'<div class="dict-syn-row {cp.pos_class(english)}" dir="ltr">'
                        + (f'<div class="dict-syn-head"><span class="dict-num">{len(rows) + 1}</span>'
                           + (f'<span class="dict-tag dict-sub">{cp.esc(english)}</span> ' if english else '')
                           + f'<span class="dict-syn-def">{cp.esc(meaning)}</span></div>' if meaning or english else '')
                        + ''.join(lists) + '</div>')
    title = root.select_one('header.results__header h1')
    current = title.get_text(' ', strip=True) if title else ''
    families = []
    for item in root.select('#word-family .result__word-family'):
        pos = item.select_one('.pos')
        families.append(cp.family(pos.get_text(' ', strip=True).split(' - ')[0] if pos else '',
                                  [w.get_text(' ', strip=True) for w in item.select('a, strong')], current))
    parts = {'word_family': ''.join(families), 'english': ''.join(rows)}
    for part, section in (('collocations', 'collocations'), ('phrasal_verbs', 'phrasal-verbs'), ('idioms', 'idioms')):
        parts[part] = ''.join(cp.phrase(p.select_one('.english').get_text(' ', strip=True),
                                        [m.get_text(' ', strip=True) for m in p.select('.persian')])
                              for p in root.select(f'#{section} .results__english-idioms') if p.select_one('.english'))
    return parts


def hidden_fastdic_parts(config):
    """The Fastdic parts turned off in [sources.fastdic] (word_family = false, ...)."""
    from app.card_parts import FASTDIC_PARTS
    settings = config.data.get('sources', {}).get('fastdic', {})
    return {part for part, _ in FASTDIC_PARTS if settings.get(part, True) is False}


RESTYLED_SOURCES = ('fastdic', 'oxford', 'cambridge')
LEADING_NOTES = re.compile(r'<div class="lexin-form-note">.*?</div>', re.S)


def restyle_card(source, key, content, documents):
    """A saved Fastdic, Oxford or Cambridge result in today's card design, rebuilt from the pages saved with it
    (no lookup; a Cambridge card saved without its page is restyled from its own meanings). content unchanged when it already has the design or is not found; None when it cannot
    be rebuilt from its pages (the old card is then kept, or a lookup made for an offline answer)."""
    from app.card_parts import CARD_MARK, FASTDIC_MARK
    if source == 'cambridge':
        from app.cambridge_card import MARK, render_cambridge, render_saved
        if not content or MARK in content:
            return content
        try:
            limit = json.loads(key)[3].get('examples_per_definition', 3)
        except (ValueError, IndexError, TypeError, AttributeError):
            limit = 3
        page = next((d['html'] for d in documents or [] if isinstance(d, dict) and 'entry-body' in d.get('html', '')), None)
        try:
            card = render_cambridge(BeautifulSoup(page, 'html.parser'), limit) if page else render_saved(content)
        except Exception:
            card = None
        return block(source, card) if card else content
    if (source not in RESTYLED_SOURCES or not content
            or CARD_MARK in content and not (source == 'oxford' and ('dict-pos-fa' in content or 'dict-ox2' not in content))
            and not (source == 'fastdic' and FASTDIC_MARK not in content)):
        return content  # Rebuilt: an Oxford card with a Persian label (before 5.18.0) or without idioms (5.21.0), a Fastdic card without
        # English meanings at the top, collocations, idioms and marked Persian (before 5.20.0).
    if any(isinstance(d, dict) and d.get('offline_forms') for d in documents or []):
        return None  # Built from saved words: built again from their rebuilt results.
    try:
        limit = json.loads(key)[3].get('examples_per_definition', 3)
    except (ValueError, IndexError, TypeError, AttributeError):
        limit = 3
    notes = ''.join(LEADING_NOTES.findall(content))
    pages = [d['html'] for d in documents or [] if isinstance(d, dict) and d.get('html')]
    try:
        if source == 'fastdic':
            page = next((p for p in pages if 'results__container' in p), None)
            return block(source, notes + render_fastdic(BeautifulSoup(page, 'html.parser'), limit)) if page else None
        from app.oxford_scraper import main_senses, render_entry, entry_forms
        pieces = []
        for page in pages:
            soup = BeautifulSoup(page, 'html.parser')
            entry = soup.select_one('.entry')
            if not entry or not any(s.select_one(':scope > .def, :scope > .sensetop .def') for s in main_senses(entry)):
                continue  # "went": only "past tense of go".
            rendered = '<div class="oxford-entry">' + render_entry('', soup, limit, entry_forms(entry)[0]) + '</div>'
            if rendered not in pieces:
                pieces.append(rendered)
        return block(source, notes + ''.join(pieces)) if pieces else None
    except Exception:
        return None


def word_audio_priority(config):
    """Headword audio providers for language.source; unlisted languages use audio.priority."""
    audio, language = config.section('audio'), config.section('language')['source']
    table = audio.get('word', {})
    for code in (language, 'no' if language in ('nb', 'nn') else None):
        if code in table:
            return table[code]
    return audio['priority']


def select_audio(word, number, ctx, spoken=None):
    """Headword audio for word (as written). spoken is what text-to-speech and Fastdic say when it
    differs, e.g. "skål" for "en skål!" when the card hides markers; Lexin still uses word."""
    spoken = spoken or word
    if not ctx.config.section('audio')['enabled']:
        return ''
    for provider in word_audio_priority(ctx.config):
        if provider == 'lexin' and ctx.language not in ['no', 'nb', 'nn']:
            continue
        if provider in ('fastdic', 'oxford', 'cambridge') and ctx.language != 'en':
            continue
        accent = ctx.config.section('audio')['english_accent']
        cache_provider = provider + '_' + accent if provider in ('fastdic', 'oxford', 'cambridge') else provider
        try:
            cached = ctx.cached_audio(word if provider == 'lexin' else spoken, cache_provider)
            if not cached and provider in ('oxford', 'cambridge'):  # Saved in the other accent when the
                cached = ctx.cached_audio(spoken, provider + '_' + ('uk' if accent == 'us' else 'us'))  # page had only that one.
            if cached:
                return cached
            if provider in ('oxford', 'cambridge'):
                from app.dictionary_audio import recording
                data, found_accent = recording(provider, spoken, ctx)
                return ctx.save_audio(spoken, provider + '_' + found_accent, data)
            if provider == 'lexin':
                if word not in ctx.lexin_audio_attempted:
                    ctx.lexin(word, number, audio=True)
                sound = ctx.lexin_results.get(word, ('', ''))[1]
                if not sound:
                    # Lexin says this very form in an inflection table (gleder): its recording before the next provider.
                    sound = ctx.cached_audio(spoken, 'lexin_table')
                if not sound:
                    if 'lexin-form-note' in ctx.lexin_results.get(word, ('', ''))[0]:
                        continue  # Inflected form: Lexin's recording says the base word; the next provider says the form.
                    raise ValueError('No headword pronunciation available')
                return sound
            if provider == 'fastdic':
                page = ctx.fastdic_pages.get(spoken)  # The page the dictionary just used: no second request.
                if page is None:
                    page = ctx.fetch('https://fastdic.com/word/' + quote(spoken, safe='')).text
                soup = BeautifulSoup(page, 'html.parser')
                accent = ctx.config.section('audio')['english_accent']
                span = soup.select_one(f'span.audio.js-audio[data-type="{accent}"]')
                if not span or not span.get('data-src'):
                    raise ValueError('Pronunciation not found')
                url = f'https://cdn.fastdic.com/c-en-audios/{accent}/mp3/{span["data-src"]}.mp3'
                return ctx.save_audio(spoken, cache_provider, ctx.fetch(url).content)
            if provider == 'google_tts':
                from app.google_tts import speak
                language = ctx.audio_language('google_tts')
                return ctx.save_audio(spoken, cache_provider, speak(spoken, language, ctx))
        except Exception as exc:
            ctx.issue(word, provider + '_audio', exc)
    return ''
