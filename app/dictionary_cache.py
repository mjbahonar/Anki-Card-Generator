"""Persistent dictionary results and lossless media backups (stdlib SQLite).

Lexin entries are stored once, compressed, in ``entries``; a Lexin result's ``content`` keeps its
"gikk → gå" notes and an ``<!--entry:ID-->`` placeholder per entry, and is expanded on read, so
cards get exactly the HTML that was fetched. ``entry_forms`` indexes every inflected form of every
stored entry, which lets an inflected form be answered without a Lexin lookup. ``source_forms`` does
the same for other dictionaries' saved results (Fastdic: ran, runs, running -> the saved result of run).
"""
import hashlib
import html
import html as htmllib  # Inside methods "html" is often a local variable.
import json
import os
import re
from pathlib import Path
import sqlite3
import threading
import time
import zlib

from app.lexin_scraper import LEXIN_TRANSLATIONS, clean_entry, inflected_forms, normalize_headword


def cache_key(name, word, config, audio=False, extra=None):
    settings = {k: v for k, v in config.data['sources'].get(name, {}).items() if k != 'enabled'}
    if name == 'lexin':
        settings['adapter_revision'] = 2  # Multiple exact entries; legacy keys serve entries = 1 only.
        if settings.get('entries', 2) == 2:
            settings.pop('entries', None)  # Revision 2 always inspected two results.
        # form_entries only decides "not found" results, which record it themselves; found results
        # do not depend on it, so it must not change their key (5.8.0-5.9.0 included it by mistake).
        settings.pop('form_entries', None)
        settings.pop('offline_forms', None)  # How an answer was found, not what it is.
        settings.pop('also_forms', None)  # Saved entries of other base words are added when shown.
        if settings.get('translation', 'english') == 'english':
            settings.pop('translation', None)  # English results keep the keys they were saved with.
        if extra:
            settings['lookup'] = extra  # e.g. "a_infinitive": "å kjøpa" also shows the verb "kjøpe".
        settings.setdefault('variant', 'nynorsk' if config.data['language']['source'] == 'nn' else 'bokmal')
        settings['headword_audio'] = bool(audio)
        settings['table_audio'] = bool(settings.get('table_audio', False) and config.data['audio']['enabled']
                                      and config.data.get('cards', {}).get('normal', {}).get('audio', True))
        if settings['variant'] == 'both':
            settings['primary'] = 'nynorsk' if config.data['language']['source'] == 'nn' else 'bokmal'
    elif name == 'google_translate':
        settings['languages'] = config.data['language']
    elif name in ('fastdic', 'cambridge', 'oxford'):
        settings.setdefault('examples_per_definition', 3)
        settings.pop('offline_forms', None)  # How an answer was found, not what it is.
        for part in ('word_family', 'english', 'collocations', 'phrasal_verbs', 'idioms', 'english_only'):
            settings.pop(part, None)  # Fastdic parts a card shows; the result always holds them all.
    elif name == 'images':
        settings.setdefault('count', 3)
        settings.setdefault('priority', ['google', 'commons'])
        if 'bing' in settings['priority']:
            settings['bing_query'] = 'clipart'  # Bing searches "<word> clipart"; earlier plain-word results are not reused.
    # The adapter revision protects against reusing output from a changed parser.
    return json.dumps([1, name, normalize_headword(word), settings], sort_keys=True, ensure_ascii=False)


# A result found through an inflected form ("gikk → gå") carries this note in its content: an
# indirect translation. Statuses: found (direct), indirect, not_found.
INDIRECT_MARK = '%lexin-form-note%'
FORM_NOTE = re.compile(r'lexin-form-note(?: described)?"[^>]*>.*?(?:→|form of)(?: <strong>å</strong>)? <b>(.*?)</b>', re.S)


def key_translation(key):
    """Lexin's translation language a saved Lexin result was looked up in (english when not stated)."""
    try:
        settings = json.loads(key)[3]
    except (ValueError, IndexError, TypeError):
        return 'english'
    return settings.get('translation', 'english') if isinstance(settings, dict) else 'english'


# The Lexin translation language of a results row, in SQL ('english' for Lexin English, '' for others).
# Keys are json.dumps(..., sort_keys=True), so a non-English Lexin key holds '"translation": "persian"'.
TRANSLATION_SQL = ("CASE WHEN source != 'lexin' THEN '' "
                   + ''.join(f"""WHEN key LIKE '%"translation": "{name}"%' THEN '{name}' """
                             for name in LEXIN_TRANSLATIONS if name != 'english')
                   + "ELSE 'english' END")


def indirect_bases(content):
    """Base words of an indirect result, e.g. ['gå'] for gikk; [] for a direct result."""
    return list(dict.fromkeys(html.unescape(m) for m in FORM_NOTE.findall(content or '')))


def holds(path, digest):
    """Whether path is there with these contents; False too while another worker is writing it."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == digest
    except OSError:
        return False


def write_file(path, data):
    """Write a recording or image whole. Several workers may need the same file at once: each writes its own temporary
    file, and one that finds the file already in place (or open) leaves it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'{path.name}.{os.getpid()}-{threading.get_ident()}.tmp')
    try:
        temporary.write_bytes(data)
        for wait in (0.05, 0.2, 0.5, None):
            try:
                temporary.replace(path)
                return
            except PermissionError:  # Windows: another worker is reading or replacing it.
                if wait is None:
                    raise
                try:
                    if path.read_bytes() == data:
                        return
                except OSError:
                    pass
                time.sleep(wait)
    finally:
        temporary.unlink(missing_ok=True)


ENTRY_START = '<div class="gt-container'
ENTRY_SPLIT = re.compile(r'(?=<div class="lexin-form-note">)|(?=<div class="gt-container)')
ENTRY_REF = re.compile(r'<!--entry:([0-9a-f]{64})-->')
LEXIN_ID = re.compile(r'ordbank-speaker-id-(\d+)')
TAG = re.compile(r'<[^>]+>')  # For comparing entries by the text a card shows.


def fold_letters(word):
    """kjøtt, kjott and kjoett fold alike: å/æ/ø and the ways they are typed without them."""
    text = normalize_headword(str(word))
    for old, new in (('aa', 'a'), ('ae', 'a'), ('oe', 'o'), ('å', 'a'), ('æ', 'a'), ('ø', 'o')):
        text = text.replace(old, new)
    return text


def visible_text(markup):
    """The text a card shows, with spacing normalized: entries with the same text are one meaning."""
    return ' '.join(htmllib.unescape(TAG.sub(' ', markup)).split())


def pack(text):
    return zlib.compress(text.encode('utf-8'), 9)


def unpack(blob):
    return zlib.decompress(blob).decode('utf-8')


