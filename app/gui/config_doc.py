"""Read config.toml into a form description and write edits back without losing comments.

config.toml stays the only settings file: the GUI edits existing keys in place
(comments, spacing and key order are kept) and validates the result with the
same loader that ``main.py`` uses before replacing the file.
"""
import hashlib
import json
import os
from pathlib import Path
import re

import tomlkit
from tomlkit.items import AoT, Array, Bool, Float, Integer, KeyType, SingleKey, String, Table

from app.app_config import ConfigError, load_config


class ConflictError(Exception):
    """config.toml changed on disk after the GUI loaded it."""


class EditError(ValueError):
    """An edit does not fit the existing setting."""


# Pages of the GUI and the top-level tables they show. Unknown tables go to "other".
TABS = [
    ('languages', ['language', 'practice']),
    ('input', ['input', 'meaning']),
    ('dictionaries', ['sources']),
    ('cards', ['cards']),
    ('audio', ['audio']),
    ('output', ['output', 'anki', 'media']),
    ('appearance', ['style', 'info']),
    ('advanced', ['runtime', 'dictionary_cache', 'monitor']),
]

LANGUAGE_CODES = ['no', 'nb', 'nn', 'en', 'fa', 'de', 'fr', 'es', 'ar', 'ru', 'uk']
AUDIO_PROVIDERS = ['lexin', 'fastdic', 'oxford', 'cambridge', 'google_tts']

# Known choices. "select": one of the options; "suggest": free text with suggestions;
# "ordered": a list whose items come from the options and whose order matters.
CHOICES = {
    'language.source': ('suggest', ['no', 'en', 'fa']),
    'language.translation_target': ('suggest', LANGUAGE_CODES),
    'practice.question_language': ('suggest', LANGUAGE_CODES),
    'practice.answer_language': ('suggest', LANGUAGE_CODES),
    'input.order': ('select', ['excel', 'random']),
    'sources.lexin.variant': ('select', ['bokmal', 'nynorsk', 'both']),
    'sources.lexin.translation': ('select', ['english', 'persian', 'ukrainian']),
    'sources.images.priority': ('ordered', ['bing', 'commons', 'google']),
    'audio.priority': ('ordered', AUDIO_PROVIDERS),
    'audio.word.*': ('ordered', AUDIO_PROVIDERS),
    'audio.english_accent': ('select', ['us', 'uk']),
    'output.formats': ('ordered', ['xlsx', 'csv', 'apkg', 'html', 'json', 'report']),
}
FILE_FIELDS = {'input.file': ('.xlsx', '.xlsm', '.xls', '.txt'), 'style.file': ('.css',)}
# Paths with only a Browse button beside them, by what the button chooses (GuiApp.browse).
PATH_FIELDS = {'audio.directory': 'folder', 'output.directory': 'folder', 'media.anki_directory': 'folder',
               'dictionary_cache.path': 'database', 'runtime.browser': 'browser'}
LONG_TEXT = {'info.text'}
# Settings that take a name or a zero-based number (sheet name or index, column header or index).
NAME_OR_INDEX = {'input.sheet', 'input.word_column'}
# Numbers that may have decimals even when config.toml holds a whole number (5 minutes, then 0.5).
DECIMAL = {'runtime.rate_limit_wait_minutes', 'runtime.word_delay_seconds'}
DECK_IDS = 'anki.compact_decks'  # A list of numbers; the deck card shows it as a switch for the active deck.
DECKS = ['anki', 'saved_decks']  # Saved deck names and IDs; deck_name/deck_id hold the active one.


