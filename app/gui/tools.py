"""Settings GUI helpers: settings backup, the input template, word lists and dictionary lookups."""
import os
import csv
from datetime import datetime
import io
from pathlib import Path
import tomllib

from app.app_config import ConfigError, load_config
from app.gui import config_doc

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
TEMPLATE_HEADERS = ['Word', 'Type', 'Tag', 'Answer', 'Meaning']
CARD_TYPES = ['normal', 'type', 'listen', 'sentence', 'gap', 'reverse', 'direct']


# Settings ------------------------------------------------------------------
def export_settings(config_path):
    """config.toml as it is on disk, comments included."""
    return Path(config_path).read_bytes()


# Settings that belong to this computer: kept when the imported file's path does not exist here.
LOCAL_PATHS = (('input', 'file'), ('dictionary_cache', 'path'), ('media', 'anki_directory'))
# IDs Anki knows the notes by: changing one makes Anki import every note as new, so they are kept.
FIXED_IDS = (('anki', 'model_id'), ('practice', 'model_id_base'))
# Sections kept from this computer when the imported file has none (made by a version without them).
LOCAL_SECTIONS = ('monitor',)


def _value(data, path):
    for key in path:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def merge_imported_settings(current_text, text, folder):
    """The imported settings (text) merged with the current ones. The file says which deck is in use; the saved
    decks of this computer all stay, with their names and order, and the file's other decks come after them. Local paths that do not exist on this computer, the
    worker proxies when the file has none, and the Anki model IDs keep this computer's values.
    Returns (merged text, {'decks': names of the file's decks new here, 'kept': dotted settings kept, 'ids': IDs that differed})."""
    try:
        current = tomllib.loads(current_text)
    except tomllib.TOMLDecodeError:
        return text, {'decks': [], 'kept': [], 'ids': []}  # A broken file here: nothing to keep.
    imported = tomllib.loads(text)
    folder = Path(folder)
    changes, kept, ids = [], [], []

    def keep(path):
        value = _value(current, path)
        if value is not None and _value(imported, path) is not None and value != _value(imported, path):
            changes.append({'path': list(path), 'value': value})
            return True
        return False

    def exists(value):
        return isinstance(value, str) and value.strip() and (folder / value).exists()

    for path in LOCAL_PATHS:
        if exists(_value(current, path)) and not exists(_value(imported, path)) and keep(path):
            kept.append('.'.join(path))
    if not _value(imported, ('runtime', 'worker_proxies')) and keep(('runtime', 'worker_proxies')):
        kept.append('runtime.worker_proxies')
    for path in FIXED_IDS:
        if keep(path):
            ids.append('.'.join(path))
    def saved(data):
        """[[name, ID]] of the saved decks and the one in use, each ID once."""
        found = list((_value(data, ('anki', 'saved_decks')) or {}).items())
        found.append((_value(data, ('anki', 'deck_name')), _value(data, ('anki', 'deck_id'))))
        decks = []
        for name, deck in found:
            if isinstance(name, str) and name.strip() and type(deck) is int and deck >= 1 and all(deck != d for _, d in decks):
                decks.append([name, deck])
        return decks

    ours = saved(current)
    decks, added = [], []
    for name, deck in [*ours, *saved(imported)]:
        if any(deck == d for _, d in decks):
            continue  # Here already (by deck ID, whatever its name in the file).
        names, label, number = {n for n, _ in decks}, name, 2
        while label in names:  # Another deck here has this name.
            label, number = f'{name.strip()} ({number})', number + 1
        decks.append([label, deck])
        if [name, deck] not in ours:
            added.append(label)
    used = _value(imported, ('anki', 'deck_id'))
    label = next((name for name, deck in decks if deck == used), None)
    if label is not None and label != _value(imported, ('anki', 'deck_name')):
        changes.append({'path': ['anki', 'deck_name'], 'value': label})  # The deck in use, by its name here.
    # How a deck's notes are built stays as it is here; only decks new to this computer follow the file.
    known = {deck for _, deck in ours}
    here, there = (_value(data, ('anki', 'compact_decks')) or [] for data in (current, imported))
    compact = [deck for deck in there if deck not in known] + [deck for deck in here if deck in known]
    if sorted(compact) != sorted(there):
        changes.append({'path': ['anki', 'compact_decks'], 'value': compact})
    if decks != [list(item) for item in (_value(imported, ('anki', 'saved_decks')) or {}).items()]:
        changes.append({'path': list(config_doc.DECKS), 'decks': decks})
    if changes:
        text = config_doc.apply_changes(text, changes)
    for section in LOCAL_SECTIONS:  # Older files have no Telegram settings: keep this computer's.
        if isinstance(current.get(section), dict) and section not in imported:
            text = _add_section(current_text, text, section)
            kept.append(section)
    return text, {'decks': added, 'kept': kept, 'ids': ids}


