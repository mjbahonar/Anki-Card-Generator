"""What is in the chosen word list (the File info button of the settings window), read the way a run reads it."""
from collections import Counter

from app.app_config import Config
from app.excel_mark import MarkError
from app.exercises import duplicate_key, is_text_input, language_settings, read_records

PROBLEMS_SHOWN = 5


def input_info(config):
    """Counts over the whole sheet: input.first_row, last_row and max_words are left out, input.deduplicate counts."""
    settings = config.section('input')
    whole = Config(config.path, {**config.data, 'anki': {**config.section('anki'), 'tags': ''}, 'input': {
        **settings, 'deduplicate': False, 'order': 'excel', 'max_words': 0, 'first_row': 0, 'last_row': 0}})
    records, skipped = read_records(whole)
    text = is_text_input(config)
    duplicates = 0
    if settings['deduplicate']:
        languages, seen, kept = language_settings(config), set(), []
        for record in records:
            key = duplicate_key(record['Kind'], record['Words'], record['Answer'], *languages)
            if key not in seen:
                seen.add(key)
                kept.append(record)
        duplicates, records = len(records) - len(kept), kept
    place = lambda record: {'row': record['InputRow'], 'word': record['Words']}
    info = {'text': text, 'sheet': '', 'sheets': [], 'words': len(records), 'duplicates': duplicates,
            'first': place(records[0]) if records else None, 'last': place(records[-1]) if records else None,
            'kinds': dict(Counter(record['Kind'] for record in records)),
            'tags': dict(Counter(tag for record in records for tag in record['Tags'][1:])),  # The first is the type's own.
            'meanings': sum(bool(record['Meaning']) for record in records),
            'skipped': len(skipped), 'problems': skipped[:PROBLEMS_SHOWN], 'mark': None, 'new': 0}
    if not text:
        info.update(_sheets(config, settings))
    from app.input_progress import progress
    try:
        mark = progress(config)
    except MarkError:  # An .xls workbook cannot have a green row.
        return info
    if mark['row']:
        info['mark'] = {'row': mark['row'], 'word': mark['word']}
        info['new'] = sum(record['InputRow'] > mark['row'] for record in records)
    return info


def _sheets(config, settings):
    import pandas as pd
    path = config.resolve(settings['file'])
    with pd.ExcelFile(path) as book:
        sheets = [str(name) for name in book.sheet_names]
    sheet = settings['sheet']
    return {'sheets': sheets, 'sheet': sheets[sheet] if type(sheet) is int else sheet}