def split_lexin(content, documents):
    """Split a Lexin result into stored entries.

    Returns (manifest, documents, entries) where manifest is the content with every entry replaced
    by <!--entry:ID-->, documents point to entries instead of holding their raw HTML, and entries is
    a list of dicts (id, html, raw, headword, variant, lexin_id). Returns None when the content does
    not have the expected structure; it is then stored unchanged.
    """
    parts = [part for part in ENTRY_SPLIT.split(content) if part]
    blocks = [part for part in parts if part.startswith(ENTRY_START)]
    if ''.join(parts) != content or not blocks or ENTRY_REF.search(content):
        return None
    with_html = [i for i, d in enumerate(documents) if isinstance(d, dict) and d.get('html')]
    raws = [documents[i]['html'] for i in with_html] if len(with_html) == len(blocks) else [''] * len(blocks)
    documents = [dict(d) if isinstance(d, dict) else d for d in documents]
    from bs4 import BeautifulSoup
    entries, manifest, number = [], [], 0
    for part in parts:
        if not part.startswith(ENTRY_START):
            manifest.append(part)
            continue
        part = clean_entry(part)  # Same entry from different searches -> one stored version.
        digest = hashlib.sha256(part.encode('utf-8')).hexdigest()
        soup = BeautifulSoup(part, 'html.parser')
        lemma = soup.select_one('.grunnform')
        raw = raws[number]
        match = LEXIN_ID.search(raw)
        variant = 'nynorsk' if soup.select_one('dd[lang="nn"]') else 'bokmal'
        title = soup.select_one('.gt-title')
        target = title.get_text(strip=True).rsplit('–', 1)[-1].strip().lower() if title else 'english'
        if target in LEXIN_TRANSLATIONS and target != 'english':
            variant += '-' + target  # Lexin Persian / Ukrainian entries: their own variant, never mixed with English.
        entries.append({'id': digest, 'html': part, 'raw': raw,
                        'headword': lemma.get_text(' ', strip=True) if lemma else '',
                        'variant': variant,
                        'lexin_id': match.group(1) if match else ''})
        if len(with_html) == len(blocks):
            documents[with_html[number]] = {k: v for k, v in documents[with_html[number]].items() if k != 'html'}
            documents[with_html[number]]['entry'] = digest
        manifest.append(f'<!--entry:{digest}-->')
        number += 1
    return ''.join(manifest), documents, entries


# Parts of a saved page no card, word form or archive needs: icon drawings, scripts, styles, comments.
PAGE_JUNK = re.compile(r'<svg\b.*?</svg\s*>|<script\b.*?</script\s*>|<style\b.*?</style\s*>|'
                       r'<noscript\b.*?</noscript\s*>|<!--(?!entry:).*?-->', re.S | re.I)
# Fastdic's search box, FAQ, "how to cite" and nearby words; its ads (banners, the AI tool box, linked
# pictures) and meaning pictures, which cards do not show.
PAGE_PARTS = ('section.search, form.js-search-box, .results__faqs, .results__cite, #cite, #near-words, #faqs, '
              '.vt-word-banner, .relevant, .link-banner, a[href*="/go/"], .js-gallery, section.tab-wrapper')
PAGE_PARTS_MARKS = ('js-search-box', 'results__faqs', 'results__cite', 'id="cite"', 'id="near-words"', 'id="faqs"',
                    'vt-word-banner', 'link-banner', '/go/', 'js-gallery', 'tab-wrapper')
SLIM_SOURCES = ('fastdic', 'oxford', 'cambridge', 'dict_com', 'dictionary_com', 'faraazin', 'b_amooz')


def slim_page(markup):
    """A saved dictionary page without icons (SVG), scripts, styles, comments, Fastdic's search box, FAQ,
    citation and nearby-word boxes, ads and meaning pictures, with runs of whitespace made one space. The dictionary text, its markup and
    media links are kept, so cards and word forms are built from it exactly as from the full page."""
    text = re.sub(r'\s{2,}', ' ', PAGE_JUNK.sub('', str(markup)))
    if any(mark in text for mark in PAGE_PARTS_MARKS):  # Fastdic's search box, FAQ and "how to cite".
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(text, 'html.parser')
        for node in soup.select(PAGE_PARTS):
            node.decompose()
        text = str(soup)
    return text


# Dictionaries whose saved pages list a word's other forms: those forms are answered from the saved result.
FORM_SOURCES = ('fastdic', 'oxford')
FASTDIC_HEADER = re.compile(r'<header[^>]*class="[^"]*results__header.*?</header>', re.S)


def fastdic_forms(documents):
    """(headword, forms) from the saved Fastdic pages of a result: run, {run, ran, runs, running}.
    Fastdic lists past tense, past participle, 3rd person, -ing, plural, comparative and superlative."""
    from bs4 import BeautifulSoup
    headword, forms = '', set()
    for document in documents or []:
        match = FASTDIC_HEADER.search(document.get('html', '') if isinstance(document, dict) else '')
        if not match:
            continue
        header = BeautifulSoup(match.group(0), 'html.parser')
        try:
            headword = headword or str(json.loads(header.header.get('data-values', '{}')).get('word', ''))
        except (ValueError, AttributeError):
            pass
        title = header.select_one('h1')
        headword = headword or (title.get_text(' ', strip=True) if title else '')
        for value in header.select('.results__extra-item strong'):
            forms.update(part for part in re.split(r'[,/،]', value.get_text(' ', strip=True)) if part.strip())
    if headword:
        forms.add(headword)
    return headword.strip(), {normalize_headword(form) for form in forms if normalize_headword(form)}


# (database, source, index rule) whose older results were indexed in this process. New results are indexed when
# saved (put), so the check for unindexed ones runs once per program run, not for every word.
FORMS_INDEXED = set()
FORMS_INDEXING = threading.Lock()  # Parallel workers start together: one indexes, the others wait for it.


