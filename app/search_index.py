"""Full-text search over everything saved in the dictionary databases (since 5.21.0).

One SQLite FTS5 index inside each database finds a word or phrase wherever a saved entry has it: as a
headword, in a meaning (so Persian or English finds the Norwegian word: کتاب -> bok), in a compound or
idiom (bokorm in bok, kom igjen! in komme) or in an example. The index is only derived data:

- search_docs   FTS5 rows: text (the word, phrase or example) and meaning (its translation) are searched;
                head (the entry's headword) and kind are stored with them. rowid = doc id * ROWS + row.
- search_refs   one row per indexed result or Lexin entry: 'r:<results.key>' or 'e:<entries.id>'.
- search_queue  results and entries to (re)index; filled by triggers on results and entries, so a saved
                result is queued even by a program that does not know the index (an older version).
- search_info   the index rule version.

Nothing in results, entries or assets is changed. drop() removes the index, its triggers and queue again.
"""

import json
import re
import shutil
import sqlite3
import unicodedata
from pathlib import Path

from app.form_notes import describe_forms

INDEX_VERSION = '2'
# Index versions brought up to date by indexing again only some results: {old version: results WHERE}.
# 2 (5.21.2): the idioms, phrases, lists and other dictionaries' meanings of Cambridge and Oxford cards.
UPGRADES = {'1': "source IN ('cambridge', 'oxford')"}
ROWS = 4096  # Rows one document may have; its rowids are doc id * ROWS ... + ROWS - 1.
KINDS = ('main', 'meaning', 'phrase', 'example')  # A 'main' row is a headword with its main meaning.
SECTIONS = ('head', 'main', 'meaning', 'phrase', 'example')  # Shown in this order.
LEXIN_SECTIONS = {'forklaring': 'meaning', 'tilleggsforklaring': 'meaning', 'sammensetning': 'phrase',
                  'uttrykk': 'phrase', 'eksempel': 'example'}  # Lexin's section names; others are not indexed.
LEXIN_LANGUAGES = {'english': 'en', 'persian': 'fa', 'ukrainian': 'uk'}
NORWEGIAN = ('nb', 'nn')
MARK_START, MARK_END = '\x02', '\x03'  # Around a match in a returned text.
try:
    import lxml  # noqa: F401  A little faster than Python's own parser; both give the same rows.
    PARSER = 'lxml'
except ImportError:
    PARSER = 'html.parser'

SCHEMA = f'''
CREATE VIRTUAL TABLE IF NOT EXISTS search_docs USING fts5(
    text, meaning, head UNINDEXED, kind UNINDEXED, tokenize = 'unicode61 remove_diacritics 0');
CREATE TABLE IF NOT EXISTS search_refs (
    id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, source TEXT NOT NULL, language TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS search_queue (ref TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS search_info (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS search_results_insert AFTER INSERT ON results
    BEGIN INSERT OR IGNORE INTO search_queue VALUES ('r:' || NEW.key); END;
CREATE TRIGGER IF NOT EXISTS search_results_update AFTER UPDATE OF content ON results
    BEGIN INSERT OR IGNORE INTO search_queue VALUES ('r:' || NEW.key); END;
CREATE TRIGGER IF NOT EXISTS search_results_delete AFTER DELETE ON results
    BEGIN INSERT OR IGNORE INTO search_queue VALUES ('r:' || OLD.key); END;
CREATE TRIGGER IF NOT EXISTS search_entries_insert AFTER INSERT ON entries
    BEGIN INSERT OR IGNORE INTO search_queue VALUES ('e:' || NEW.id); END;
CREATE TRIGGER IF NOT EXISTS search_entries_update AFTER UPDATE OF html ON entries
    BEGIN INSERT OR IGNORE INTO search_queue VALUES ('e:' || NEW.id); END;
CREATE TRIGGER IF NOT EXISTS search_entries_delete AFTER DELETE ON entries
    BEGIN INSERT OR IGNORE INTO search_queue VALUES ('e:' || OLD.id); END;
'''
TRIGGERS = ('search_results_insert', 'search_results_update', 'search_results_delete',
            'search_entries_insert', 'search_entries_update', 'search_entries_delete')