def _add_section(source_text, text, section):
    """text with [section] copied from source_text, comments included."""
    import tomlkit
    source, doc = tomlkit.parse(source_text), tomlkit.parse(text)
    doc.add(tomlkit.nl())
    doc[section] = source[section]
    return tomlkit.dumps(doc)


def import_settings(config_path, text):
    """Replace config.toml with text after the same checks as Save, merged with what belongs to this
    computer (merge_imported_settings). The old file is kept as config.backup-<date-time>.toml next to it.
    Returns {'backup': that file's name, 'decks', 'kept', 'ids'}."""
    config_path = Path(config_path).resolve()
    if not isinstance(text, str) or not text.strip():
        raise ValueError('The settings file is empty')
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f'Not a valid settings file: {exc}') from exc
    current = config_path.read_bytes() if config_path.is_file() else b''
    try:
        text, merged = merge_imported_settings(current.decode('utf-8', errors='replace'), text, config_path.parent)
    except (config_doc.EditError, ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f'These settings cannot be used: {exc}') from exc
    check = config_path.with_name('.' + config_path.name + '.import-check.toml')
    try:
        check.write_bytes(text.encode('utf-8'))  # As read: line endings unchanged.
        load_config(check, check_files=False)  # Same rules as Run; relative paths resolve alike.
    except ConfigError as exc:
        raise ValueError(f'These settings cannot be used: {exc}') from exc
    finally:
        check.unlink(missing_ok=True)
    backup = config_path.with_name(f'{config_path.stem}.backup-{datetime.now():%Y-%m-%d_%H-%M-%S}{config_path.suffix}')
    backup.write_bytes(current)
    config_doc._write_atomic(config_path, text)
    return dict(merged, backup=backup.name)


# Input template --------------------------------------------------------------
def template_bytes(folder):
    """The input template: Template.xlsx when it is there, otherwise the same five columns made here."""
    shipped = Path(folder) / 'Template.xlsx'
    if shipped.is_file():
        return shipped.read_bytes()
    import openpyxl
    from openpyxl.styles import Font
    from openpyxl.worksheet.datavalidation import DataValidation
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = 'Sheet1'
    sheet.append(TEMPLATE_HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for column, width in zip('ABCDE', (28, 12, 14, 34, 34)):
        sheet.column_dimensions[column].width = width
    types = DataValidation(type='list', formula1='"' + ','.join(CARD_TYPES) + '"', allow_blank=True)
    sheet.add_data_validation(types)
    types.add('B2:B5000')
    help_sheet = book.create_sheet('Sheet2')
    for row in (['type', 'Word / Answer'], ['normal', 'A word; dictionaries fill the back (Type may stay empty)'],
                ['listen', 'Both word and answer in the destination language'],
                ['sentence', 'Word in English and answer in the destination language'],
                ['gap', 'A sentence with [...] and its missing word(s) in Answer'],
                ['reverse', 'The meaning (to read) and, in Answer, the word itself (lese), or several (rask; fort), looked up in the dictionaries'],
                ['direct', 'Only the Norwegian word (første), Answer empty: its meaning is found for the front. Or a meaning (know) and its words in Answer (å vite; å kjenne)']):
        help_sheet.append(row)
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


# Word lists ------------------------------------------------------------------
WORD_SCOPES = ('all', 'filtered', 'direct', 'bases', 'forms')


def word_list(store, scope, fmt='xlsx', query='', source=None, status=None):
    """A saved word list: every result, the current search, only words found directly, Lexin base words
    (each once, whatever languages they are saved in), or the form
    index (inflected form -> base word). Word is the first column, so the file can be used as input.
    Returns (bytes, file name, content type)."""
    if scope not in WORD_SCOPES:
        raise ValueError('Unknown word list')
    if fmt not in ('xlsx', 'csv'):
        raise ValueError('Unknown file type')
    if scope == 'forms':
        header = ['Word', 'Base word', 'Variant']
        rows = store.form_index()
    elif scope == 'bases':  # Lexin base words, each once, whatever languages they are saved in.
        header = ['Word', 'Variant', 'Lexin languages']
        rows = [[item['word'], ', '.join(sorted(item['variants'])), ', '.join(sorted(item['translations']))]
                for item in store.base_words()]
    else:
        if scope == 'all':
            query, source, status = '', None, None
        elif scope == 'direct':
            query, status = '', 'found'
        header = ['Word', 'Dictionary', 'Status', 'Base words', 'Saved']
        found = store.search(query, source, status, limit=10_000_000)['rows']
        rows = [[row['word'], row['source'],
                 'not found' if row['not_found'] else 'offline' if row['offline'] else
                 'indirect' if row['indirect'] else 'found',
                 ', '.join(row['indirect']), (row['saved_at'] or '')[:19]] for row in found]
    name = f'words_{scope}_{datetime.now():%Y-%m-%d_%H-%M-%S}.{fmt}'
    if fmt == 'csv':
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)
        return ('﻿' + stream.getvalue()).encode('utf-8'), name, 'text/csv'  # BOM: Excel reads it as UTF-8.
    import openpyxl
    from openpyxl.styles import Font
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = 'Words'
    sheet.append(header)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(row)
    sheet.column_dimensions['A'].width = 28
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue(), name, XLSX


