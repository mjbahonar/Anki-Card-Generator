"""What a run would do, in a few aligned lines: printed by --check and at the start of every run."""
import sys
from pathlib import Path

PROVIDERS = {'lexin': 'Lexin', 'fastdic': 'Fastdic', 'oxford': 'Oxford', 'cambridge': 'Cambridge',
             'google_tts': 'Google text-to-speech'}
WIDTH = 14


def _file_size(path):
    size = path.stat().st_size
    for unit in ('bytes', 'KB', 'MB'):
        if size < 1024:
            return f'{size:.0f} {unit}'
        size /= 1024
    return f'{size:.1f} GB'


def _source_title(config, name):
    from app.sources import SOURCE_SPECS, lexin_translation
    if name == 'lexin':
        variant = config.section('sources')['lexin'].get('variant', 'bokmal')
        variant = {'bokmal': 'Bokmål', 'nynorsk': 'Nynorsk', 'both': 'Bokmål and Nynorsk'}.get(variant, variant)
        return f'Lexin ({variant} → {lexin_translation(config).capitalize()})'
    return SOURCE_SPECS[name].title if name in SOURCE_SPECS else name


def _audio(config, records):
    """(label, text) rows: the order headword recordings are tried in, and the voice of exercise cards."""
    from app.exercises import WORD_AUDIO_KINDS, card_languages, language_name, options
    from app.sources import word_audio_priority
    audio, language = config.section('audio'), config.section('language')['source']
    if not audio['enabled']:
        return [('Word audio', 'off')]
    kinds = list(dict.fromkeys(record['Kind'] for record in records))
    rows = []
    if any(kind in WORD_AUDIO_KINDS for kind in kinds) or not kinds:
        norwegian = language in ('no', 'nb', 'nn')
        usable = [name for name in word_audio_priority(config)
                  if name == 'google_tts' or (norwegian if name == 'lexin' else language == 'en')]
        order = ' → '.join(PROVIDERS.get(name, name) for name in usable) or 'none'
        if any(name in ('fastdic', 'oxford', 'cambridge') for name in usable):
            order += f' ({audio["english_accent"].upper()} accent)'
        silent = [kind for kind in kinds if kind in WORD_AUDIO_KINDS and not options(config, kind)['audio']]
        if silent:
            order = 'off' if len(silent) == len([k for k in kinds if k in WORD_AUDIO_KINDS]) else f'{order}; off for {", ".join(silent)}'
        rows.append(('Word audio', f'{language_name(config, language)}: {order}'))
    spoken = [kind for kind in kinds if kind not in WORD_AUDIO_KINDS]
    if spoken:
        voiced = [kind for kind in spoken if options(config, kind)['audio']]
        languages = dict.fromkeys(language_name(config, card_languages(config, kind)[1]) for kind in voiced)
        rows.append(('Exercise audio', f'{", ".join(languages)}: {PROVIDERS["google_tts"]} ({", ".join(voiced)})' if voiced else 'off'))
    return rows


def fields_text(config):
    from app.anki_exporter import COMPACT_FIELDS, is_compact
    return f'compact: {", ".join(COMPACT_FIELDS)}' if is_compact(config) else 'full: one for each dictionary'


def subdeck_text(config, records):
    """'off', or the subdecks of a run with their number of cards."""
    if not config.section('anki').get('subdecks', False):
        return 'off'
    from app.anki_exporter import deck_names
    from app.exercises import split_tags
    wanted = split_tags(config.section('anki').get('subdeck_tags', ''))
    counts, main = {}, config.section('anki')['deck_name']
    for name in deck_names(records, config):
        counts[name] = counts.get(name, 0) + 1
    rest = counts.pop(main, 0)
    parts = [f'{name[len(main) + 2:]} ({number})' for name, number in counts.items()]
    if len(parts) > 12:
        parts = [*parts[:12], f'{len(parts) - 12} more']
    such = 'one of these tags' if wanted else 'a tag'
    return (f'only for {", ".join(wanted)}: ' if wanted else 'by tag: ') + (', '.join(parts) or f'none, no card has {such}') + (
        f' · without {such}, in the deck itself: {rest}' if rest and parts else '')


def _speed(config):
    """'3 words at a time · 2 through a proxy'; a proxy's address is never written."""
    from app.parallel import worker_count
    workers = worker_count(config)
    proxies = sum(bool(str(url).strip()) for url in list(config.section('runtime').get('worker_proxies', []))[:workers])
    return (f'{workers} words' if workers > 1 else 'one word') + ' at a time' + (f' · {proxies} through a proxy' if proxies else '')