# ------------------------------------------------------------------------------------------- text
PERSIAN_LETTERS = str.maketrans({'ي': 'ی', 'ى': 'ی', 'ك': 'ک', 'ۀ': 'ه', '‌': ' ', '‍': '',
                                 '‎': '', '‏': '', 'ـ': '', '\xa0': ' '})
ARABIC_MARKS = re.compile('[ً-ٰٟ]')  # Short vowels, tanvin, small hamza above (هٔ -> ه).
WORD = re.compile(r'\w+', re.UNICODE)


def normalize(text):
    """The text as indexed and searched: one Persian ye and kaf, no short-vowel marks or tatweel, half-space
    as a space, هء as ه, runs of whitespace as one space. Case is left to the index (it ignores it)."""
    text = unicodedata.normalize('NFC', str(text or '')).translate(PERSIAN_LETTERS)
    text = ARABIC_MARKS.sub('', text).replace('هء', 'ه')
    return re.sub(r'\s+', ' ', text).strip()


def words(text):
    return WORD.findall(normalize(text).lower())


def has_persian(text):
    return bool(re.search('[؀-ۿ]', str(text or '')))


def _text(node, separator=' '):
    return normalize(node.get_text(separator)) if node is not None else ''


# ------------------------------------------------------------------------------------- extraction
def lexin_rows(html):
    """[(kind, text, meaning)] of a saved Lexin entry: the headword with its main translation ('main'),
    explanations ('meaning'), compounds and idioms ('phrase') and examples, each Norwegian line with the
    translation that follows it."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, PARSER)
    rows, section, pending = [], None, None

    def flush():
        nonlocal pending
        if pending and pending[1]:
            rows.append(tuple(pending))
        pending = None

    for item in soup.select('ul.search-table > li'):
        label = item.select_one('dt .reg-text, dt .nor-text-new')
        if label is not None:
            name = label.get_text(strip=True)
            section = 'head' if name == 'oppslagsord' else LEXIN_SECTIONS.get(name)
        dd = item.find('dd')
        if dd is None or section is None:
            continue
        language = dd.get('lang') or ''
        if language in NORWEGIAN:
            flush()
            if section == 'head':
                grunnform = dd.select_one('.grunnform')
                pending = ['main', _text(grunnform if grunnform is not None else dd, ''), '']
            else:
                pending = [section, _text(dd, ''), '']  # '' joins compounds split by Lexin's | (barne|bok).
        elif language and pending is not None and not pending[2]:
            pending[2] = _text(dd)
    flush()
    return rows


def card_rows(content, word=''):
    """[(kind, text, meaning)] of a saved card in the dictionary card design (Fastdic, Oxford and others):
    the headword with the first meaning of each part of speech ('main'), the other meanings, English
    meanings with synonyms, collocations, phrasal verbs and idioms ('phrase') and examples. Older card
    designs give their definitions and examples."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(content, PARSER)
    rows = []
    head = soup.select_one('.dict-hw')
    headword = _text(head) or normalize(word)  # Older designs show no headword: the saved word.
    if soup.select_one('.dict-v2') is not None:
        def sense_rows(sense, first):
            phrase = sense.select_one('.dict-cam-phrase')  # An idiom or phrase before its meaning (Cambridge, Oxford).
            if phrase is not None:
                phrase.extract()
            definition = _text(sense.select_one('.dict-def'))
            if phrase is not None and (_text(phrase) or definition):
                rows.append(('phrase', _text(phrase), definition))
            elif definition:
                rows.append(('main' if first else 'meaning', headword if first else '', definition))
            for example in sense.select('.dict-ex'):
                rows.append(('example', _text(example.select_one('.dict-ex-en')) or _text(example),
                             _text(example.select_one('.dict-ex-fa'))))
            return phrase is None and bool(definition)

        for group in soup.select('.dict-group'):
            first = True  # The first meaning of each part of speech is its main meaning.
            for sense in group.select('.dict-sense'):
                if sense.find_parent(class_='dict-extra') is None and sense_rows(sense, first):
                    first = False
        for sense in soup.select('.dict-extra .dict-sense'):  # Idioms; other dictionaries' meanings (Cambridge).
            sense_rows(sense, False)
        for chip in soup.select('.dict-extra .dict-chips > .dict-chip'):  # Lists of idioms, phrasal verbs ...
            if chip.find_parent(class_=['dict-syn-row', 'dict-fam-row']) is None and _text(chip):
                rows.append(('phrase', _text(chip), ''))
        for row in soup.select('.dict-syn-row'):
            chips = ', '.join(_text(chip) for chip in row.select('.dict-chip'))
            definition = _text(row.select_one('.dict-syn-def'))
            if definition or chips:
                rows.append(('meaning', '', '; '.join(part for part in (definition, chips) if part)))
        for phrase in soup.select('.dict-phrase'):
            rows.append(('phrase', _text(phrase.select_one('.dict-phrase-en')), _text(phrase.select_one('.dict-phrase-fa'))))
    else:  # Older designs: one .definition-group per meaning (with its part of speech), examples each
        # followed by their translation (.example.translation); or plain paragraphs.
        groups = soup.select('.definition-group') or [soup]
        last_part = None
        for number, group in enumerate(groups):
            part = _text(group.select_one('.part-of-speech')).split(' ')[0]
            first = number == 0 or (part and part != last_part)  # The first meaning of each part of speech.
            last_part = part
            selector = ':scope > p' if group is not soup else '.dc-sense, .source-content > p'
            for definition in group.select(selector):
                rows.append(('main' if first else 'meaning', headword if first else '', _text(definition)))
                first = False
            for example in group.select('.example'):
                if 'translation' in (example.get('class') or []):
                    if rows and rows[-1][0] == 'example' and not rows[-1][2]:
                        rows[-1] = ('example', rows[-1][1], _text(example))
                    continue
                rows.append(('example', _text(example), ''))
    if headword and not any(kind == 'main' for kind, _, _ in rows):
        rows.insert(0, ('main', headword, ''))
    return [(kind, text, meaning) for kind, text, meaning in rows if text or meaning]