# Dictionary page -------------------------------------------------------------
def dictionary_choices(config_path):
    """The dictionaries the Dictionary page can search: every dictionary for the source language (Lexin
    once per translation language), each marked whether it is on in the settings."""
    from app.lexin_scraper import LEXIN_TRANSLATIONS
    from app.sources import SOURCE_SPECS, lexin_translation, supported
    config = load_config(config_path, check_files=False)
    language = config.section('language')['source']
    choices = []
    for name in SOURCE_SPECS:
        if name == 'images' or not supported(name, language):
            continue
        enabled = bool(config.section('sources').get(name, {}).get('enabled'))
        if name == 'lexin':
            choices += [{'id': 'lexin:' + target, 'source': name, 'translation': target,
                         'enabled': enabled and lexin_translation(config) == target} for target in LEXIN_TRANSLATIONS]
        else:
            choices.append({'id': name, 'source': name, 'translation': '', 'enabled': enabled})
    return choices


def _one_dictionary(config, dictionary):
    """Turn config (in memory only) into one that searches just this dictionary; its source name."""
    from app.lexin_scraper import LEXIN_TRANSLATIONS
    from app.sources import SOURCE_SPECS, supported
    name, _, target = str(dictionary).partition(':')
    if name not in SOURCE_SPECS or name == 'images' or not supported(name, config.section('language')['source']):
        raise ValueError('Unknown dictionary')
    settings = config.data['sources'].setdefault(name, {'enabled': True})
    settings['enabled'] = True
    if name == 'lexin':
        if target not in LEXIN_TRANSLATIONS:
            raise ValueError('Unknown Lexin language')
        settings['translation'] = target
    return name


class LookupStopped(RuntimeError):
    """Stop was pressed on the Dictionary page; nothing more of the word was looked up."""


class _Stop(BaseException):  # Not an Exception: a dictionary's own error handling must not catch it.
    pass