def version(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def read_text(path):
    return Path(path).read_bytes().decode('utf-8')


def _comment(item):
    trivia = getattr(item, 'trivia', None)
    text = (trivia.comment if trivia else '') or ''
    return text.lstrip('#').strip()


def _choice(dotted):
    if dotted in CHOICES:
        return CHOICES[dotted]
    parent = dotted.rsplit('.', 1)[0] + '.*'
    return CHOICES.get(parent)


def _kind(item, value):
    if isinstance(item, Bool) or isinstance(value, bool):
        return 'bool'
    if isinstance(item, Integer):
        return 'int'
    if isinstance(item, Float):
        return 'float'
    if isinstance(item, String):
        return 'str'
    if isinstance(item, Array) and all(isinstance(v, str) for v in value):
        return 'list'
    return 'raw'


def _field(path, item):
    value = item.unwrap() if hasattr(item, 'unwrap') else item
    dotted = '.'.join(path)
    kind = _kind(item, value)
    if dotted in DECIMAL and kind == 'int':
        kind = 'float'
    field = {'key': path[-1], 'path': path, 'type': kind, 'value': value, 'help': _comment(item)}
    if dotted in NAME_OR_INDEX and kind in ('int', 'str'):
        field['type'] = 'name_or_index'
        field['value'] = str(value)
    if kind == 'raw' or dotted == DECK_IDS:
        field['type'] = 'raw'
        field['value'] = json.dumps(value, ensure_ascii=False)
    if kind == 'str' and (dotted in LONG_TEXT or '\n' in value):
        field['type'] = 'text'
    choice = _choice(dotted)
    if choice and kind in ('str', 'list'):
        field['mode'], field['options'] = choice
    if dotted in FILE_FIELDS:
        field['mode'] = 'file'
        field['extensions'] = list(FILE_FIELDS[dotted])
    if dotted in PATH_FIELDS and kind == 'str':
        field['mode'], field['browse'] = 'path', PATH_FIELDS[dotted]
    return field


def _groups(table, path):
    """One group per table that has plain settings; nested tables become their own groups."""
    fields, nested = [], []
    for key in table.keys():
        item = _raw(table, key)
        if isinstance(item, Table):
            nested.append((key, item))
        elif isinstance(item, AoT):
            continue  # Arrays of tables are not used by config.toml; leave them to text editing.
        else:
            fields.append(_field(path + [key], item))
    groups = []
    if fields:
        groups.append({'path': path, 'help': _comment(table), 'fields': fields})
    for key, item in nested:
        if path + [key] == DECKS:
            continue  # Shown by the deck picker instead of as plain fields.
        groups.extend(_groups(item, path + [key]))
    return groups


# Settings newer than some config.toml files (an older or imported one): shown, and written on the next save,
# with their default value. (section, key, default, comment); a section can be a sub-table: cards.normal.
ADDED_SETTINGS = (
    ('input', 'mark_last_row', False, 'true = after a run, the last row it did is coloured green in the workbook'),
    ('meaning', 'title', 'meaning', 'Heading over the personal meaning on the card back; empty = no heading'),
    ('runtime', 'browser', '', '"" = the Chromium the program downloads; chrome or msedge = the one on this computer; or a browser\'s path'),
    ('media', 'copy', True, "Copy the cards' audio and images into anki_directory; false = never"),
    ('cards.normal', 'form_links', True, 'lyst: a tap on "is the neuter form of lys" on the card goes to that entry; false = plain text'),
    ('anki', 'tags', '', 'Tags for every card of the deck, with commas between them: "Kapittel3, A2"'),
    ('anki', 'show_tags', False, "true = each card's tags at the bottom of its back, without its type's own (normal)"),
    ('anki', 'subdecks', False, "true = each card in a subdeck named after its first tag (its row's, else the one in tags)"),
    ('anki', 'subdeck_tags', '', 'With subdecks = true: only these tags make one, with commas between them ("A1, Kapittel*"); empty = every tag'),
    ('anki', 'compact_decks', [], 'IDs of the decks whose normal cards have only Word, Front, Back, Info; choose before the first import'),
)
# Whole sections newer than some config.toml files, added after the named one: (section, key, after, lines).
ADDED_TABLES = (
    ('cards', 'reverse', 'listen', '''[cards.reverse]                # Word = the meaning ("to read"), Answer = the word ("lese"), looked up like a normal word
title = "Recall practice"
instruction = "What is this in {answer_language}?"
tag = "reverse"
audio = true                   # Pronunciation on the back only
'''),
    ('cards', 'direct', 'reverse', '''[cards.direct]                 # Word = a Norwegian word alone (its meaning is found for the front), or a meaning ("know") with its words in Answer or empty
title = ""
instruction = ""
tag = "direct"
audio = true                   # Pronunciation of every answer, on the back only
'''),
)


def _with_added(doc):
    if 'input' in doc and 'language' not in doc:  # Another program's file (flash-cards saves its cards.toml through this module).
        return doc
    for section, key, after, lines in ADDED_TABLES:
        tables = doc.get(section)
        if isinstance(tables, Table) and key not in tables and isinstance(tables.get(after), Table):
            tail = _detach_tail(tables[after])
            tables[after].value.body.append((None, tomlkit.nl()))
            tables.add(key, tomlkit.parse(lines)[section][key])
            tables[key].value.body.extend(tail or [(None, tomlkit.nl())])
    for section, key, default, comment in ADDED_SETTINGS:
        table = doc
        for part in section.split('.'):
            table = table.get(part) if hasattr(table, 'get') else None
        if isinstance(table, Table) and key not in table:
            item = tomlkit.item(default)
            item.comment(comment)
            body = table.value.body
            last = max((i for i, (_, value) in enumerate(body) if isinstance(value, Table)), default=None)
            if last is not None:  # Before its sub-tables ([anki.saved_decks]) and the comments that introduce them.
                plain = [i for i, (name, value) in enumerate(body) if name is not None and not isinstance(value, Table)]
                table.value._insert_at(plain[-1] + 1, key, item)
                continue
            tail = _detach_tail(table)  # Comments that introduce the next section stay after the new line.
            table.add(key, item)
            table.value.body.extend(tail)
    return doc


def describe(path):
    """Form description of config.toml for the GUI."""
    text = read_text(path)
    doc = _with_added(tomlkit.parse(text))
    known = {name for _, names in TABS for name in names}
    tabs = []
    for tab, names in TABS + [('other', [k for k in doc.keys() if k not in known])]:
        groups = []
        for name in names:
            item = doc.get(name)
            if isinstance(item, Table):
                groups.extend(_groups(item, [name]))
            elif item is not None and not isinstance(item, AoT):
                groups.append({'path': [], 'help': '', 'fields': [_field([name], doc.item(name))]})
        if groups:
            tabs.append({'id': tab, 'groups': groups})
    sources = doc.get('sources')
    order = [k for k, v in sources.items() if isinstance(v, Table)] if isinstance(sources, Table) else []
    anki = doc.get('anki')
    saved = anki.get('saved_decks') if isinstance(anki, Table) else None
    decks = [[name, value] for name, value in saved.unwrap().items()] if isinstance(saved, Table) else []
    return {'version': version(text), 'tabs': tabs, 'sources_order': order, 'decks': decks}


def _coerce(path, existing, value):
    dotted = '.'.join(path)
    if dotted in NAME_OR_INDEX:
        # Digits mean a zero-based position; anything else is a sheet or column name.
        text = str(value).strip() if isinstance(value, (str, int)) and not isinstance(value, bool) else ''
        if not text:
            raise EditError(f'{dotted} needs a name or a number (0 = first)')
        return int(text) if text.isdigit() else text
    if dotted == DECK_IDS:
        try:
            value = json.loads(value) if isinstance(value, str) else value
        except json.JSONDecodeError as exc:
            raise EditError(f'{dotted}: {exc}') from exc
        if not isinstance(value, list) or any(type(deck) is not int for deck in value):
            raise EditError(f'{dotted} must be a list of deck IDs')
        return value
    kind = _kind(existing, existing.unwrap() if hasattr(existing, 'unwrap') else existing)
    if dotted in DECIMAL and kind in ('int', 'float'):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise EditError(f'{dotted} must be a number')
        return int(value) if value == int(value) else float(value)
    if kind == 'bool':
        if not isinstance(value, bool):
            raise EditError(f'{dotted} must be true or false')
        return value
    if kind == 'int':
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value):
            raise EditError(f'{dotted} must be a whole number')
        return int(value)
    if kind == 'float':
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise EditError(f'{dotted} must be a number')
        return float(value)
    if kind == 'str':
        if not isinstance(value, str):
            raise EditError(f'{dotted} must be text')
        return value
    if kind == 'list':
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise EditError(f'{dotted} must be a list of text values')
        return value
    if isinstance(value, str):  # Raw values arrive as JSON text.
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise EditError(f'{dotted}: {exc}') from exc
    return value