# ----------------------------------------------------------------------------------------- schema
def has_index(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'search_queue'").fetchone() is not None


def create(db):
    """Create the index tables and triggers and queue everything saved (a no-op when they exist). The
    triggers are created again if something removed them."""
    fresh = not has_index(db)
    with db:
        db.executescript(SCHEMA)
        row = db.execute("SELECT value FROM search_info WHERE name = 'version'").fetchone()
        if not fresh and row and row[0] != INDEX_VERSION and row[0] in UPGRADES:
            db.execute("INSERT OR IGNORE INTO search_queue SELECT 'r:' || key FROM results "
                       f"WHERE content != '' AND {UPGRADES[row[0]]}")  # Only what that version indexed differently.
            db.execute("INSERT OR REPLACE INTO search_info VALUES ('version', ?)", (INDEX_VERSION,))
        elif fresh or not row or row[0] != INDEX_VERSION:
            db.execute('DELETE FROM search_docs')
            db.execute('DELETE FROM search_refs')
            db.execute("INSERT OR IGNORE INTO search_queue SELECT 'r:' || key FROM results "
                       "WHERE source != 'lexin' AND content != ''")
            db.execute("INSERT OR IGNORE INTO search_queue SELECT 'e:' || id FROM entries")
            db.execute("INSERT OR REPLACE INTO search_info VALUES ('version', ?)", (INDEX_VERSION,))
    return fresh


def upgrade(db):
    """Bring an index made by an earlier version up to date (create): only what that version indexed
    differently is queued again (UPGRADES), an unknown version is indexed again in full. Reads only when
    the index is current. True when it queued."""
    if not has_index(db):
        return False
    row = db.execute("SELECT value FROM search_info WHERE name = 'version'").fetchone()
    if row and row[0] == INDEX_VERSION:
        return False
    create(db)
    return True


def drop(db):
    """Remove the index, its triggers and queue; the saved results are not touched."""
    with db:
        for trigger in TRIGGERS:
            db.execute(f'DROP TRIGGER IF EXISTS {trigger}')
        for table in ('search_docs', 'search_refs', 'search_queue', 'search_info'):
            db.execute(f'DROP TABLE IF EXISTS {table}')


def queued(db):
    return db.execute('SELECT COUNT(*) FROM search_queue').fetchone()[0] if has_index(db) else 0


def _document(db, ref):
    """(source, language, rows) for a result or entry as saved now, or None when it is gone."""
    from app.dictionary_cache import unpack
    kind, _, ident = ref.partition(':')
    if kind == 'e':
        row = db.execute('SELECT source, variant, html FROM entries WHERE id = ?', (ident,)).fetchone()
        if not row:
            return None
        source, variant, html = row
        translation = variant.partition('-')[2] or 'english'
        return source, LEXIN_LANGUAGES.get(translation, translation), lexin_rows(unpack(html))
    row = db.execute('SELECT source, content, word FROM results WHERE key = ?', (ident,)).fetchone()
    if not row or row[0] == 'lexin' or not row[1]:
        return None
    source, content, word = row
    documents = db.execute('SELECT documents FROM results WHERE key = ?', (ident,)).fetchone()[0]
    content = restyled(source, ident, content, documents)  # Today's design, not saved here.
    return source, 'fa' if source in ('fastdic', 'faraazin', 'b_amooz') else '', card_rows(content, word)


def _write(db, ref, document):
    old = db.execute('SELECT id FROM search_refs WHERE ref = ?', (ref,)).fetchone()
    if old:
        db.execute('DELETE FROM search_docs WHERE rowid BETWEEN ? AND ?', (old[0] * ROWS, old[0] * ROWS + ROWS - 1))
    if document is None or not document[2]:
        db.execute('DELETE FROM search_refs WHERE ref = ?', (ref,))
        return
    source, language, rows = document
    if old:
        doc = old[0]
        db.execute('UPDATE search_refs SET source = ?, language = ? WHERE id = ?', (source, language, doc))
    else:
        doc = db.execute('INSERT INTO search_refs (ref, source, language) VALUES (?, ?, ?)', (ref, source, language)).lastrowid
    head = next((text for kind, text, _ in rows if kind == 'main' and text), '')
    db.executemany('INSERT INTO search_docs (rowid, text, meaning, head, kind) VALUES (?, ?, ?, ?, ?)',
                   [(doc * ROWS + number, text, meaning, head, kind)
                    for number, (kind, text, meaning) in enumerate(rows[:ROWS])])


def update(db, limit=None, refs=None, batch=1):
    """Index what the queue holds (at most limit documents, or only refs when given); returns how many are
    left. batch documents are written in one transaction: 1 (the default) keeps each one short, so a run
    saving into the same file waits only briefly; the command line build uses more, which is faster."""
    if not has_index(db):
        return 0
    if refs is None:
        refs = [ref for ref, in db.execute('SELECT ref FROM search_queue' + (f' LIMIT {int(limit)}' if limit else ''))]
    else:
        refs = [ref for ref in dict.fromkeys(refs)
                if db.execute('SELECT 1 FROM search_queue WHERE ref = ?', (ref,)).fetchone()]
    for start in range(0, len(refs), max(1, batch)):
        documents = []
        for ref in refs[start:start + max(1, batch)]:
            try:
                documents.append((ref, _document(db, ref)))
            except Exception:
                documents.append((ref, None))  # A page that cannot be read is left out, not retried forever.
        with db:
            for ref, document in documents:
                _write(db, ref, document)
                db.execute('DELETE FROM search_queue WHERE ref = ?', (ref,))
    return queued(db)


# ------------------------------------------------------------------------------------------ files
def databases(current):
    """The database in use (current: its path) and the other databases in its folder, not *.before-*
    backups: the one in use first, then by name. Template.sqlite3 and other copies are included."""
    current = Path(current).resolve()
    found = [p.resolve() for p in sorted(current.parent.glob('*.sqlite3')) if '.before-' not in p.name]         if current.parent.is_dir() else []
    return ([current] if current.is_file() else []) + [p for p in found if p != current]


def backup_path(path):
    path = Path(path)
    return path.with_name(f'{path.stem}.before-search-index{path.suffix}')


def back_up(path, target=None):
    """Copy the database (before its index is first built, unless target names another copy) with SQLite's
    backup, safe while others write. Returns the copy's path, or None when one is there already."""
    target = Path(target) if target else backup_path(path)
    if target.exists():
        return None
    if shutil.disk_usage(Path(path).parent).free < Path(path).stat().st_size * 1.2:
        raise OSError(f'Not enough free disk space to back up {Path(path).name}')
    partial = target.with_name(target.name + '.partial')
    partial.unlink(missing_ok=True)
    source = sqlite3.connect(Path(path), timeout=30)
    copy = sqlite3.connect(partial)
    try:
        source.backup(copy)  # In one step: a run writing meanwhile would restart a copy made in parts.
    finally:
        copy.close()
        source.close()
    partial.replace(target)
    return target


def connect(path):
    db = sqlite3.connect(Path(path), timeout=30)
    return db


def build(path, log=lambda text: print(text, flush=True), backup=True):
    """Back the database up (once), create its index and index everything queued. Returns the count."""
    path = Path(path)
    db = connect(path)
    try:
        if backup and not has_index(db) and not backup_path(path).exists():
            log(f'Backing up {path.name} to {backup_path(path).name} ...')
            back_up(path)
        create(db)
        total = left = queued(db)
        while left:
            left = update(db, limit=500, batch=50)
            log(f'  {path.name}: {total - left}/{total}')
        return total
    finally:
        db.close()


# ----------------------------------------------------------------------------------------- search
def _phrase(tokens, prefix=False):
    return '"' + ' '.join(tokens) + '"' + ('*' if prefix else '')


def word_forms(db, token):
    """The other forms of a word saved in this database: komme -> kom, kommer, kommet ... (Lexin's inflection
    index and the forms Fastdic and Oxford pages list)."""
    forms = set()
    try:  # Both lookups use an index (entry_forms' key and entry_forms_entry); entries is not read.
        ids = [i for i, in db.execute('SELECT entry_id FROM entry_forms WHERE form = ? LIMIT 5', (token,))]
        for entry in ids:
            forms.update(f for f, in db.execute('SELECT form FROM entry_forms WHERE entry_id = ? LIMIT 40', (entry,)))
    except sqlite3.Error:
        pass
    try:
        keys = [k for k, in db.execute('SELECT key FROM source_forms WHERE form = ? LIMIT 10', (token,))]
        for key in keys[:5]:
            forms.update(f for f, in db.execute('SELECT form FROM source_forms WHERE key = ? LIMIT 40', (key,)))
    except sqlite3.Error:
        pass
    found = set()
    for form in forms:
        found.update(w for w in words(form) if w)  # "en bok" -> bok; one-word forms only below.
    return sorted(f for f in found if f != token and ' ' not in f and len(words(f)) == 1)[:8]


def _queries(db, tokens):
    """[(match quality, FTS query)]: the exact word or phrase, the phrase with other forms of its words,
    a single word as the start of longer words (bok -> bokorm), and all the words anywhere in one row."""
    queries = [('exact', _phrase(tokens))]
    if len(tokens) > 1:
        options = [[token] + word_forms(db, token) for token in tokens]
        combos = [[]]
        for choice in options:
            combos = [combo + [form] for combo in combos for form in choice][:30]
        others = [_phrase(c) for c in combos if c != tokens]
        if others:
            queries.append(('form', ' OR '.join(others)))
        queries.append(('near', ' AND '.join(f'"{t}"' for t in tokens)))
    elif len(tokens[0]) >= 3:
        queries.append(('prefix', _phrase(tokens, prefix=True)))
    return queries


def _closeness(field, tokens):
    """How closely a matched text is the searched words: 0 the whole text (newspaper: روزنامه), 1 one item of
    a list in it (book: کتاب، دفتر), 2 the start of the text or an item, 3 elsewhere."""
    text = ' '.join(words(field))
    wanted = ' '.join(tokens)
    if text == wanted:
        return 0
    items = [' '.join(words(item)) for item in re.split(r'[،,;؛/()]', normalize(field))]
    if wanted in items:
        return 1
    if text.startswith(wanted) or any(item.startswith(wanted) for item in items):
        return 2
    return 3


def search_database(path, query, limit=50, scan=4000, sources=None):
    """Hits in one database: {section: [row]}, {section: count}. A row: {ref, source, language, head, text,
    meaning, match, closeness, size}, text and meaning with MARK_START / MARK_END around the matched words.
    sources: only these [(source, language or None)], e.g. [('lexin', 'en')]; None for every dictionary."""
    tokens = words(query)
    sections, counts = {s: [] for s in SECTIONS}, {s: 0 for s in SECTIONS}
    if not tokens or not Path(path).is_file() or sources == []:
        return sections, counts
    where, values = '', []
    if sources:
        where = ' AND (' + ' OR '.join('(r.source = ?' + (' AND r.language = ?)' if language else ')')
                                      for _, language in sources) + ')'
        values = [value for source, language in sources for value in ((source, language) if language else (source,))]
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
    try:
        if not has_index(db):
            return sections, counts
        seen = set()
        for quality, expression in _queries(db, tokens):
            rows = db.execute(
                'SELECT d.rowid, d.kind, d.head, highlight(search_docs, 0, ?, ?), highlight(search_docs, 1, ?, ?), '
                'r.ref, r.source, r.language FROM search_docs d JOIN search_refs r ON r.id = d.rowid / ? '
                'WHERE search_docs MATCH ?' + where + ' ORDER BY rank LIMIT ?',
                (MARK_START, MARK_END, MARK_START, MARK_END, ROWS, expression, *values, scan)).fetchall()
            for rowid, kind, head, text, meaning, ref, source, language in rows:
                if rowid in seen:
                    continue
                seen.add(rowid)
                section = 'head' if kind == 'main' and MARK_START in text else kind
                counts[section] += 1
                if len(sections[section]) < scan:
                    field = text if MARK_START in text else meaning
                    sections[section].append({'ref': ref, 'source': source, 'language': language, 'head': head,
                                              'text': text, 'meaning': meaning, 'match': quality,
                                              'closeness': _closeness(_plain(field), tokens), 'size': len(field)})
    finally:
        db.close()
    for section in SECTIONS:  # The best rows first (see search), then only limit of them are kept.
        sections[section] = sorted(sections[section], key=_order)[:limit]
    return sections, counts


MATCH_ORDER = {'exact': 0, 'form': 1, 'prefix': 2, 'near': 3}


def _plain(text):
    return text.replace(MARK_START, '').replace(MARK_END, '')


def _order(row):
    """Rows the closest to the searched words first: the exact words before other forms, words beginning
    with them and words apart; then a text that is just those words (روزنامه: newspaper) before one that has
    them in a list, at its start or elsewhere; then shorter texts first. Python's sort keeps the index's own
    order (bm25) for rows equal in all of these."""
    return MATCH_ORDER[row['match']], row['closeness'], row['size']


def search(paths, query, limit=50, sources=None):
    """Search every database in paths (the configured one first). Rows the same in several databases
    (a copy such as Template) are shown once. sources: see search_database. Returns {'sections': [{'id',
    'total', 'rows'}]}; each row also has 'db', the database's file name without extension."""
    merged, totals, seen = {s: [] for s in SECTIONS}, {s: 0 for s in SECTIONS}, set()
    for path in paths:
        sections, counts = search_database(path, query, limit, sources=sources)
        for section in SECTIONS:
            for row in sections[section]:
                key = (row['source'], row['language'], _plain(row['head']).lower(), _plain(row['text']).lower(),
                       _plain(row['meaning']).lower())
                if key in seen:
                    counts[section] -= 1
                    continue
                seen.add(key)
                merged[section].append(dict(row, db=Path(path).stem))
            totals[section] += max(0, counts[section])
    result = []
    for section in SECTIONS:
        rows = sorted(merged[section], key=_order)[:limit]
        if rows:
            result.append({'id': section, 'total': max(totals[section], len(rows)), 'rows': rows})
    return {'query': query, 'persian': has_persian(query), 'sections': result}


def card(path, ref):
    """The saved card of a search hit: {'html', 'word', 'audio', 'source', 'translation'}, or None."""
    from app.dictionary_cache import unpack
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
    try:
        kind, _, ident = str(ref).partition(':')
        if kind == 'e':
            row = db.execute('SELECT source, variant, headword, html FROM entries WHERE id = ?', (ident,)).fetchone()
            if not row:
                return None
            source, variant, headword, html = row
            sound = db.execute("SELECT r.sound FROM result_entries x JOIN results r ON r.key = x.key "
                               "WHERE x.entry_id = ? AND r.sound != '' LIMIT 1", (ident,)).fetchone()
            translation = variant.partition('-')[2] or 'english'
            return {'html': unpack(html), 'word': headword, 'audio': sound[0][7:-1] if sound else '',
                    'source': source, 'translation': translation}
        if kind == 'r':
            row = db.execute('SELECT source, word, content, sound, documents FROM results WHERE key = ?', (ident,)).fetchone()
            if not row or not row[2]:
                return None
            source, word, content, sound, documents = row
            content = restyled(source, ident, content, documents)
            return {'html': content, 'word': word, 'audio': sound[7:-1] if sound else '', 'source': source, 'translation': ''}
        return None
    finally:
        db.close()


def restyled(source, key, content, documents):
    """A saved card in today's design, rebuilt from the pages saved with it (documents: the column's JSON
    text or the list), without saving it; the card as saved when it cannot be rebuilt."""
    try:
        from app.sources import restyle_card
        pages = json.loads(documents) if isinstance(documents, str) else documents
        return restyle_card(source, key, content, pages) or content
    except Exception:
        return content


# Headword recordings are named by audio_filename(word, provider, language); the first found is played.
SOUND_PROVIDERS = ('lexin', 'fastdic_{accent}', 'fastdic_us', 'fastdic_uk', 'oxford_{accent}', 'oxford_us', 'oxford_uk',
                   'cambridge_{accent}', 'cambridge_us', 'cambridge_uk', 'google_tts', 'google')
SOUND_LANGUAGES = ('no', 'en', 'nb', 'nn')


def find_sound(audio_dir, word, accent='us', kept=None):
    """The file name of a recording of word saved in audio_dir (a database's audio folder), or kept in the
    database (kept(name) is true), or ''. Only names are tried, the folder is not listed."""
    from app.lexin_scraper import audio_filename
    if not audio_dir or not word:
        return ''
    folder = Path(audio_dir)
    for spoken in dict.fromkeys((word, word.lower())):
        for provider in dict.fromkeys(p.format(accent=accent) for p in SOUND_PROVIDERS):
            for language in SOUND_LANGUAGES:
                name = audio_filename(spoken, provider, language)
                if (folder / name).is_file() or (kept is not None and kept(name)):
                    return name
    return ''


def _with_play_buttons(source, html, documents, audio_dir, archive_dir, word=''):
    """A saved Oxford, Cambridge or Fastdic card with its UK / US play buttons, from the recordings the database
    archived (nothing is downloaded)."""
    try:
        from app.dictionary_audio import add_play_buttons
        pages = json.loads(documents) if isinstance(documents, str) else documents
        return add_play_buttons(source, html, pages, audio_dir, archive_dir, word=word)
    except Exception:
        return html


def _wants(wanted, source, translation=''):
    return wanted is None or (source, None) in wanted or (source, translation) in wanted


def dictionaries(path):
    """The dictionaries saved in a database: [(source, translation)], Lexin once per translation language
    ('english', 'persian' ...) and '' for the others. Read-only and quick (no saved page is read)."""
    try:
        db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
    except sqlite3.Error:
        return []
    try:
        found = [(source, '') for source, in db.execute('SELECT DISTINCT source FROM results') if source != 'lexin']
        try:
            variants = {v for v, in db.execute('SELECT DISTINCT variant FROM entries')}
        except sqlite3.Error:
            variants = set()
        found += sorted({('lexin', v.partition('-')[2] or 'english') for v in variants})
        return found
    except sqlite3.Error:
        return []
    finally:
        db.close()


def saved_cards(path, word, wanted=None, audio_dir=None):
    """The cards one database has saved for a word, without looking anything up: [{'source', 'translation',
    'html', 'sound'}]. Lexin: the saved entries of the word and of the words it is a form of (one card per
    translation language). Other dictionaries: the saved result whose headword is the word (found through
    the search index), or else the results whose page lists it as a form (ran -> run). wanted: None for
    every dictionary, or {(source, translation or None)}. audio_dir: where the entries' table sounds are put."""
    from app.dictionary_cache import DictionaryCache, normalize_headword
    path = Path(path)
    tokens = words(word)
    if not tokens or not path.is_file():
        return []
    found = []
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
    try:
        keys = {}
        if has_index(db):
            for ref, source, head in db.execute(
                    "SELECT r.ref, r.source, d.head FROM search_docs d JOIN search_refs r ON r.id = d.rowid / ? "
                    "WHERE search_docs MATCH ? AND d.kind = 'main' LIMIT 300", (ROWS, 'text : ' + _phrase(tokens))):
                if ref.startswith('r:') and words(head) == tokens and _wants(wanted, source):
                    keys.setdefault(source, []).append(ref[2:])
        try:
            for source, key in db.execute('SELECT source, key FROM source_forms WHERE form = ? LIMIT 20', (' '.join(tokens),)):
                if source not in keys and _wants(wanted, source):
                    keys.setdefault('~' + source, []).append(key)  # A form: only when the word has no page itself.
        except sqlite3.Error:
            pass
        for group, refs in keys.items():
            source, form = group.lstrip('~'), group.startswith('~')
            rows = db.execute(f'SELECT key, word, content, sound, documents, saved_at FROM results WHERE key IN '
                              f'({",".join("?" * len(refs))}) AND content != "" ORDER BY saved_at DESC'.replace('""', "''"), refs).fetchall()
            seen = set()
            for key, saved_word, content, sound, documents, saved_at in rows:
                if saved_word.lower() in seen or (not form and seen):
                    continue  # One card per word: the newest version.
                seen.add(saved_word.lower())
                html = restyled(source, key, content, documents)
                if source in ('oxford', 'cambridge', 'fastdic') and audio_dir is not None:
                    store = DictionaryCache(path)
                    html = _with_play_buttons(source, html, documents, audio_dir,
                                              lambda name: store.archived(name) or store.stored_sound(name), saved_word)
                found.append({'source': source, 'translation': '', 'html': describe_forms(html),
                              'sound': sound[7:-1] if sound else '', 'saved_at': saved_at or ''})
                if len(seen) >= 3:
                    break
        variants = [v for v, in db.execute('SELECT DISTINCT variant FROM entries')]
        sound = db.execute("SELECT r.sound FROM entries e JOIN result_entries x ON x.entry_id = e.id "
                           "JOIN results r ON r.key = x.key WHERE e.headword_key = ? AND r.sound != '' LIMIT 1",
                           (normalize_headword(word),)).fetchone()
    finally:
        db.close()
    store = DictionaryCache(path)
    for variant in sorted(variants, key=lambda v: (v.count('-'), v)):  # English (no suffix) first.
        translation = variant.partition('-')[2] or 'english'
        if not _wants(wanted, 'lexin', translation):
            continue
        html = store.offline_answer(word, variant, audio_dir=audio_dir)
        if html:
            found.append({'source': 'lexin', 'translation': translation, 'html': describe_forms(html),
                          'sound': sound[0][7:-1] if sound else '', 'saved_at': ''})
    return found


def status(paths):
    """[{'db', 'ready', 'queued'}] for each database: ready when it has an index (even while new results
    wait in the queue)."""
    found = []
    for path in paths:
        try:
            db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
            try:
                ready = has_index(db)
                found.append({'db': Path(path).stem, 'ready': ready, 'queued': queued(db) if ready else 0})
            finally:
                db.close()
        except sqlite3.Error:
            found.append({'db': Path(path).stem, 'ready': False, 'queued': 0})
    return found


def json_dumps(value):
    return json.dumps(value, ensure_ascii=False)