def lookup_word(config_path, word, lookup_factory=None, dictionary=None, cancel=None):
    """Look a word up like a run does: saved results first, then the dictionaries (results are saved).
    When Lexin cannot be reached, the saved entries answer: the word's own and the words it is a form
    of. dictionary: 'all' / None for the enabled dictionaries, one choice id ('oxford', 'lexin:persian'), or
    'lexin:all' for Lexin in every translation language (one section each; recordings with the first only).
    cancel: a threading.Event; when it is set (Stop), the lookup ends at its next step (like Skip in a run)
    and LookupStopped is raised. What was already saved stays saved.
    Returns {'word', 'lookup' (the word without å/en/ei/et), 'audio' (file name or ''), 'suggestions',
    'sources': [{name, title, rtl, status, html, message, cached, offline}]}."""
    from app import api
    from app.lexin_scraper import LEXIN_TRANSLATIONS
    from app.sources import lexin_translation
    config = load_config(config_path, check_files=False)
    word = ' '.join(str(word).split())
    if not word or len(word) > 200:
        raise ValueError('Type a word to look up')
    every_lexin = dictionary == 'lexin:all'  # Lexin in every translation language, one section each.
    names = (None if dictionary in (None, '', 'all')
             else [_one_dictionary(config, 'lexin:english' if every_lexin else dictionary)])
    translations = list(LEXIN_TRANSLATIONS) if every_lexin else [lexin_translation(config)]
    factory = lookup_factory or api.Lookup

    def stop_check():
        if cancel is not None and cancel.is_set():
            raise _Stop

    try:
        sources, first = _look_up(factory, config, word, names, translations, every_lexin, stop_check)
    except _Stop:
        raise LookupStopped('stopped') from None
    lexins = [s for s in sources if s['name'] == 'lexin']
    return _finish_lookup(config, word, sources, first, lexins)


def _look_up(factory, config, word, names, translations, every_lexin, stop_check):
    sources, first = [], None
    with factory(config) as lookup:
        if getattr(lookup, '_context', None) is not None:
            lookup._context.skip_check = stop_check  # Called at every step of every dictionary.
        stop_check()
        for number, translation in enumerate(translations):
            if every_lexin:
                config.data['sources']['lexin']['translation'] = translation
            if number:
                lookup._context.lexin_text_only = True  # The recordings came with the first language.
            result = lookup.word(word, sources=names, audio=not number)  # The headword pronunciation, like a card's.
            first = first or result
            sources += [{'name': s.name, 'title': s.title, 'rtl': s.rtl, 'status': s.status, 'html': s.html,
                         'message': s.message, 'cached': s.cached, 'offline': False,
                         'translation': translation if s.name == 'lexin' else ''} for s in result.sources]
            stop_check()
    return sources, first


def _finish_lookup(config, word, sources, first, lexins):
    from app.form_notes import describe_forms
    from app.lexin_scraper import LEXIN_TRANSLATIONS, split_lookup
    from app.sources import lexin_store_variant
    suggestions = []
    lookup_text = split_lookup(word, config.section('language')['source'])[0]  # "å gå" -> "gå"
    if config.data.get('dictionary_cache', {}).get('enabled', True):
        from app.dictionary_cache import DictionaryCache
        store = DictionaryCache(config.resolve(config.data['dictionary_cache']['path']))
        settings = config.section('sources').get('lexin', {})
        variant = settings.get('variant', 'nynorsk' if config.section('language')['source'] == 'nn' else 'bokmal')
        for lexin in lexins:
            if lexin['status'] == 'fail':
                content = store.offline_answer(
                    lookup_text, lexin_store_variant('bokmal' if variant == 'both' else variant, lexin['translation']),
                    audio_dir=config.audio_dir())
                if content:
                    lexin.update(status='ok', html=describe_forms(content), offline=True)
        if not any(s['status'] == 'ok' for s in sources):
            suggestions = store.suggest(lookup_text)  # kjott -> kjøtt
    audio = first.audio.name if first.audio is not None and Path(first.audio).is_file() else ''
    # A word Lexin just found (not a saved result): save it in the other Lexin languages too.
    lexin = lexins[0] if len(lexins) == 1 else None
    other_lexins = ([t for t in LEXIN_TRANSLATIONS if t != lexin['translation']]
                    if lexin is not None and lexin['status'] == 'ok' and not lexin['cached'] and not lexin['offline']
                    and config.data.get('dictionary_cache', {}).get('enabled', True) else [])
    return {'word': word, 'lookup': lookup_text, 'sources': sources, 'suggestions': suggestions, 'audio': audio,
            'other_lexins': other_lexins}