def _raw(container, key):
    """The tomlkit item itself (with its type and comment), not the plain Python value."""
    return (container.value if isinstance(container, Table) else container).item(key)


def _container(doc, path):
    node = doc
    for key in path:
        if not hasattr(node, 'get') or key not in node:
            raise EditError('Unknown setting: ' + '.'.join(path))
        node = node[key]
    return node


def _reorder_sources(doc, order):
    sources = doc.get('sources')
    if not isinstance(sources, Table):
        raise EditError('config.toml has no [sources] tables to reorder')
    current = [k for k, v in sources.items() if isinstance(v, Table)]
    if sorted(order) != sorted(current):
        raise EditError('Dictionary order must list every [sources.*] table exactly once')
    if order == current:
        return False
    tables = {k: sources[k] for k in current}
    # Comments after the last dictionary introduce the next section; keep them at the end.
    tail = _detach_tail(tables[current[-1]])
    for key in current:
        del sources[key]
    for key in order:
        sources[key] = tables[key]
    tables[order[-1]].value.body.extend(tail)
    return True


def _detach_tail(table):
    """Remove trailing comments/blank lines (they introduce the next section) and return them."""
    body = table.value.body
    tail = []
    while body and body[-1][0] is None:
        tail.insert(0, body.pop())
    return tail


