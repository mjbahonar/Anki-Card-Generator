"""How far the runs got in each word list. Every deck run is remembered in Cache/input_marks.json, next to config.toml,
so "Continue after the last word done" also works for text files, for a workbook that was open in Excel, and with
input.mark_last_row off. When a workbook could be coloured, its green row says it instead and travels with the file."""
import json
import os
from pathlib import Path

from app.excel_mark import MarkError, after_row, last_mark, mark_row, sheet_words
from app.exercises import is_text_input, read_text_lines


def _store(config):
    return Path(config.path).parent / 'Cache' / 'input_marks.json'


def _key(config):
    settings = config.section('input')
    path = str(config.resolve(settings['file'])).casefold()
    return path if is_text_input(config) else f'{path}|{settings["sheet"]}'


def _load(config):
    try:
        entries = json.loads(_store(config).read_text(encoding='utf-8'))
        return entries if isinstance(entries, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(config, entry):
    """Set this word list's entry; None removes it."""
    entries, path = _load(config), _store(config)
    if entry is None and _key(config) not in entries:
        return
    entries.pop(_key(config), None)
    if entry is not None:
        entries[_key(config)] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(temporary, path)


def _colour(config, row, word):
    settings = config.section('input')
    mark_row(config.resolve(settings['file']), settings['sheet'], settings['word_column'], settings['header'], row, word)


def remember(config, row, word):
    """After a run: this row is the last one done. Returns the line to print."""
    settings = config.section('input')
    name = config.resolve(settings['file']).name
    colour = bool(settings.get('mark_last_row', False)) and not is_text_input(config)
    _save(config, {'row': row, 'word': word, 'colour': colour})  # First, so nothing that goes wrong below loses it.
    if not colour:
        return f'Done up to row {row} ({word}) in {name}; "Continue after the last word done" starts below it'
    try:
        _colour(config, row, word)
    except Exception as exc:
        return (f'WARN  Row {row} ({word}) in {name} could not be coloured: {exc}. It is remembered as the last one done, '
                'and "Continue after the last word done" tries the colour again.')
    _save(config, None)
    return f'Marked row {row} ({word}) in {name}: done up to here'


def progress(config, last_row=0):
    """What app.excel_mark.last_mark returns, from the remembered row or else the green one."""
    settings = config.section('input')
    path, text = config.resolve(settings['file']), is_text_input(config)
    entry = _load(config).get(_key(config))
    if isinstance(entry, dict) and type(entry.get('row')) is int and isinstance(entry.get('word'), str):
        words = ([line.strip() for line in read_text_lines(path)] if text else
                 sheet_words(path, settings['sheet'], settings['word_column'], settings['header']))
        places = [number for number, word in enumerate(words, 1) if word == entry['word'].strip()]
        if places:  # Rows added or removed above it since then: the nearest row with that word.
            row = min(places, key=lambda number: abs(number - entry['row']))
            if entry.get('colour'):
                try:
                    _colour(config, row, entry['word'])
                    _save(config, None)
                except (MarkError, OSError):
                    pass  # Still open in Excel: next time.
            return after_row(words, row, last_row)
    if text:
        return after_row([], 0)
    return last_mark(path, settings['sheet'], settings['word_column'], settings['header'], last_row)