def save_other_lexins(config_path, word, translations, lookup_factory=None):
    """Look word up in these Lexin languages and save it, text only (the recordings are shared).
    Saved results are reused, so a language that already has the word costs nothing. Returns
    {translation: status}."""
    from app import api
    config = load_config(config_path, check_files=False)
    if 'lexin' not in api.enabled_sources(config):
        config.data['sources'].setdefault('lexin', {})['enabled'] = True
    settings = config.data['sources']['lexin']
    statuses = {}
    with (lookup_factory or api.Lookup)(config) as lookup:
        lookup._context.lexin_text_only = True
        for translation in translations:
            settings['translation'] = translation
            statuses[translation] = lookup.word(word, sources=['lexin'], audio=False).source('lexin').status
    return statuses


AUDIO_PROVIDERS = ('fastdic', 'oxford', 'cambridge', 'lexin', 'google_tts', 'google')  # File name prefixes, longest match first below.


def audio_folder(folder):
    """Recordings in the open database's audio folder (Audio/<database name>): {'files', 'bytes',
    'path', 'providers': {'fastdic': n, 'google_tts': n, 'lexin': n, 'other': n}}. Recordings are files there,
    not part of the dictionary database."""
    info = {'files': 0, 'bytes': 0, 'path': str(folder), 'providers': {}}
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return info
    for entry in entries:
        if not entry.is_file() or not entry.name.lower().endswith('.mp3'):
            continue
        info['files'] += 1
        try:
            info['bytes'] += entry.stat().st_size
        except OSError:
            pass
        name = entry.name.lower()
        provider = next((p for p in sorted(AUDIO_PROVIDERS, key=len, reverse=True) if name.startswith(p + '_')), 'other')
        provider = 'google_tts' if provider == 'google' else provider
        info['providers'][provider] = info['providers'].get(provider, 0) + 1
    return info


SITE_URLS = {  # Home pages, one per dictionary: opened by the proxy test, linked on the Dictionaries page.
    'lexin': 'https://lexin.oslomet.no/', 'fastdic': 'https://fastdic.com/',
    'oxford': 'https://www.oxfordlearnersdictionaries.com/', 'cambridge': 'https://dictionary.cambridge.org/',
    'dict_com': 'https://www.dict.com/', 'faraazin': 'https://www.faraazin.ir/', 'b_amooz': 'https://dic.b-amooz.com/',
    'dictionary_com': 'https://www.dictionary.com/', 'thesaurus': 'https://www.thesaurus.com/',
    'google_translate': 'https://translate.google.com/', 'google_dictionary': 'https://www.google.com/',
    'bokmalsordboka': 'https://ordbokene.no/', 'nynorskordboka': 'https://ordbokene.no/',
}
MAX_TESTED_SITES = 3


def active_sites(config_path):
    """[(name, title, url)] of the dictionaries that are on for the input language, in their order (at most 3);
    Lexin when none is."""
    from app.sources import SOURCE_SPECS
    try:
        config = load_config(config_path, check_files=False)
        language, sources = config.section('language')['source'], config.section('sources')
    except Exception:
        language, sources = '', {}
    sites, urls = [], set()
    for name, settings in sources.items():
        spec, url = SOURCE_SPECS.get(name), SITE_URLS.get(name)
        if (isinstance(settings, dict) and settings.get('enabled') and spec and url and url not in urls
                and (not spec.languages or language in spec.languages)):
            sites.append((name, spec.title.split(' · ')[0], url))
            urls.add(url)
    return sites[:MAX_TESTED_SITES] or [('lexin', 'Lexin', SITE_URLS['lexin'])]


IP_SERVICES = ('https://api.ipify.org', 'https://icanhazip.com', 'https://ifconfig.me/ip')


def public_ip(proxy='', timeout=8):
    """The address sites see for this connection ('' = direct), or '' when none of the services answered."""
    import ipaddress
    import requests
    from app.parallel import requests_proxies
    for url in IP_SERVICES:
        try:
            text = requests.get(url, proxies=requests_proxies(proxy), timeout=timeout,
                                headers={'User-Agent': 'curl/8'}).text.strip()
            return str(ipaddress.ip_address(text))
        except Exception:  # Only a hint next to the test result: any failure means "not found".
            continue
    return ''