def _set_decks(doc, decks):
    if (not isinstance(decks, list) or not all(isinstance(d, list) and len(d) == 2 for d in decks)
            or not all(isinstance(n, str) and n.strip() and type(i) is int and 1 <= i <= 2**63 - 1 for n, i in decks)):
        raise EditError('Saved decks need a name and a whole-number deck ID >= 1')
    names = [n.strip() for n, _ in decks]
    if len(set(names)) != len(names) or len({i for _, i in decks}) != len(decks):
        raise EditError('Every saved deck needs its own name and deck ID')
    anki = doc.get('anki')
    if not isinstance(anki, Table):
        raise EditError('config.toml has no [anki] section')
    table = anki.get('saved_decks')
    if isinstance(table, Table):
        tail = _detach_tail(table)
        for key in list(table.keys()):
            del table[key]
    else:
        tail = _detach_tail(anki)
        table = tomlkit.table()
        table.add(tomlkit.comment('Saved decks (name = deck_id). Pick one in the GUI, or copy it into deck_name/deck_id.'))
        anki.append('saved_decks', table)
    for name, deck in decks:
        table.append(SingleKey(name.strip(), KeyType.Basic), deck)  # Always quoted, like hand-written names.
    table.value.body.extend(tail)  # The next section's heading comments stay after the list.


def apply_changes(text, changes, sources_order=None):
    """Return config text with changes applied; comments and layout are kept."""
    doc = _with_added(tomlkit.parse(text)) if changes or sources_order else tomlkit.parse(text)
    for change in changes:
        path = change.get('path')
        if path == DECKS and 'decks' in change:
            _set_decks(doc, change['decks'])
            continue
        if not isinstance(path, list) or not path or not all(isinstance(p, str) for p in path):
            raise EditError('Invalid setting path')
        parent = _container(doc, path[:-1]) if len(path) > 1 else doc
        if not hasattr(parent, 'get') or path[-1] not in parent:
            raise EditError('Unknown setting: ' + '.'.join(path))
        existing = _raw(parent, path[-1])
        if isinstance(existing, Table):
            raise EditError('Cannot replace a whole section: ' + '.'.join(path))
        parent[path[-1]] = _coerce(path, existing, change.get('value'))
    reordered = bool(sources_order) and _reorder_sources(doc, list(sources_order))
    result = tomlkit.dumps(doc)
    if reordered:
        result = re.sub(r'(\r?\n){3,}', lambda m: m.group(1) * 2, result)
    return result


def _write_atomic(path, text):
    temporary = path.with_name('.' + path.name + '.gui-save')
    temporary.write_bytes(text.encode('utf-8'))
    os.replace(temporary, path)


def save(path, changes, sources_order, expected_version):
    """Validate and write edits. Returns (new version, warning or '')."""
    path = Path(path).resolve()
    text = read_text(path)
    if version(text) != expected_version:
        raise ConflictError('config.toml changed on disk')
    updated = apply_changes(text, changes, sources_order)
    if updated == text:
        return version(text), ''
    check = path.with_name('.' + path.name + '.gui-check.toml')
    try:
        check.write_bytes(updated.encode('utf-8'))
        load_config(check, check_files=False)  # Same rules as main.py; relative paths resolve alike.
    finally:
        check.unlink(missing_ok=True)
    _write_atomic(path, updated)
    warning = ''
    try:
        load_config(path)  # Missing workbook or style file: saved, but worth telling the user.
    except ConfigError as exc:
        warning = str(exc)
    return version(updated), warning