def _telegram(config):
    monitor = config.data.get('monitor', {})
    if not str(monitor.get('telegram_chat_id', '')).strip():
        return 'off'
    every = monitor.get('report_every_minutes', 15)
    return f'a report every {every:g} minutes' if every else 'only start, end and problems'


# A new line here needs its setting in FACT_SETTINGS (app/gui/static/app.js), where a click on it goes.
def summary_rows(config, records, database_only=False):
    """[(label, text)] about the input, languages, dictionaries, audio, deck, tags and database."""
    from app.anki_exporter import display_sources
    from app.card_style import style_name
    from app.exercises import LOOKUP_KINDS, card_languages, is_text_input, language_name, options, split_tags
    data, language = config.data, config.section('language')
    kinds = {}
    for record in records:
        kinds[record['Kind']] = kinds.get(record['Kind'], 0) + 1
    count = f'{len(records)} word{"" if len(records) == 1 else "s"}' if set(kinds) <= {'normal'} else \
        f'{len(records)} cards (' + ', '.join(f'{kind} {number}' for kind, number in kinds.items()) + ')'
    settings = config.section('input')
    first, last = settings.get('first_row', 0), settings.get('last_row', 0)
    span = f' · {"lines" if is_text_input(config) else "rows"} {first or 1}–{last or "end"}' if first or last else ''
    rows = [('Words', count), ('Input', Path(str(settings['file'])).name
             + ('' if is_text_input(config) else f' · sheet {settings["sheet"]}') + span
             + (' · random order' if settings.get('order') == 'random' else ''))]

    name = lambda code: f'{language_name(config, code)} ({code})'
    rows.append(('Language', f'{name(language["source"])} → {name(language["translation_target"])}'))
    pairs = dict.fromkeys(' → '.join(map(name, card_languages(config, kind))) for kind in kinds if kind != 'normal')
    if pairs:
        rows.append(('Exercises', ', '.join(pairs)))

    active = display_sources(config)
    rows.append(('Dictionaries', ', '.join(_source_title(config, source) for source in active) or 'none'))
    unused = [source for source, options_ in config.section('sources').items() if options_['enabled'] and source not in active]
    if unused:
        rows.append(('Not used', ', '.join(_source_title(config, source) for source in unused)
                     + f' (not for {language_name(config, language["source"])})'))
    rows += _audio(config, records)
    meaning = config.data.get('meaning', {})
    title = str(meaning.get('title', 'meaning')).strip()
    rows.append(('My meanings', ('on, read as HTML' if meaning.get('html') else 'on')
                 + ('' if title == 'meaning' else f' · title "{title}"' if title else ' · title none') if meaning.get('enabled', True) else 'off'))

    if database_only:
        rows.append(('Deck', 'none (database only)'))
    else:
        deck = config.section('anki')
        formats = config.section('output')['formats']
        rows.append(('Deck', f'{deck["deck_name"]} · ID {deck["deck_id"]}'
                     + ('' if 'apkg' in formats else ' · no .apkg file (output.formats)')))
        rows.append(('Card fields', fields_text(config)))
        rows.append(('Subdecks', subdeck_text(config, records)))
        own = split_tags(deck.get('tags', ''))
        rows.append(('Deck tags', ', '.join(own) or 'none'))
        rows.append(('Card tags', ', '.join(dict.fromkeys(
            tag for record in records for tag in record['Tags'] if tag not in own)) or 'none'))
        style = config.resolve(config.section('style')['file'])
        rows.append(('Card style', style_name(style) + ('' if style_name(style) == style.name else f' · {style.name}')))
        rows.append(('Output', ', '.join(formats)))

    cache = data.get('dictionary_cache', {})
    if cache.get('enabled', True):
        path = config.resolve(cache.get('path') or 'Cache/dictionaries.sqlite3')
        rows.append(('Database', f'{path.name} · ' + (_file_size(path) if path.is_file() else 'new, will be made')
                     + (' · saved words are looked up again (refresh)' if cache.get('refresh') else '')))
    else:
        rows.append(('Database', 'off: every word is looked up online'))
    rows.append(('Speed', _speed(config)))
    rows.append(('Telegram', _telegram(config)))
    return rows


def summary_text(rows):
    return '\n'.join(f'  {label:<{WIDTH}}  {text}' for label, text in rows)


def print_summary(rows):
    """A console that cannot show a letter (→, å) gets ? for it instead of stopping the run."""
    encoding = getattr(sys.stdout, 'encoding', None) or 'utf-8'
    print(summary_text(rows).encode(encoding, 'replace').decode(encoding), flush=True)