def test_proxy(proxy, config_path=None, timeout=12):
    """Can the dictionaries that are on be reached through proxy ('' = direct)? Opens each one's home page;
    nothing is saved. Returns {'ok', 'ms', 'error', 'ip', 'sites': [{'name', 'title', 'ok', 'ms', 'error'}]};
    ip is the address the sites see through this connection ('' when it could not be found)."""
    import time
    import requests
    from app.parallel import PROXY_SCHEMES, requests_proxies
    proxy = str(proxy or '').strip()
    if proxy and not proxy.lower().startswith(PROXY_SCHEMES):
        raise ValueError('A proxy starts with http://, https:// or socks5://')
    sites = active_sites(config_path) if config_path else [('lexin', 'Lexin', SITE_URLS['lexin'])]
    results = []
    for name, title, url in sites:
        started = time.monotonic()
        try:
            response = requests.get(url, proxies=requests_proxies(proxy), timeout=timeout,
                                    headers={'User-Agent': 'Mozilla/5.0'})
            error = (f'HTTP {response.status_code}' + (' (too many requests)' if response.status_code == 429 else '')
                     if response.status_code >= 400 else '')
        except requests.RequestException as exc:
            error = str(getattr(exc, 'args', [exc])[0])[:300]
        results.append({'name': name, 'title': title, 'ok': not error,
                        'ms': round(1000 * (time.monotonic() - started)), 'error': error})
    first_error = next((r for r in results if not r['ok']), None)
    return {'ok': first_error is None, 'ms': results[0]['ms'], 'ip': public_ip(proxy),
            'error': f"{first_error['title']}: {first_error['error']}" if first_error else '', 'sites': results}


def not_found_recordings(config_path, delete=False):
    """Recordings of words no dictionary has (text-to-speech made before such words were left out of the
    deck). A file counts only when its word has no result with content in any dictionary and no saved
    result or entry refers to the file (word-form tables and offline answers keep theirs). With delete,
    the files are deleted (decks made earlier keep their own copies). Returns {count, bytes, examples, deleted}."""
    import re
    from app.dictionary_cache import DictionaryCache, unpack
    from app.lexin_scraper import audio_filename, split_lookup
    config = load_config(config_path, check_files=False)
    language = config.section('language')['source']
    audio_dir = config.audio_dir()
    store = DictionaryCache(config.resolve(config.data['dictionary_cache']['path']))
    referenced = set()
    name = re.compile(r'''[^\s"'<>/\\:\[\]=]+\.mp3''', re.IGNORECASE)
    db = store.connect()
    try:
        missing = [word for word, in db.execute(
            "SELECT word FROM results GROUP BY word HAVING MAX(content != '') = 0")]
        # Every recording a saved result or Lexin entry keeps (word-form tables included) is in use.
        for query in ('SELECT filename FROM result_media', 'SELECT filename FROM entry_media'):
            referenced.update(filename for filename, in db.execute(query))
        for row in db.execute('SELECT content, sound, documents FROM results'):
            for text in row:
                if text:
                    referenced.update(name.findall(str(text)))
        for row in db.execute('SELECT html, raw FROM entries'):  # Stored compressed.
            for blob in row:
                if blob:
                    referenced.update(name.findall(unpack(blob)))
    finally:
        db.close()
    tts_language = 'no' if language in ('nb', 'nn') else language
    accent = config.section('audio').get('english_accent', 'us')
    files = {}
    for word in missing:
        for spoken in {word, split_lookup(word, language)[0]}:
            for provider, lang in (('google_tts', tts_language), ('fastdic_' + accent, language),
                                   ('oxford_us', language), ('oxford_uk', language),
                                   ('cambridge_us', language), ('cambridge_uk', language)):
                filename = audio_filename(spoken, provider, lang)
                path = audio_dir / filename
                if filename not in referenced and path.is_file():
                    files[path] = path.stat().st_size
    deleted = 0
    if delete:
        for path in files:
            try:
                path.unlink()
                deleted += 1
            except OSError:
                pass
    return {'count': len(files), 'bytes': sum(files.values()), 'deleted': deleted,
            'examples': sorted(p.name for p in files)[:5], 'folder': str(audio_dir)}