class DictionaryCache:
    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # A big database can be busy for many seconds (parallel workers, the search indexer, the overview).
        db = sqlite3.connect(self.path, timeout=60)
        try:
            db.execute('PRAGMA foreign_keys = ON')
            db.create_function('fold', 1, lambda text: str(text).casefold(), deterministic=True)
            db.executescript('''
            CREATE TABLE IF NOT EXISTS results (
                key TEXT PRIMARY KEY, source TEXT NOT NULL, word TEXT NOT NULL,
                content TEXT NOT NULL, sound TEXT NOT NULL, documents TEXT NOT NULL,
                saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS assets (
                digest TEXT PRIMARY KEY, data BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS result_media (
                key TEXT NOT NULL REFERENCES results(key) ON DELETE CASCADE,
                filename TEXT NOT NULL, kind TEXT NOT NULL,
                digest TEXT NOT NULL REFERENCES assets(digest),
                PRIMARY KEY (key, filename, kind));
            CREATE TABLE IF NOT EXISTS entries (
                id TEXT PRIMARY KEY, source TEXT NOT NULL, variant TEXT NOT NULL,
                headword TEXT NOT NULL, headword_key TEXT NOT NULL, lexin_id TEXT NOT NULL,
                html BLOB NOT NULL, raw BLOB NOT NULL,
                saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS result_entries (
                key TEXT NOT NULL REFERENCES results(key) ON DELETE CASCADE,
                entry_id TEXT NOT NULL REFERENCES entries(id),
                PRIMARY KEY (key, entry_id));
            CREATE INDEX IF NOT EXISTS result_entries_entry ON result_entries(entry_id);
            CREATE TABLE IF NOT EXISTS entry_forms (
                form TEXT NOT NULL, entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
                PRIMARY KEY (form, entry_id));
            CREATE INDEX IF NOT EXISTS entry_forms_entry ON entry_forms(entry_id);
            CREATE INDEX IF NOT EXISTS result_media_digest ON result_media(digest);
            CREATE INDEX IF NOT EXISTS result_media_filename ON result_media(filename);
            CREATE TABLE IF NOT EXISTS sound_files (
                filename TEXT PRIMARY KEY, digest TEXT NOT NULL,
                saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS entry_media (
                entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
                filename TEXT NOT NULL, kind TEXT NOT NULL, digest TEXT NOT NULL,
                PRIMARY KEY (entry_id, filename, kind));
            CREATE INDEX IF NOT EXISTS entry_media_digest ON entry_media(digest);
            CREATE TABLE IF NOT EXISTS source_forms (
                source TEXT NOT NULL, form TEXT NOT NULL,
                key TEXT NOT NULL REFERENCES results(key) ON DELETE CASCADE, headword TEXT NOT NULL,
                PRIMARY KEY (source, form, key));
            CREATE INDEX IF NOT EXISTS source_forms_key ON source_forms(key);
            ''')
        except Exception:
            db.close()
            raise
        return db

    @staticmethod
    def _clean(db, assets=True):
        """Drop entries no result uses, then (unless assets=False) media backups nothing uses."""
        db.execute('DELETE FROM entries WHERE NOT EXISTS (SELECT 1 FROM result_entries re WHERE re.entry_id = entries.id)')
        if assets:
            db.execute('DELETE FROM assets WHERE NOT EXISTS (SELECT 1 FROM result_media m WHERE m.digest = assets.digest) '
                       'AND NOT EXISTS (SELECT 1 FROM entry_media em WHERE em.digest = assets.digest) '
                       'AND NOT EXISTS (SELECT 1 FROM sound_files s WHERE s.digest = assets.digest)')

    @staticmethod
    def _expand(db, content):
        """Content with every <!--entry:ID--> replaced by the stored entry; None if one is missing."""
        ids = ENTRY_REF.findall(content or '')
        if not ids:
            return content
        found = {i: unpack(h) for i, h in db.execute(
            f'SELECT id, html FROM entries WHERE id IN ({",".join("?" * len(set(ids)))})', list(set(ids)))}
        if len(found) != len(set(ids)):
            return None
        return ENTRY_REF.sub(lambda m: found[m.group(1)], content)

    @staticmethod
    def _store_entries(db, key, source, entries, backups):
        for entry in entries:
            db.execute('INSERT OR IGNORE INTO entries(id, source, variant, headword, headword_key, lexin_id, html, raw) '
                       'VALUES(?,?,?,?,?,?,?,?)',
                       (entry['id'], source, entry['variant'], entry['headword'], normalize_headword(entry['headword']),
                        entry['lexin_id'], pack(entry['html']), pack(entry['raw'])))
            db.execute('INSERT OR IGNORE INTO result_entries VALUES(?,?)', (key, entry['id']))
            forms = inflected_forms(entry['html']) | {normalize_headword(entry['headword'])}
            db.executemany('INSERT OR IGNORE INTO entry_forms VALUES(?,?)',
                           [(form, entry['id']) for form in forms if form])
            for filename, kind, digest in backups:
                if filename in entry['html']:  # Table audio the entry plays.
                    db.execute('INSERT OR IGNORE INTO entry_media VALUES(?,?,?,?)', (entry['id'], filename, kind, digest))

    # Browsing and maintenance (settings GUI). A result with empty content records that the
    # dictionary answered and the word is definitely not in it; later runs skip the lookup.

    def stats(self):
        """Overview: file size, results per source (found / not found) and stored media."""
        info = {'path': str(self.path), 'exists': self.path.is_file(), 'file_bytes': 0, 'sources': [],
                'media': [], 'results': 0, 'not_found': 0, 'indirect': 0, 'words': 0, 'media_bytes': 0, 'text_bytes': 0,
                'oldest': None, 'newest': None}
        if not info['exists']:
            return info
        info['file_bytes'] = self.path.stat().st_size
        db = self.connect()
        try:
            # One row per dictionary; Lexin once per translation language (English, Persian, Ukrainian).
            for source, translation, total, missing, indirect, text, oldest, newest in db.execute(
                    f"SELECT source, {TRANSLATION_SQL} AS tr, COUNT(*), SUM(content=''), SUM(content LIKE ?), "
                    "SUM(LENGTH(content)+LENGTH(documents)), MIN(saved_at), MAX(saved_at) FROM results "
                    "GROUP BY source, tr ORDER BY COUNT(*) DESC", (INDIRECT_MARK,)):
                info['sources'].append({'source': source, 'translation': translation, 'results': total,
                                        'not_found': missing or 0, 'indirect': indirect or 0, 'text_bytes': text or 0,
                                        'oldest': oldest, 'newest': newest})
            stored = {}
            for source, variant, size in db.execute('SELECT source, variant, SUM(LENGTH(html) + LENGTH(raw)) '
                                                    'FROM entries GROUP BY source, variant'):
                translation = variant.split('-', 1)[1] if '-' in variant else 'english'  # bokmal-persian -> persian
                stored[source, translation] = stored.get((source, translation), 0) + (size or 0)
            for item in info['sources']:
                item['text_bytes'] += stored.get((item['source'], item['translation']), 0)  # Shared, compressed Lexin entries.
            info['entries'] = db.execute('SELECT COUNT(*) FROM entries').fetchone()[0]
            info['forms'] = db.execute('SELECT COUNT(DISTINCT form) FROM entry_forms').fetchone()[0]
            try:  # Fastdic and Oxford: forms listed on saved pages (indexed when forms are first asked for).
                info['forms'] += db.execute('SELECT COUNT(*) FROM (SELECT DISTINCT source, form FROM source_forms)').fetchone()[0]
            except sqlite3.Error:
                pass  # No such table yet.
            info['results'] = sum(s['results'] for s in info['sources'])
            info['not_found'] = sum(s['not_found'] for s in info['sources'])
            info['indirect'] = sum(s['indirect'] for s in info['sources'])
            info['text_bytes'] = sum(s['text_bytes'] for s in info['sources'])
            info['words'] = len({normalize_headword(w) for (w,) in db.execute('SELECT word FROM results')})
            dates = [s for s in info['sources'] if s['oldest']]
            if dates:
                info['oldest'] = min(s['oldest'] for s in dates)
                info['newest'] = max(s['newest'] for s in dates)
            # In short reads: while one runs nothing can be saved, and a database can hold 100,000 recordings.
            sizes = dict(self._in_parts(db, 'assets', 'digest, LENGTH(data)'))
            kinds = {}
            for kind, digest in self._in_parts(db, 'result_media', 'kind, digest'):
                kinds.setdefault(kind, set()).add(digest)
            for kind in sorted(kinds):
                found = [sizes[digest] for digest in kinds[kind] if digest in sizes]
                info['media'].append({'kind': kind, 'files': len(found), 'bytes': sum(found)})
            info['media_bytes'] = sum(sizes.values())
        finally:
            db.close()
        return info

    READ_ROWS = 2000

    @classmethod
    def _in_parts(cls, db, table, columns):
        """Every row of a big table, read a part at a time so that others can save in between."""
        last = 0
        while True:
            rows = db.execute(f'SELECT rowid, {columns} FROM {table} WHERE rowid > ? ORDER BY rowid LIMIT ?',
                              (last, cls.READ_ROWS)).fetchall()
            if not rows:
                return
            last = rows[-1][0]
            for row in rows:
                yield row[1:]

    @staticmethod
    def _filter(query='', source=None, status=None):
        """SQL WHERE clause (on alias r) for a word search, dictionary and found/not-found status."""
        where, args = [], []
        if query.strip():
            where.append('instr(fold(r.word), ?) > 0')  # LIKE ignores case in a-z only: not in Å, Æ and Ø.
            args.append(query.strip().casefold())
        if source:
            where.append('r.source = ?')
            args.append(source)
        if status == 'found':  # Direct: the word itself is a headword.
            where.append("r.content != '' AND r.content NOT LIKE ?")
            args.append(INDIRECT_MARK)
        elif status == 'indirect':  # Through an inflected form (gikk → gå).
            where.append('r.content LIKE ?')
            args.append(INDIRECT_MARK)
        elif status == 'offline':  # Built from stored entries without a Lexin lookup.
            where.append('r.documents LIKE ?')
            args.append('%"offline_forms": true%')
        elif status == 'not_found':
            where.append("r.content = ''")
        return (' WHERE ' + ' AND '.join(where)) if where else '', args

    def search(self, query='', source=None, status=None, limit=100, offset=0):
        """Cached results whose word contains query; status is None, 'found', 'indirect', 'offline' or 'not_found'."""
        if not self.path.is_file():
            return {'total': 0, 'rows': []}
        clause, args = self._filter(query, source, status)
        db = self.connect()
        try:
            total = db.execute('SELECT COUNT(*) FROM results r' + clause, args).fetchone()[0]
            rows = db.execute(
                'SELECT r.key, r.word, r.source, r.content = \'\', r.saved_at, LENGTH(r.content) + LENGTH(r.documents) + '
                '(SELECT COALESCE(SUM(LENGTH(e.html) + LENGTH(e.raw)), 0) FROM result_entries re '
                'JOIN entries e ON e.id = re.entry_id WHERE re.key = r.key), '
                'CASE WHEN r.content LIKE \'%lexin-form-note%\' THEN r.content ELSE \'\' END, '
                'r.documents LIKE \'%"offline_forms": true%\', r.documents LIKE \'%"lexin_missed": true%\', '
                '(SELECT COUNT(*) FROM result_media m WHERE m.key = r.key), '
                '(SELECT COALESCE(SUM(LENGTH(a.data)), 0) FROM result_media m JOIN assets a USING(digest) WHERE m.key = r.key) '
                'FROM results r' + clause + ' ORDER BY r.word COLLATE NOCASE, r.source LIMIT ? OFFSET ?', args + [int(limit), int(offset)]).fetchall()
        finally:
            db.close()
        return {'total': total, 'rows': [
            {'key': key, 'word': word, 'source': src, 'not_found': bool(missing), 'saved_at': saved,
             'indirect': indirect_bases(note), 'offline': bool(offline), 'lexin_missed': bool(missed),
             'text_bytes': text or 0, 'media_files': files, 'media_bytes': size,
             'translation': key_translation(key) if src == 'lexin' else ''}
            for key, word, src, missing, saved, text, note, offline, missed, files, size in rows]}

    def entry(self, key):
        """One cached result: its card HTML and the media file names it restores."""
        if not self.path.is_file():
            return None
        db = self.connect()
        try:
            row = db.execute('SELECT word, source, content, sound, saved_at FROM results WHERE key=?', (key,)).fetchone()
            if row is None:
                return None
            row = (row[0], row[1], self._expand(db, row[2]) or '', row[3], row[4])
            documents = db.execute('SELECT documents FROM results WHERE key=?', (key,)).fetchone()[0]
            row = (row[0], row[1], self._restyle(db, key, row[1], row[2], documents) or row[2], row[3], row[4])
            media = db.execute('SELECT m.filename, m.kind, LENGTH(a.data) FROM result_media m JOIN assets a USING(digest) '
                               'WHERE m.key=? ORDER BY m.kind, m.filename', (key,)).fetchall()
        finally:
            db.close()
        word, source, content, sound, saved = row
        try:
            settings = json.loads(key)[3]
        except (ValueError, IndexError, TypeError):
            settings = {}
        return {'key': key, 'word': word, 'source': source, 'content': content, 'sound': sound, 'saved_at': saved,
                'not_found': not content, 'settings': settings,
                'media': [{'filename': f, 'kind': k, 'bytes': b} for f, k, b in media]}

    def delete_keys(self, keys):
        """Remove the given results and backups no other result uses; local files stay."""
        if not self.path.is_file() or not keys:
            return 0
        db = self.connect()
        try:
            with db:
                count = sum(db.execute('DELETE FROM results WHERE key=?', (key,)).rowcount for key in keys)
                self._clean(db)
            return count
        finally:
            db.close()

    def delete_matching(self, query='', source=None, status=None):
        """Remove every result a search would list (same filters); unused backups go too."""
        if not self.path.is_file():
            return 0
        clause, args = self._filter(query, source, status)
        db = self.connect()
        try:
            with db:
                count = db.execute('DELETE FROM results WHERE key IN (SELECT r.key FROM results r' + clause + ')',
                                   args).rowcount
                self._clean(db)
            return count
        finally:
            db.close()

    def delete_not_found(self, source=None, translation=None):
        """Forget "not in this dictionary" results so those words are looked up again. translation:
        only that Lexin language's (english, persian, ukrainian)."""
        if not self.path.is_file():
            return 0
        clause, args = "DELETE FROM results WHERE content = ''", []
        if source:
            clause, args = clause + ' AND source = ?', args + [source]
        if translation:
            clause, args = clause + f' AND {TRANSLATION_SQL} = ?', args + [translation]
        db = self.connect()
        try:
            with db:
                return db.execute(clause, args).rowcount
        finally:
            db.close()

    def slim_pages(self):
        """Remove icons, scripts and styles from the pages saved with dictionary results (slim_page).
        Returns how many results changed. Cards are unchanged; Compact file returns the space."""
        if not self.path.is_file():
            return 0
        changed = 0
        db = self.connect()
        try:
            rows = db.execute(f"SELECT key, documents FROM results WHERE source IN ({','.join('?' * len(SLIM_SOURCES))}) "
                              "AND documents LIKE '%html%'", SLIM_SOURCES).fetchall()
            with db:
                for key, documents in rows:
                    try:
                        items = json.loads(documents)
                    except ValueError:
                        continue
                    slimmed = [self._slim_document(d) for d in items]
                    text = json.dumps(slimmed, ensure_ascii=False)
                    if len(text) < len(documents):
                        db.execute('UPDATE results SET documents = ? WHERE key = ?', (text, key))
                        kept = {name for d in slimmed if isinstance(d, dict) for name in (d.get('assets') or {}).values()}
                        for (filename,) in db.execute("SELECT filename FROM result_media WHERE key = ? AND kind = 'archive'",
                                                      (key,)).fetchall():
                            if filename not in kept:  # A picture of a removed part (an ad).
                                db.execute("DELETE FROM result_media WHERE key = ? AND kind = 'archive' AND filename = ?",
                                           (key, filename))
                        changed += 1
                self._clean(db)  # Pictures no result uses any more.
        finally:
            db.close()
        return changed

    @staticmethod
    def _slim_document(document):
        """A saved page slimmed, keeping only the archived pictures it still shows."""
        if not isinstance(document, dict) or not isinstance(document.get('html'), str):
            return document
        page = slim_page(document['html'])
        def shown(url):  # Pages may give a picture's address relative or with &amp;: its file name is enough.
            name = url.split('?', 1)[0].rstrip('/').rsplit('/', 1)[-1]
            return url in page or bool(name) and name in page
        assets = {url: name for url, name in (document.get('assets') or {}).items() if shown(url)}
        return dict(document, html=page, assets=assets)

    def compact(self):
        """Slim the saved pages, then rebuild the file so space from deleted results and removed page
        parts is returned to the disk."""
        if not self.path.is_file():
            return 0, 0
        before = self.path.stat().st_size
        self.slim_pages()
        db = self.connect()
        try:
            db.execute('VACUUM')
        finally:
            db.close()
        return before, self.path.stat().st_size

    def word_keys(self, word, source=None):
        """[(key, source)] of every cached variant of a normalized word."""
        if not self.path.is_file():
            return []
        normalized = normalize_headword(word)
        db = self.connect()
        try:
            rows = db.execute('SELECT key, source, word FROM results' + (' WHERE source=?' if source else ''),
                              (source,) if source else ()).fetchall()
        finally:
            db.close()
        return [(key, name) for key, name, stored_word in rows if normalize_headword(stored_word) == normalized]

    def delete_word(self, word, source=None):
        """Remove every cached variant for a normalized word; keep local media files."""
        if not self.path.is_file():
            return 0
        normalized = normalize_headword(word)
        db = self.connect()
        try:
            rows = db.execute('SELECT key, word FROM results' + (' WHERE source=?' if source else ''),
                              (source,) if source else ()).fetchall()
            keys = [(key,) for key, stored_word in rows if normalize_headword(stored_word) == normalized]
            with db:
                db.executemany('DELETE FROM results WHERE key=?', keys)
                if keys:
                    self._clean(db)
            return len(keys)
        finally:
            db.close()

    def delete_source(self, source):
        """Remove every cached result of one source, its unused backups and archive files, then shrink the file.

        Returns (removed results, removed archive files). Local audio/image folders are not touched.
        """
        if not self.path.is_file():
            return 0, 0
        db = self.connect()
        try:
            archived = {name for (name,) in db.execute(
                "SELECT DISTINCT m.filename FROM result_media m JOIN results r USING(key) "
                "WHERE r.source=? AND m.kind='archive'", (source,))}
            with db:
                count = db.execute('DELETE FROM results WHERE source=?', (source,)).rowcount
                self._clean(db)
                still_used = {name for (name,) in db.execute(
                    "SELECT DISTINCT filename FROM result_media WHERE kind='archive'")}
            db.execute('VACUUM')  # SQLite keeps freed pages until the file is rebuilt.
        finally:
            db.close()
        removed = 0
        folder = self.path.parent / 'media'
        for name in archived - still_used:
            path = folder / name
            if Path(name).name == name and path.is_file():
                path.unlink()
                removed += 1
        return count, removed

    def get(self, key, ctx):
        if not self.path.is_file():
            return None
        db = self.connect()
        try:
            row = db.execute('SELECT content, sound, documents, source FROM results WHERE key=?', (key,)).fetchone()
            if row is None:
                return None
            restyled = self._restyle(db, key, row[3], row[0], row[2])
            if restyled is None:
                return None  # An offline answer saved in the older card design: answer it again.
            row = (restyled, row[1], row[2])
            media = db.execute('SELECT filename, kind, digest, data FROM result_media '
                               'JOIN assets USING(digest) WHERE key=?', (key,)).fetchall()
            if len(media) != db.execute('SELECT COUNT(*) FROM result_media WHERE key=?', (key,)).fetchone()[0]:
                return None
            # Validate the complete backup before restoring anything.
            if any(Path(filename).name != filename or kind not in ('audio', 'image', 'archive')
                   or hashlib.sha256(data).hexdigest() != digest
                   for filename, kind, digest, data in media):
                return None
            for filename, kind, digest, data in media:
                if kind == 'archive':
                    continue  # Archives stay in the database (archived()): no copy on disk.
                folder = ctx.audio_dir if kind == 'audio' else ctx.images_dir
                path = folder / filename
                if not holds(path, digest):
                    write_file(path, data)
                if kind != 'archive':
                    ctx.register_media(path)
            content = self._expand(db, row[0])
            if content is None:
                return None  # A stored entry is missing: fetch again.
            return content, row[1], json.loads(row[2])
        finally:
            db.close()

    def archived(self, filename):
        """A file archived with a saved page (an Oxford or Cambridge recording, an image), read from the
        database itself; None when it holds none by that name. Archives are kept only here (no folder)."""
        if Path(str(filename)).name != filename or not self.path.is_file():
            return None
        db = self.connect()
        try:
            row = db.execute("SELECT a.data FROM result_media m JOIN assets a USING(digest) "
                             "WHERE m.filename = ? AND m.kind = 'archive' LIMIT 1", (filename,)).fetchone()
        finally:
            db.close()
        return bytes(row[0]) if row else None

    # Recordings of the database's audio folder (Audio/<database>) are kept inside the database too, so the
    # database alone holds them: a file missing from the folder is taken back from here (stored_sound).
    def has_sound(self, filename):
        if Path(str(filename)).name != filename or not self.path.is_file():
            return False
        db = self.connect()
        try:
            return db.execute('SELECT 1 FROM sound_files WHERE filename = ?', (filename,)).fetchone() is not None
        finally:
            db.close()

    def store_sound(self, filename, data):
        """Keep a recording (its file name and bytes) in the database; the same bytes are stored once."""
        if Path(str(filename)).name != filename:
            raise ValueError('A recording is kept by its plain file name')
        digest = hashlib.sha256(data).hexdigest()
        db = self.connect()
        try:
            with db:
                db.execute('INSERT INTO assets VALUES(?,?) ON CONFLICT(digest) DO NOTHING', (digest, data))
                db.execute('INSERT OR REPLACE INTO sound_files(filename, digest) VALUES(?,?)', (filename, digest))
        finally:
            db.close()

    def stored_sound(self, filename):
        """The bytes of a recording kept in the database by its file name (sound_files, or a result's or
        Lexin entry's audio), or None."""
        if Path(str(filename)).name != filename or not self.path.is_file():
            return None
        db = self.connect()
        try:
            for query in ('SELECT a.data FROM sound_files s JOIN assets a USING(digest) WHERE s.filename = ?',
                          "SELECT a.data FROM result_media m JOIN assets a USING(digest) WHERE m.filename = ? AND m.kind = 'audio'",
                          "SELECT a.data FROM entry_media m JOIN assets a USING(digest) WHERE m.filename = ? AND m.kind = 'audio'"):
                row = db.execute(query + ' LIMIT 1', (filename,)).fetchone()
                if row:
                    return bytes(row[0])
        finally:
            db.close()
        return None

    def pack_sounds(self, folder, log=print):
        """Keep every recording of folder (the database's audio folder) in the database. Returns (added,
        already kept, not a recording). The folder is left as it is."""
        folder = Path(folder)
        if not folder.is_dir():
            return 0, 0, 0
        added = kept = skipped = 0
        db = self.connect()
        try:
            known = {name for name, in db.execute('SELECT filename FROM sound_files')}
            batch = []
            def flush():
                with db:
                    for filename, digest, data in batch:
                        db.execute('INSERT INTO assets VALUES(?,?) ON CONFLICT(digest) DO NOTHING', (digest, data))
                        db.execute('INSERT OR REPLACE INTO sound_files(filename, digest) VALUES(?,?)', (filename, digest))
                batch.clear()
            with os.scandir(folder) as entries:
                for entry in entries:
                    if not entry.is_file() or not entry.name.lower().endswith('.mp3'):
                        skipped += entry.is_file()
                        continue
                    if entry.name in known:
                        kept += 1
                        continue
                    data = Path(entry.path).read_bytes()
                    if len(data) < 128 or not (data.startswith(b'ID3') or (data[0] == 255 and data[1] & 224 == 224)):
                        skipped += 1
                        continue
                    batch.append((entry.name, hashlib.sha256(data).hexdigest(), data))
                    added += 1
                    if len(batch) >= 500:
                        flush()
                    if added % 10000 == 0:
                        log(f'  {added} recordings kept so far ...')
            if batch:
                flush()
        finally:
            db.close()
        return added, kept, skipped

    def put(self, key, source, word, content, sound, documents, media):
        """media: (path, kind) of files on disk, or (filename, kind, data) of archives kept in memory."""
        backups = []
        for item in media:
            if len(item) == 3:
                filename, kind, data = item
            else:
                path, kind = item
                filename, data = path.name, path.read_bytes()
            backups.append((filename, kind, hashlib.sha256(data).hexdigest(), data))
        split = split_lexin(content, documents) if source == 'lexin' and content else None
        if split:
            content, documents, entries = split
        db = self.connect()
        try:
            with db:
                db.execute('INSERT OR REPLACE INTO results(key,source,word,content,sound,documents) VALUES(?,?,?,?,?,?)',
                           (key, source, word, content, sound, json.dumps(documents, ensure_ascii=False)))
                for filename, kind, digest, data in backups:
                    db.execute('INSERT INTO assets VALUES(?,?) ON CONFLICT(digest) DO UPDATE SET data=excluded.data',
                               (digest, data))
                    db.execute('INSERT INTO result_media VALUES(?,?,?,?)', (key, filename, kind, digest))
                if split:
                    self._store_entries(db, key, source, entries, [b[:3] for b in backups])
                    self._clean(db, assets=False)  # Entries a replaced result used and nothing else does.
                if source in FORM_SOURCES and content:
                    db.execute('DELETE FROM source_forms WHERE key = ?', (key,))
                    self._index_forms(db, key, source, word, documents)
            self._index_for_search(db, ['r:' + key] + ['e:' + entry['id'] for entry in (split[2] if split else ())])
        finally:
            db.close()

    @staticmethod
    def _index_for_search(db, refs):
        """Add what was just saved (refs) to the full-text search index, when this database has one. The
        triggers queued it; anything else waiting in the queue is left to the GUI's indexer."""
        try:
            from app import search_index
            if search_index.has_index(db):
                search_index.update(db, refs=refs)
        except Exception:
            pass  # Search is extra: a problem with it never stops a lookup from being saved.

    STORE_VERSION = 3  # PRAGMA user_version: 3 = entries stored once, without search or row marks.

    def upgrade(self, progress=None):
        """Move Lexin results into the shared, compressed entry store and merge versions of the same entry
        that differ only in search marks. Returns (results converted, entries stored, forms indexed).
        Results read back as before, minus the invisible marks. Run compact() afterwards."""
        if not self.path.is_file():
            return 0, 0, 0
        db = self.connect()
        converted = 0
        try:
            merged = db.execute('PRAGMA user_version').fetchone()[0] >= self.STORE_VERSION
            keys = [k for (k,) in db.execute(
                "SELECT key FROM results WHERE source='lexin' AND content != ''"
                + (" AND content NOT LIKE '%<!--entry:%'" if merged else ''))]
            for start in range(0, len(keys), 200):
                with db:
                    for key in keys[start:start + 200]:
                        content, documents = db.execute('SELECT content, documents FROM results WHERE key=?', (key,)).fetchone()
                        documents = json.loads(documents)
                        if ENTRY_REF.search(content):  # Already in the store: rebuild, then store merged.
                            content = self._expand(db, content)
                            if content is None:
                                continue
                            for document in documents:
                                if isinstance(document, dict) and document.get('entry'):
                                    raw = db.execute('SELECT raw FROM entries WHERE id=?', (document['entry'],)).fetchone()
                                    document.pop('entry')
                                    document['html'] = unpack(raw[0]) if raw else ''
                        split = split_lexin(content, documents)
                        if not split:
                            continue
                        manifest, documents, entries = split
                        media = db.execute('SELECT filename, kind, digest FROM result_media WHERE key=?', (key,)).fetchall()
                        db.execute('DELETE FROM result_entries WHERE key=?', (key,))
                        db.execute('UPDATE results SET content=?, documents=? WHERE key=?',
                                   (manifest, json.dumps(documents, ensure_ascii=False), key))
                        self._store_entries(db, key, 'lexin', entries, media)
                        converted += 1
                if progress:
                    progress(min(start + 200, len(keys)), len(keys))
            with db:
                self._clean(db)
                db.execute(f'PRAGMA user_version = {self.STORE_VERSION}')
            totals = db.execute('SELECT (SELECT COUNT(*) FROM entries), (SELECT COUNT(*) FROM entry_forms)').fetchone()
        finally:
            db.close()
        return converted, totals[0], totals[1]

    def suggest(self, word, limit=3):
        """Saved words that differ from word only in å/æ/ø or their usual spellings (kjott -> kjøtt)."""
        wanted = fold_letters(word)
        if not self.path.is_file() or not wanted:
            return []
        db = self.connect()
        try:
            words = [w for (w,) in db.execute(
                "SELECT headword FROM entries UNION SELECT word FROM results WHERE length(content) > 0")]
        finally:
            db.close()
        found = {}
        for candidate in words:
            if fold_letters(candidate) == wanted and normalize_headword(candidate) != normalize_headword(word):
                found.setdefault(normalize_headword(candidate), candidate)
        return sorted(found.values(), key=str.casefold)[:limit]

    def form_info(self, word):
        """What the form index knows about a word: whether it is a stored headword (and its forms),
        and which stored headwords list it as an inflected form."""
        info = {'word': word, 'key': normalize_headword(word), 'headword': [], 'bases': []}
        if not self.path.is_file() or not info['key']:
            return info
        db = self.connect()
        try:
            for variant, in db.execute('SELECT DISTINCT variant FROM entries WHERE headword_key=? ORDER BY variant',
                                       (info['key'],)):
                forms = [f for (f,) in db.execute(
                    'SELECT DISTINCT f.form FROM entry_forms f JOIN entries e ON e.id = f.entry_id '
                    'WHERE e.headword_key=? AND e.variant=? ORDER BY f.form', (info['key'], variant))]
                meanings = db.execute('SELECT COUNT(*) FROM entries WHERE headword_key=? AND variant=?',
                                      (info['key'], variant)).fetchone()[0]
                info['headword'].append({'variant': variant, 'forms': forms, 'entries': meanings})
            info['bases'] = [{'headword': h, 'variant': v, 'entries': n} for h, v, n in db.execute(
                'SELECT e.headword, e.variant, COUNT(DISTINCT e.id) FROM entry_forms f JOIN entries e ON e.id = f.entry_id '
                'WHERE f.form=? AND e.headword_key != ? GROUP BY e.headword, e.variant ORDER BY e.headword',
                (info['key'], info['key']))]
        finally:
            db.close()
        return info

    def form_entries(self, form, variant, other_bases=False):
        """Stored entries whose inflection table holds form, when form is not itself a stored headword.
        One entry per meaning (the newest copy, with table audio when there is one). [] when the index
        cannot answer. other_bases: the entries of other headwords even when form is one itself
        ("var" -> the entries of "være")."""
        if not self.path.is_file():
            return []
        key = normalize_headword(form)
        db = self.connect()
        try:
            if not other_bases and db.execute('SELECT 1 FROM entries WHERE headword_key=? AND variant=? LIMIT 1',
                                              (key, variant)).fetchone():
                return []  # The word is a headword itself: Lexin's own result is needed.
            rows = db.execute('SELECT e.id, e.headword, e.html FROM entry_forms f JOIN entries e ON e.id = f.entry_id '
                              'WHERE f.form=? AND e.variant=? AND e.headword_key != ? ORDER BY e.saved_at DESC',
                              (key, variant, key)).fetchall()
            return self._one_per_meaning(db, rows)
        finally:
            db.close()

    @staticmethod
    def _one_per_meaning(db, rows):
        """(id, headword, html blob) rows, newest first -> one entry per meaning. lexin_id is the headword's
        pronunciation id, shared by all its meanings, so it cannot tell meanings apart; the visible text
        can. Copies with the same text (for example with and without table-audio buttons) are one
        meaning: keep the one with audio."""
        chosen = {}
        for entry_id, headword, blob in rows:
            html = unpack(blob)
            identity = visible_text(html)
            if identity in chosen and ('<audio' not in html or '<audio' in chosen[identity]['html']):
                continue
            media = db.execute('SELECT m.filename, m.kind, a.data FROM entry_media m JOIN assets a USING(digest) '
                               'WHERE m.entry_id=?', (entry_id,)).fetchall()
            chosen[identity] = {'id': entry_id, 'headword': headword, 'html': html, 'media': media}
        return sorted(chosen.values(), key=lambda e: (normalize_headword(e['headword']), e['id']))

    def offline_answer(self, word, variant, audio_dir=None):
        """Card HTML from saved entries alone, for when Lexin cannot be reached: the word's own entries,
        then the words it is an inflected form of, each meaning once. '' when nothing is saved.
        audio_dir: where the table pronunciations those entries play are restored."""
        if not self.path.is_file():
            return ''
        from app.lexin_scraper import clean_entry, form_note, merge_form_notes
        key = normalize_headword(word)
        db = self.connect()
        try:
            own = self._one_per_meaning(db, db.execute(
                'SELECT id, headword, html FROM entries WHERE headword_key=? AND variant=? ORDER BY saved_at DESC',
                (key, variant)).fetchall())
        finally:
            db.close()
        shown, parts = '', []
        for entry in own + self.form_entries(word, variant, other_bases=True):
            html = clean_entry(entry['html'])
            text = visible_text(html)
            if text in shown:
                continue
            shown += ' ' + text
            parts.append(html if normalize_headword(entry['headword']) == key else form_note(word, entry['headword']) + html)
            for filename, kind, data in entry['media'] if audio_dir is not None else ():
                path = Path(audio_dir) / filename
                if kind == 'audio' and Path(filename).name == filename and not path.is_file():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
        return merge_form_notes(''.join(parts))

    @staticmethod
    def _restyle(db, key, source, content, documents):
        """A Fastdic or Oxford result saved in an older card design, rebuilt from its saved pages and
        stored that way (once); other results unchanged. None for an offline answer that has to be
        built again; the old card when its pages cannot rebuild it."""
        from app.sources import RESTYLED_SOURCES, restyle_card
        if source not in RESTYLED_SOURCES or not content:
            return content
        try:
            documents = json.loads(documents) if isinstance(documents, str) else documents
        except ValueError:
            documents = []
        restyled = restyle_card(source, key, content, documents)
        if restyled is None:
            offline = any(isinstance(d, dict) and d.get('offline_forms') for d in documents or [])
            return None if offline else content
        if restyled != content:
            with db:
                db.execute('UPDATE results SET content = ? WHERE key = ?', (restyled, key))
        return restyled

    @staticmethod
    def _index_forms(db, key, source, word, documents):
        """Index the forms a saved result's pages list. The word itself is always indexed, which also
        marks the result as indexed (results saved before this index are indexed on first use)."""
        if source == 'oxford':
            from app.oxford_scraper import oxford_forms
            headword, forms = oxford_forms(documents)
        else:
            headword, forms = fastdic_forms(documents) if source == 'fastdic' else ('', set())
        forms.add(normalize_headword(word))
        db.executemany('INSERT OR IGNORE INTO source_forms VALUES(?,?,?,?)',
                       [(source, form, key, headword or word) for form in forms if form])

    FORM_INDEX_VERSION = '2'  # 2: Oxford plurals given in senses (mouse: mice). A change re-indexes on first use.

    def _renew_form_index(self, db):
        """Clear source_forms when an older indexing rule built it; it is only an index, rebuilt from the
        saved pages the next time forms are asked for. The rule's version is kept in cache_info."""
        db.execute('CREATE TABLE IF NOT EXISTS cache_info (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
        row = db.execute("SELECT value FROM cache_info WHERE name = 'form_index_version'").fetchone()
        if row and row[0] == self.FORM_INDEX_VERSION:
            return
        with db:
            db.execute('DELETE FROM source_forms')
            db.execute("INSERT OR REPLACE INTO cache_info VALUES ('form_index_version', ?)", (self.FORM_INDEX_VERSION,))

    def _index_missing_forms(self, db, source):
        """Index the results saved before the form index existed (or before its rule changed). Only keys are
        scanned: reading every page to find the few unindexed ones took about 0.6 s a word on 80,000 results."""
        missing = [key for key, in db.execute(
            'SELECT key FROM results r WHERE source = ? '
            'AND NOT EXISTS (SELECT 1 FROM source_forms f WHERE f.key = r.key)', (source,))]
        for start in range(0, len(missing), 200):
            with db:
                for key in missing[start:start + 200]:
                    row = db.execute("SELECT word, documents FROM results WHERE key = ? AND content != ''",
                                     (key,)).fetchone()
                    if not row:
                        continue
                    try:
                        documents = json.loads(row[1])
                    except ValueError:
                        documents = []
                    self._index_forms(db, key, source, row[0], documents)

    def form_results(self, source, form):
        """Saved results of source whose pages list form as one of the word's forms (ran -> run), for
        another word than form itself: [{'key', 'word', 'headword', 'content'}], newest first."""
        if not self.path.is_file():
            return []
        form = normalize_headword(form)
        db = self.connect()
        try:
            self._renew_form_index(db)
            checked = (str(self.path.resolve()), source, self.FORM_INDEX_VERSION)
            if checked not in FORMS_INDEXED:
                with FORMS_INDEXING:
                    if checked not in FORMS_INDEXED:
                        self._index_missing_forms(db, source)
                        FORMS_INDEXED.add(checked)
            rows = db.execute(
                'SELECT r.key, r.word, f.headword, r.content, r.documents FROM source_forms f JOIN results r USING(key) '
                "WHERE f.source = ? AND f.form = ? AND r.content != '' ORDER BY r.saved_at DESC", (source, form)).fetchall()
            found = []
            for key, word, headword, content, documents in rows:
                if normalize_headword(word) == form or '"offline_forms": true' in documents:
                    continue
                content = self._restyle(db, key, source, content, documents)  # Today's card design.
                if content:
                    found.append({'key': key, 'word': word, 'headword': headword, 'content': content})
            found = self._closest(db, found)
        finally:
            db.close()
        return found

    @staticmethod
    def _closest(db, found):
        """Leave out a word that is itself a form of another one found: Fastdic's adjective page absorbed lists
        absorbs and absorbing too, but those are forms of the verb absorb, which is also found."""
        def lists(row, other):  # row's page lists other's headword as a form.
            return db.execute('SELECT 1 FROM source_forms WHERE key = ? AND form = ?',
                              (row['key'], normalize_headword(other['headword']))).fetchone() is not None
        heads = {row['key']: normalize_headword(row['headword']) for row in found}
        return [row for row in found
                if not any(other is not row and heads[other['key']] != heads[row['key']]
                           and lists(other, row) and not lists(row, other) for other in found)]

    def base_words(self):
        """Lexin base words: the headwords of saved entries, one per word (hus, not husene), with the
        variants (bokmal, nynorsk) and translation languages (english, persian, ...) they are saved in."""
        if not self.path.is_file():
            return []
        words = {}
        db = self.connect()
        try:
            for headword, key, variant in db.execute(
                    "SELECT headword, headword_key, variant FROM entries WHERE source = 'lexin' ORDER BY saved_at"):
                base, _, translation = variant.partition('-')
                item = words.setdefault(key, {'word': headword.strip(), 'variants': set(), 'translations': set()})
                item['variants'].add(base)
                item['translations'].add(translation or 'english')
        finally:
            db.close()
        return [words[key] for key in sorted(words)]

    def lexin_forms(self, languages=('bokmal',), only_missing=True, words=None):
        """Forms of saved Lexin inflection tables without Lexin's own recording: {headword key: {'word',
        'forms': {language: forms}}}. only_missing: just those with no recording at all, not Google's.
        words: only entries that are, or have in their table, one of these words."""
        from app.lexin_scraper import table_forms
        found = {}
        if not self.path.is_file():
            return found
        db = self.connect()
        try:
            query = "SELECT id, headword, headword_key, variant, html FROM entries WHERE source = 'lexin'"
            if words is not None:
                ids = {i for word in words for i, in
                       db.execute('SELECT entry_id FROM entry_forms WHERE form = ?', (normalize_headword(word),))}
            for entry, headword, key, variant, blob in db.execute(query + ' ORDER BY saved_at, id'):
                language = variant.partition('-')[0]
                if language not in languages or not key or (words is not None and entry not in ids):
                    continue
                for form, filename in table_forms(unpack(blob)):
                    if not filename or (not only_missing and not filename.startswith('lexin_table_')):
                        item = found.setdefault(key, {'word': headword.strip(), 'forms': {}})
                        item['forms'].setdefault(language, set()).add(form)
        finally:
            db.close()
        return found

    def set_form_sounds(self, headword_key, language, sounds, folder):
        """Put recordings (form -> file name in folder) in the saved tables of a headword, in every Lexin
        translation. The entry keeps its ID, so results and cards that show it need no change. A Google
        recording that is replaced stays in the database (sound_files). Returns the number of cells changed."""
        from app.lexin_scraper import with_form_sounds
        changed = 0
        db = self.connect()
        try:
            with db:
                query = "SELECT id, variant, html FROM entries WHERE source = 'lexin' AND headword_key = ?"
                # By the form index, which holds nearly every headword too: entries has no index on its own.
                rows = db.execute(query + ' AND id IN (SELECT entry_id FROM entry_forms WHERE form = ?)',
                                  (headword_key, headword_key)).fetchall()
                for entry, variant, blob in rows or db.execute(query, (headword_key,)).fetchall():
                    if variant.partition('-')[0] != language:
                        continue
                    html, added, dropped, cells = with_form_sounds(unpack(blob), sounds)
                    if not added:
                        continue
                    changed += cells
                    db.execute('UPDATE entries SET html = ? WHERE id = ?', (pack(html), entry))
                    keys = [key for key, in db.execute('SELECT key FROM result_entries WHERE entry_id = ?', (entry,))]
                    for name in added:
                        data = (Path(folder) / name).read_bytes()
                        digest = hashlib.sha256(data).hexdigest()
                        db.execute('INSERT INTO assets VALUES(?,?) ON CONFLICT(digest) DO NOTHING', (digest, data))
                        db.execute("INSERT OR REPLACE INTO entry_media VALUES(?,?,'audio',?)", (entry, name, digest))
                        db.executemany("INSERT OR REPLACE INTO result_media VALUES(?,?,'audio',?)",
                                       [(key, name, digest) for key in keys])
                    for name in dropped:
                        if name in html:
                            continue
                        # Kept under its name before its last link goes, so it can always be taken back.
                        db.execute('INSERT OR IGNORE INTO sound_files(filename, digest) '
                                   'SELECT filename, digest FROM entry_media WHERE entry_id = ? AND filename = ?',
                                   (entry, name))
                        db.execute('DELETE FROM entry_media WHERE entry_id = ? AND filename = ?', (entry, name))
                        for key in keys:  # Unless the word's own recording or another entry of the result plays it.
                            content, sound = db.execute('SELECT content, sound FROM results WHERE key = ?',
                                                        (key,)).fetchone()
                            if name not in sound and name not in (self._expand(db, content) or name):
                                db.execute("DELETE FROM result_media WHERE key = ? AND filename = ? "
                                           "AND kind = 'audio'", (key, name))
        finally:
            db.close()
        return changed

    def form_index(self):
        """[inflected form, base word, variant] for every indexed form that is not the base word itself."""
        if not self.path.is_file():
            return []
        db = self.connect()
        try:
            return [list(row) for row in db.execute(
                'SELECT DISTINCT f.form, e.headword, e.variant FROM entry_forms f JOIN entries e ON e.id = f.entry_id '
                'WHERE f.form != e.headword_key ORDER BY f.form, e.headword, e.variant')]
        finally:
            db.close()

    def create(self):
        """Make an empty database at this path (in the current layout); refuses to overwrite a file."""
        if self.path.exists():
            raise FileExistsError(f'{self.path.name} already exists')
        db = self.connect()
        try:
            db.execute(f'PRAGMA user_version = {self.STORE_VERSION}')
        finally:
            db.close()
