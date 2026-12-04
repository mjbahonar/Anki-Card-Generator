"""Settings GUI helpers: settings backup, the input template, word lists and dictionary lookups."""
import csv
from datetime import datetime
import io
from pathlib import Path
import tomllib

from app.app_config import ConfigError, load_config
from app.gui import config_doc

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
TEMPLATE_HEADERS = ['Word', 'Type', 'Tag', 'Answer', 'Meaning']
CARD_TYPES = ['normal', 'listen', 'sentence', 'gap']


# Settings ------------------------------------------------------------------
def export_settings(config_path):
    """config.toml as it is on disk, comments included."""
    return Path(config_path).read_bytes()


def import_settings(config_path, text):
    """Replace config.toml with text after the same checks as Save. The old file is kept as
    config.backup-<date-time>.toml next to it; returns that file's name."""
    config_path = Path(config_path).resolve()
    if not isinstance(text, str) or not text.strip():
        raise ValueError('The settings file is empty')
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f'Not a valid settings file: {exc}') from exc
    check = config_path.with_name('.' + config_path.name + '.import-check.toml')
    try:
        check.write_bytes(text.encode('utf-8'))  # As read: line endings unchanged.
        load_config(check, check_files=False)  # Same rules as Run; relative paths resolve alike.
    except ConfigError as exc:
        raise ValueError(f'These settings cannot be used: {exc}') from exc
    finally:
        check.unlink(missing_ok=True)
    backup = config_path.with_name(f'{config_path.stem}.backup-{datetime.now():%Y-%m-%d_%H-%M-%S}{config_path.suffix}')
    backup.write_bytes(config_path.read_bytes())
    config_doc._write_atomic(config_path, text)
    return backup.name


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
                ['gap', 'A sentence with [...] and its missing word(s) in Answer']):
        help_sheet.append(row)
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


# Word lists ------------------------------------------------------------------
WORD_SCOPES = ('all', 'filtered', 'direct', 'forms')


def word_list(store, scope, fmt='xlsx', query='', source=None, status=None):
    """A saved word list: every result, the current search, only words found directly, or the form
    index (inflected form -> base word). Word is the first column, so the file can be used as input.
    Returns (bytes, file name, content type)."""
    if scope not in WORD_SCOPES:
        raise ValueError('Unknown word list')
    if fmt not in ('xlsx', 'csv'):
        raise ValueError('Unknown file type')
    if scope == 'forms':
        header = ['Word', 'Base word', 'Variant']
        rows = store.form_index()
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


def lookup_word(config_path, word, lookup_factory=None, dictionary=None):
    """Look a word up like a run does: saved results first, then the dictionaries (results are saved).
    When Lexin cannot be reached, the saved entries answer: the word's own and the words it is a form
    of. dictionary: 'all' / None for the enabled dictionaries, one choice id ('oxford', 'lexin:persian'), or
    'lexin:all' for Lexin in every translation language (one section each; recordings with the first only).
    Returns {'word', 'lookup' (the word without å/en/ei/et), 'audio' (file name or ''), 'suggestions',
    'sources': [{name, title, rtl, status, html, message, cached, offline}]}."""
    from app import api
    from app.lexin_scraper import LEXIN_TRANSLATIONS, split_lookup
    from app.sources import lexin_store_variant, lexin_translation
    config = load_config(config_path, check_files=False)
    word = ' '.join(str(word).split())
    if not word or len(word) > 200:
        raise ValueError('Type a word to look up')
    every_lexin = dictionary == 'lexin:all'  # Lexin in every translation language, one section each.
    names = (None if dictionary in (None, '', 'all')
             else [_one_dictionary(config, 'lexin:english' if every_lexin else dictionary)])
    translations = list(LEXIN_TRANSLATIONS) if every_lexin else [lexin_translation(config)]
    factory = lookup_factory or api.Lookup
    sources, first = [], None
    with factory(config) as lookup:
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
    lexins = [s for s in sources if s['name'] == 'lexin']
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
                    audio_dir=config.resolve(config.section('audio')['directory']))
                if content:
                    lexin.update(status='ok', html=content, offline=True)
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
