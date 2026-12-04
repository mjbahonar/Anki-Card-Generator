"""Unified application. Edit config.toml, then run python main.py."""
import argparse
from collections import Counter
import signal
from contextlib import nullcontext
from datetime import datetime
import html
import json
import os
from pathlib import Path
import sys
import time

from app.anki_exporter import display_sources, generate_anki_package, info_html, row_back
from app.app_config import ConfigError, load_config
from app.sources import SOURCE_SPECS, SourceContext, dictionary_content, select_audio
from app.console_report import ConsoleReport, concise
from app.exercises import read_records, options, language_settings, exercise_audio, render_exercise, direction, complete_gap
from app.anki_exporter import write_import_csv
from app import __version__ as VERSION


def read_words(config):
    return [record['Words'] for record in read_records(config)[0]]


def html_preview(rows, config):
    css = config.resolve(config.section('style')['file']).read_text(encoding='utf-8')
    for font in (config.path.parent / 'fonts').glob('*'):
        if font.is_file():
            css = css.replace(f'url("{font.name}")', f'url("{font.resolve().as_uri()}")')
    cards = []
    audio_dir = config.resolve(config.section('audio')['directory'])
    for row in rows:
        front = row.get('FrontField', html.escape(row['Words']))
        if row.get('Kind') == 'type':
            front += '<div class="exercise-type-answer" dir="' + row['AnswerDirection'] + '"><input aria-label="Your answer" placeholder="Your answer"></div>'
        front_class = 'front' if row.get('Kind', 'normal') == 'normal' else 'exercise-preview-front'
        cards.append('<article class="preview-card"><div class="' + front_class + '">' + front
                     + '</div><hr>' + row_back(row, config) + '</article>')
    output = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
    output += '<title>' + html.escape(config.section('anki')['deck_name']) + '</title><style>' + css + '</style><body>'
    import re
    body = re.sub(r'(<img[^>]+src=["\'])([^/"\']+)(["\'])', r'\1media/\2\3', ''.join(cards))
    body = re.sub(r'(<audio[^>]+src=["\'])([^/"\']+)(["\'])', lambda m: m[1] + html.escape((audio_dir / m[2]).as_uri(), quote=True) + m[3], body)
    body = re.sub(r'\[sound:([^\]]+)\]', lambda m: '<audio controls preload="none" src="' + html.escape((audio_dir / m[1]).as_uri(), quote=True) + '"></audio>', body)
    theme_script = '<script>const appearance=matchMedia("(prefers-color-scheme: dark)");function setTheme(){document.documentElement.dataset.theme=appearance.matches?"dark":"light";document.body.style.background=appearance.matches?"#202124":"#ffffff";}setTheme();appearance.addEventListener("change",setTheme);</script>'
    return output + body + theme_script + '</body></html>'


def export_outputs(rows, config, stem, context, recovery=False):
    import pandas as pd
    output = config.resolve(config.section('output')['directory'])
    columns = ['Words', 'Kind', 'Answer', 'Tags', 'Meaning', 'FrontField', 'BackField', 'Sound', *display_sources(config), 'Info']
    frame = pd.DataFrame(rows).reindex(columns=columns, fill_value='')
    frame['Tags'] = [' '.join(row.get('Tags', [])) for row in rows]
    formats = ['csv'] if recovery else [f for f in dict.fromkeys(config.section('output')['formats']) if f != 'report']
    paths, failures = [], []
    for format_name in formats:
        path, temporary = output / f'{stem}.{format_name}', output / f'{stem}.tmp.{format_name}'
        import_temp = output / f'{stem}_anki.tmp.csv'
        try:
            output.mkdir(parents=True, exist_ok=True)
            if format_name == 'csv':
                frame.to_csv(temporary, index=False, encoding='utf-8-sig')
            elif format_name == 'xlsx':
                frame.to_excel(temporary, index=False)
            elif format_name == 'json':
                temporary.write_text(json.dumps({'version': VERSION, 'language': config.section('language'),
                                                'errors': context.errors, 'words': rows}, ensure_ascii=False, indent=2), encoding='utf-8')
            elif format_name == 'html':
                temporary.write_text(html_preview(rows, config), encoding='utf-8')
            elif format_name == 'apkg':
                fonts = list((config.path.parent / 'fonts').glob('*'))
                generate_anki_package(rows, temporary, config, context.media | set(fonts))
            temporary.replace(path)
            paths.append(path)
            if format_name == 'csv' and not recovery:
                import_path = output / f'{stem}_anki.csv'
                write_import_csv(rows, import_temp, config)
                import_temp.replace(import_path)
                paths.append(import_path)
        except Exception as exc:
            failures.append(f'{format_name}: {exc}')
            print(f'  FAIL export {format_name}: {concise(exc)}', flush=True)
        finally:
            for leftover in (temporary, import_temp):
                if leftover.exists():
                    try:
                        leftover.unlink()
                    except OSError:
                        pass
    return paths, failures


STOP_FILE_ENV = 'ANKI_CARD_GENERATOR_STOP_FILE'
SKIP_FILE_ENV = 'ANKI_CARD_GENERATOR_SKIP_FILE'


class SkipWord(BaseException):
    """The settings GUI's Skip: leave the current word out and go on with the next one. A BaseException,
    so the handlers that keep a run going after a failed source do not catch it."""


class StopRequest:
    """Stop a run between steps. Ctrl+C / Ctrl+Break, or the settings GUI's stop file, only set a
    flag; the run checks it before each word, dictionary and audio lookup. Interrupting a browser
    call in the middle can leave Playwright waiting forever, so nothing is cut off mid-call. A second
    Ctrl+C stops at once."""

    def __init__(self):
        self.requested = False
        path = os.environ.get(STOP_FILE_ENV)
        self.file = Path(path) if path else None
        skip = os.environ.get(SKIP_FILE_ENV)
        self.skip_file = Path(skip) if skip else None
        self.previous = {}

    def __enter__(self):
        for name in ('SIGINT', 'SIGBREAK'):
            number = getattr(signal, name, None)
            if number is not None:
                try:
                    self.previous[number] = signal.signal(number, self.handle)
                except ValueError:  # Not the main thread (tests): the flag and stop file still work.
                    pass
        return self

    def __exit__(self, *exc_info):
        for number, handler in self.previous.items():
            signal.signal(number, handler)
        return False

    def handle(self, signum, frame):
        if self.requested:
            raise KeyboardInterrupt  # Second press: stop now.
        self.request()

    def request(self):
        if not self.requested:
            self.requested = True
            print('\nStop requested: finishing the current step, then saving finished words...', flush=True)

    def check(self, skip=False):
        """Stop (KeyboardInterrupt) when requested; with skip, also SkipWord when Skip was pressed."""
        if not self.requested and self.file is not None and self.file.exists():
            self.request()
        if self.requested:
            raise KeyboardInterrupt
        if skip:
            self.check_skip()

    def check_skip(self):
        """Raise SkipWord when Skip was pressed. Also called while a dictionary is being read (through
        its time budget), so a slow lookup is left at its next step."""
        if self.skip_file is not None and self.skip_file.exists():
            raise SkipWord

    def skip_done(self):
        if self.skip_file is not None:
            self.skip_file.unlink(missing_ok=True)


def did_you_mean(context, word):
    """A hint like ' (did you mean kjøtt?)' when saved words differ only in å/æ/ø (kjott -> kjøtt)."""
    store = getattr(context, 'dictionary_cache', None)
    if store is None:
        return ''
    from app.lexin_scraper import split_lookup
    try:
        found = store.suggest(split_lookup(word, getattr(context, 'language', None))[0])
    except Exception:  # Only a hint.
        return ''
    return f' (did you mean {", ".join(found)}?)' if found else ''


def front_word(word, config):
    """The word as shown on a vocabulary card: as written, or without å/en/ei/et and a final "!" or "."."""
    if options(config, 'normal').get('show_markers', True):
        return word
    from app.lexin_scraper import split_lookup
    return split_lookup(word, config.section('language')['source'])[0]


def output_stem(config, now=None):
    """Input workbook name first, then the prefix and timestamp."""
    import re
    source = re.sub(r'[^\w-]+', '_', config.resolve(config.section('input')['file']).stem).strip('_') or 'input'
    stamp = (now or datetime.now()).strftime('%Y-%m-%d_%H-%M-%S_%f')
    return f"{source}_{config.section('output')['filename_prefix']}_{stamp}"


def run(config, context_factory=SourceContext, database_only=False):
    """Look the Excel words up and write the deck and other output.formats. database_only: look every word
    up exactly the same way (results go to the dictionary database as usual) but write no deck or other
    files, only the run report and the error list; exercise rows are skipped (they are not looked up)."""
    records, input_skips = read_records(config)
    words, active = [record['Words'] for record in records], display_sources(config)
    for skipped_row in input_skips:
        print(f"SKIP Excel row {skipped_row['row']}: {skipped_row['message']}", flush=True)
    requested = [name for name, options in config.section('sources').items() if options['enabled']]
    skipped = [name for name in requested if name not in active]
    print(f'Anki Card Generator V{VERSION} | {config.section("language")["source"]} | {len(words)} words', flush=True)
    print('Sources: ' + (', '.join(active) or 'none'), flush=True)
    limit = config.section('runtime').get('source_timeout_seconds', 30)
    print(f'Source time budget: {limit}s' if limit else 'Source time budget: disabled', flush=True)
    if skipped:
        print('Skipped sources incompatible with this language: ' + ', '.join(skipped), flush=True)
    if database_only:
        print('Database only: the words are looked up and saved in the dictionary database; no deck or other '
              'files are made, only the run report.', flush=True)
    stem = output_stem(config) + ('_database' if database_only else '')
    rows, context = [], context_factory(config)
    context.errors.extend(input_skips)
    skip_empty = config.section('output').get('skip_not_found', True)
    report = ConsoleReport(active, len(words) + len(input_skips))
    recovery_failures = []
    keep_awake = nullcontext()
    if config.section('runtime')['keep_awake']:
        try:
            from wakepy import keep
            keep_awake = keep.running(on_fail='pass')
        except Exception as exc:
            print(f'Keep-awake unavailable: {exc}', flush=True)
    interrupted = False
    fatal = False
    try:
        with keep_awake, StopRequest() as stop:
            context.skip_check = stop.check_skip
            for number, record in enumerate(records, 1):
                stop.check()
                stop.skip_done()  # A Skip that came after the previous word finished has nothing left to skip.
                word = record['Words']
                print(f'\n[{number}/{len(words)}] {word}', flush=True)
                report.word(number, word, record['Kind'])
                errors_before, rows_before = len(context.errors), len(rows)
                try:
                    row = {**record, **{name: '' for name in SOURCE_SPECS}, 'Info': info_html(config)}
                    if row['Kind'] != 'normal' and database_only:
                        print('  SKIP exercise row: nothing to look up (database only)', flush=True)
                        report.skip('Exercise row (database only)')
                        continue
                    if row['Kind'] != 'normal':
                        previous = len(context.errors)
                        row['Sound'] = ''
                        if config.section('audio')['enabled'] and options(config, row['Kind'])['audio']:
                            text = word if row['Kind'] == 'listen' else row['Answer']
                            if row['Kind'] == 'gap':
                                text = complete_gap(word, row['Answer'])
                            try:
                                with context.source_budget():
                                    row['Sound'] = exercise_audio(text, language_settings(config)[1], context)
                            except Exception as exc:
                                context.issue(word, 'google_tts', exc)
                        print('  AUDIO ' + (row['Sound'][7:-1] if row['Sound'] else 'unavailable or disabled'), flush=True)
                        report.audio(row['Sound'])
                        for issue in context.errors[previous:]:
                            print(f'  WARN  {issue["source"]}: {concise(issue["message"])}', flush=True)
                        if row['Kind'] == 'listen' and not row['Sound']:
                            context.issue(word, 'listen', 'Skipped: listening card has no audio')
                            print('  SKIP listening card has no audio', flush=True)
                            report.skip('Listening card has no audio')
                            continue
                        rows.append(render_exercise(row, config))
                        every = config.section('output')['autosave_every']
                        if every and number % every == 0 and not database_only:
                            _, failed = export_outputs(rows, config, stem + '_recovery', context, recovery=True)
                            recovery_failures.extend(failed)
                        if number < len(words):
                            time.sleep(config.section('runtime')['word_delay_seconds'])
                        continue
                    rows.append(row)
                    for name in active:
                        stop.check(skip=True)
                        started = time.monotonic()
                        previous = len(context.errors)
                        context.definitely_absent = False
                        try:
                            with context.source_budget():
                                row[name] = dictionary_content(name, word, number, context)
                            if not row[name]:
                                if len(context.errors) == previous:
                                    context.issue(word, name, 'No exact entry/content received')
                                failed = any(error['source'] == name for error in context.errors[previous:]
                                             if error['message'] != 'No exact entry/content received')
                                report.source(name, 'FAIL' if failed else 'EMPTY', started,
                                              context.errors[-1]['message'],
                                              cached=getattr(context, 'last_cache_hit', False),
                                              not_found=not failed and (getattr(context, 'last_not_found', False)
                                                                        or getattr(context, 'definitely_absent', False)))
                                if getattr(context, 'last_not_found', False):
                                    print(f'  CACHE not in {name} (saved earlier); recheck with --refresh-word', flush=True)
                            else:
                                report.source(name, 'OK', started, cached=getattr(context, 'last_cache_hit', False)
                                              or getattr(context, 'last_offline', False))
                                if getattr(context, 'last_cache_hit', False):
                                    print('  CACHE reused saved dictionary result', flush=True)
                                elif getattr(context, 'last_lexin_missed', False):
                                    print('  CACHE Lexin had no match; inflected form built from saved entries', flush=True)
                                elif getattr(context, 'last_offline', False):
                                    print('  CACHE inflected form built from saved entries (no lookup)', flush=True)
                                for issue in context.errors[previous:]:
                                    print(f'  WARN  {issue["source"]}: {concise(issue["message"])}', flush=True)
                        except Exception as exc:
                            context.issue(word, name, exc)
                            row[name] = ''
                            report.source(name, 'FAIL', started, context.errors[-1]['message'])
                    stop.check(skip=True)
                    previous = len(context.errors)
                    try:
                        with context.source_budget():
                            row['Sound'] = (select_audio(word, number, context, spoken=front_word(word, config))
                                            if options(config, 'normal')['audio'] else '')
                    except Exception as exc:
                        context.issue(word, 'audio', exc)
                        row['Sound'] = ''
                    print('  AUDIO ' + (row['Sound'][7:-1] if row['Sound'] else
                          'unavailable' if config.section('audio')['enabled'] else 'disabled'), flush=True)
                    report.audio(row['Sound'])
                    for error in context.errors[previous:]:
                        print(f'  WARN  {error["source"]}: {concise(error["message"])}', flush=True)
                    row['FrontField'] = f'<span dir="{direction(config.section("language")["source"])}">' + html.escape(front_word(word, config)) + '</span>' + (' ' + row['Sound'] if row['Sound'] else '')
                    normal_options = options(config, 'normal')
                    if normal_options['title'] or normal_options['instruction']:
                        qlang, alang = language_settings(config)
                        from app.exercises import language_name
                        hint = normal_options['instruction'].format(question_language=language_name(config, qlang), answer_language=language_name(config, alang))
                        row['FrontField'] = '<div class="gt-title">' + html.escape(normal_options['title']) + '</div><div class="exercise-instruction">' + html.escape(hint) + '</div>' + row['FrontField']
                    statuses = [source['status'] for source in report.words[-1]['sources'].values()] if report.words else []
                    if (skip_empty and active and statuses and all(status == 'EMPTY' for status in statuses)
                            and not row.get('Meaning')):  # Errors are not "not found": those words stay.
                        rows.remove(row)
                        hint = did_you_mean(context, word)
                        context.issue(word, 'not_found', 'Left out of the deck: no dictionary has this word' + hint)
                        print('  SKIP no dictionary has this word; left out of the deck' + hint, flush=True)
                        report.skip('Not found; left out' + hint)
                    every = config.section('output')['autosave_every']
                    if every and number % every == 0 and not database_only:
                        _, autosave_failures = export_outputs(rows, config, stem + '_recovery', context, recovery=True)
                        recovery_failures.extend(autosave_failures)
                except SkipWord:
                    del rows[rows_before:]
                    context.errors[errors_before:] = [{'word': word, 'source': 'skipped', 'message': 'Skipped by the user'}]
                    print('  SKIP skipped by the user; not saved', flush=True)
                    report.skip('Skipped by the user')
                    stop.skip_done()
                    continue
                if number < len(words):
                    time.sleep(config.section('runtime')['word_delay_seconds'])
    except KeyboardInterrupt:
        interrupted = True
        print('Stopped; saving completed and partial words.', flush=True)
    except Exception as exc:
        fatal = True
        context.issue('', 'runtime', exc)
        print('Run stopped; saving available words: ' + concise(exc), flush=True)
    finally:
        context.skip_check = None  # Saving the files is not a word to skip.
        try:
            context.close()
        except Exception as exc:
            context.issue('', 'cleanup', exc)
    for row in rows:
        row.setdefault('Sound', '')
        row.setdefault('FrontField', html.escape(row['Words']))
    if not rows:
        if context.errors:
            try:
                error_path = config.resolve(config.section('output')['directory']) / f'{stem}_errors.json'
                error_path.parent.mkdir(parents=True, exist_ok=True)
                error_path.write_text(json.dumps(context.errors, ensure_ascii=False, indent=2), encoding='utf-8')
                print(f'Saved skipped-row report: {error_path}')
            except OSError as exc:
                print(f'Cannot save skipped-row report: {exc}')
        report.finish(rows, context.errors, [], ['No words saved'], partial=interrupted or fatal)
        return 2 if interrupted else 1
    paths, failures = (([], []) if database_only else
                       export_outputs(rows, config, stem + ('_partial' if interrupted or fatal else ''), context))
    failures.extend(recovery_failures)
    if context.errors:
        error_path = config.resolve(config.section('output')['directory']) / f'{stem}_errors.json'
        try:
            error_path.write_text(json.dumps(context.errors, ensure_ascii=False, indent=2), encoding='utf-8')
            paths.append(error_path)
        except Exception as exc:
            failures.append('Error report: ' + str(exc))
    if database_only or 'report' in config.section('output')['formats']:
        try:
            from app.run_report import write_report
            paths.extend(write_report(config, report, rows, input_skips, context.errors, paths, failures,
                                      interrupted or fatal, stem + ('_partial' if interrupted or fatal else ''), active,
                                      database_only=database_only))
        except Exception as exc:
            failures.append('Run report: ' + str(exc))
            print(f'  FAIL export report: {concise(exc)}', flush=True)
    report.finish(rows, context.errors, paths, failures, partial=interrupted or fatal)
    return 2 if interrupted else (1 if failures or fatal else 0)


def upgrade_cache(config_path):
    """Back up the dictionary cache, move Lexin results into the shared compressed entry store, compact."""
    import shutil
    import tomllib
    from app.app_config import Config
    from app.dictionary_cache import DictionaryCache
    path = Path(config_path).resolve()
    with path.open('rb') as stream:
        data = tomllib.load(stream)
    config = Config(path, data)
    store = DictionaryCache(config.resolve(data.get('dictionary_cache', {}).get('path', 'Cache/dictionaries.sqlite3')))
    if not store.path.is_file():
        print(f'No dictionary cache at {store.path}; nothing to upgrade.')
        return 0
    backup = store.path.with_name(f'{store.path.stem}.before-{VERSION}{store.path.suffix}')
    if not backup.exists():
        print(f'Backing up {store.path.name} to {backup.name} ...', flush=True)
        shutil.copy2(store.path, backup)
    before = store.path.stat().st_size
    print('Moving Lexin results into the shared entry store ...', flush=True)
    converted, entries, forms = store.upgrade(lambda done, total: print(f'  {done}/{total} results', flush=True))
    print('Compacting the database file ...', flush=True)
    _, after = store.compact()
    for name, target in (('database.md', 'DATABASE.md'), ('database_fa.md', 'DATABASE_fa.md')):
        guide = Path(__file__).with_name('docs') / name
        if guide.is_file():  # How to read the file from other programs, next to the file itself.
            shutil.copyfile(guide, store.path.parent / target)
    print(f'Upgraded {converted} Lexin results: {entries} stored entries, {forms} indexed word forms.')
    print(f'Database file: {before / 1e6:.1f} MB -> {after / 1e6:.1f} MB. Backup: {backup}')
    return 0


def refresh_offline(config_path):
    """Ask Lexin again for every result that was built offline from saved entries, one word at a time.
    Stop (or Ctrl+C) finishes the current word; the rest stay offline and can be refreshed later."""
    from app import api
    from app.dictionary_cache import DictionaryCache
    config = load_config(config_path, check_files=False)
    config.data['sources'].get('lexin', {})['offline_forms'] = False  # This is about asking Lexin.
    store = DictionaryCache(config.resolve(config.data['dictionary_cache']['path']))
    rows = [row for row in store.search(source='lexin', status='offline', limit=1_000_000)['rows']
            if not row.get('lexin_missed')]
    words = list(dict.fromkeys((row['word'], row['translation'] or 'english') for row in rows))
    if not words:
        print('No offline answers to refresh.')
        return 0
    if 'lexin' not in api.enabled_sources(config):
        print('Lexin is not enabled in config.toml; enable it to refresh offline answers.')
        return 1
    print(f'Refreshing {len(words)} offline answers from Lexin ...', flush=True)
    counts = Counter()
    try:
        with api.Lookup(config) as lookup, StopRequest() as stop:
            for number, (word, translation) in enumerate(words, 1):
                stop.check()
                print(f'[{number}/{len(words)}] {word}' + (f' ({translation})' if translation != 'english' else ''), flush=True)
                store.delete_keys([row['key'] for row in rows if row['word'] == word
                                   and (row['translation'] or 'english') == translation])
                config.data['sources']['lexin']['translation'] = translation  # Each answer in its own language.
                item = lookup.word(word, sources=['lexin'], audio=False).source('lexin')
                bases = next((r['indirect'] for r in store.search(word, 'lexin')['rows'] if r['word'] == word), [])
                counts[item.status] += 1
                print(f'  {item.status.upper():<5} lexin' + (f' -> {", ".join(bases)}' if bases else '')
                      + (f' | {item.message}' if item.status == 'fail' else ''), flush=True)
    except KeyboardInterrupt:
        print(f'Stopped after {sum(counts.values())} of {len(words)} words; the rest stay offline.', flush=True)
        return 2
    print(f'Done: {counts["ok"]} found, {counts["empty"]} not in Lexin, {counts["fail"]} failed.', flush=True)
    return 0 if not counts['fail'] else 1


MAX_FAILS_IN_ROW = 10  # --fetch-lexin stops when Lexin cannot be reached.


def fetch_lexin(config_path, translation):
    """Save the words already saved from Lexin (English) in another Lexin translation language as well,
    text only: no recordings are downloaded (the Norwegian ones are shared). Words already saved in that
    language are skipped, so Stop and a later start go on where it stopped."""
    from app import api
    from app.dictionary_cache import DictionaryCache
    from app.lexin_scraper import LEXIN_TRANSLATIONS
    if translation not in LEXIN_TRANSLATIONS or translation == 'english':
        raise ConfigError('--fetch-lexin needs one of: ' + ', '.join(t for t in LEXIN_TRANSLATIONS if t != 'english'))
    config = load_config(config_path, check_files=False)
    if not config.data.get('dictionary_cache', {}).get('enabled', True):
        print('The dictionary cache is disabled; nothing would be saved.')
        return 1
    if 'lexin' not in api.enabled_sources(config):
        print('Lexin is not enabled in config.toml (and the source language must be Norwegian).')
        return 1
    store = DictionaryCache(config.resolve(config.data['dictionary_cache']['path']))
    rows = store.search(source='lexin', limit=10_000_000)['rows']
    done = {row['word'].casefold() for row in rows if row['translation'] == translation}
    words = list(dict.fromkeys(row['word'] for row in rows if row['translation'] == 'english'
                               and not row['not_found'] and not row['offline'] and row['word'].casefold() not in done))
    if not words:
        print(f'Every word saved from Lexin is already saved in Lexin {translation.title()}.')
        return 0
    config.data['sources']['lexin']['translation'] = translation
    print(f'Saving {len(words)} words in Lexin {translation.title()} (text only) ...', flush=True)
    counts = Counter()
    delay = config.section('runtime')['word_delay_seconds']
    failed_in_row = 0
    try:
        with api.Lookup(config) as lookup, StopRequest() as stop:
            lookup._context.lexin_text_only = True  # No new recordings: the Norwegian ones are shared.
            for number, word in enumerate(words, 1):
                stop.check()
                item = lookup.word(word, sources=['lexin'], audio=False).source('lexin')
                counts[item.status] += 1
                failed_in_row = failed_in_row + 1 if item.status == 'fail' else 0
                print(f'[{number}/{len(words)}] {item.status.upper():<5} {word}'
                      + (f' | {concise(item.message)}' if item.status == 'fail' else ''), flush=True)
                if failed_in_row >= MAX_FAILS_IN_ROW:
                    print(f'Stopped: {failed_in_row} words failed in a row, so Lexin cannot be reached (is the '
                          'internet connected?). Failed words are not saved; start again later to go on.', flush=True)
                    return 1
                if number < len(words) and not item.cached:
                    time.sleep(delay)
    except KeyboardInterrupt:
        print(f'Stopped after {sum(counts.values())} of {len(words)} words; start again to go on.', flush=True)
        return 2
    print(f'Done: {counts["ok"]} saved, {counts["empty"]} not in Lexin {translation.title()}, {counts["fail"]} failed.', flush=True)
    return 0 if not counts['fail'] else 1


def refresh_word(config_path, word, source=None, translation=None):
    """Forget one word's cached results (all settings variants) and fetch it again now. translation (Lexin
    only): just that Lexin language's results are forgotten and fetched, the other languages stay."""
    from app import api
    from app.dictionary_cache import DictionaryCache
    word = word.strip()
    if not word:
        raise ConfigError('--refresh-word word must not be blank')
    config = load_config(config_path, check_files=False)  # No workbook needed for one word.
    config.data['sources'].get('lexin', {})['offline_forms'] = False  # "Look it up again" means ask Lexin.
    cache = config.data['dictionary_cache']
    if translation:
        config.data['sources'].setdefault('lexin', {})['translation'] = translation
        store = DictionaryCache(config.resolve(cache['path']))
        removed = store.delete_keys([row['key'] for row in store.search(word, 'lexin', limit=10_000)['rows']
                                     if row['word'] == word and row['translation'] == translation])
    else:
        removed = DictionaryCache(config.resolve(cache['path'])).delete_word(word, source)
    print(f'Removed {removed} cached results for {word!r} ({source or "all sources"}).', flush=True)
    enabled = api.enabled_sources(config)
    names = [source] if source else enabled
    if source and source not in enabled:
        print(f'{source} is not enabled in config.toml; it will be fetched the next time it is used.')
        return 0
    if not cache.get('enabled', True):
        print('The dictionary cache is disabled, so the new result is not saved.')
    print(f'Looking up {word!r}: {", ".join(names)}', flush=True)
    with api.Lookup(config) as lookup:
        result = lookup.word(word, sources=names, audio=False)
    store = DictionaryCache(config.resolve(cache['path']))
    for item in result.sources:
        print(f'  {item.status.upper():<5} {item.name}' + (f' | {item.message}' if item.message else ''), flush=True)
        if item.status == 'empty' and any(row['word'] == word for row in
                                          store.search(word, item.name, 'not_found', limit=50)['rows']):
            print(f'        saved as not found: later runs skip {item.name} for this word', flush=True)
    return 0 if all(item.status != 'fail' for item in result.sources) else 1


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='Unified Anki Card Generator')
    parser.add_argument('--config', type=Path, default=Path(__file__).with_name('config.toml'))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--check', action='store_true', help='Validate config and Excel without fetching sources')
    modes.add_argument('--clear-cache', metavar='WORD', help='Delete cached dictionary results for one word')
    modes.add_argument('--clear-source-cache', metavar='SOURCE', choices=list(SOURCE_SPECS),
                       help='Delete every cached result of one dictionary and shrink the cache file')
    modes.add_argument('--refresh-word', metavar='WORD',
                       help="Delete one word's cached results and look it up again now (enabled dictionaries)")
    modes.add_argument('--refresh-offline', action='store_true',
                       help='Look up every answer built offline from saved entries again in Lexin')
    modes.add_argument('--fetch-lexin', metavar='LANGUAGE', choices=['persian', 'ukrainian'],
                       help='Save the words saved from Lexin (English) in Lexin Persian or Ukrainian too (text only)')
    modes.add_argument('--upgrade-cache', action='store_true',
                       help='Store saved Lexin entries once and compressed (a backup is made first)')
    modes.add_argument('--gui', action='store_true', help='Open the settings window for config.toml')
    parser.add_argument('--database-only', action='store_true',
                        help='Run: look the words up and save them in the dictionary database, but make no deck or '
                             'other files (only the run report)')
    parser.add_argument('--port', type=int, default=0, help='Port for --gui (default: any free port)')
    parser.add_argument('--no-browser', action='store_true', help='With --gui, print the link instead of opening it')
    parser.add_argument('--source', choices=list(SOURCE_SPECS),
                        help='Restrict --clear-cache or --refresh-word to one dictionary')
    parser.add_argument('--lexin-translation', choices=['english', 'persian', 'ukrainian'],
                        help='With --refresh-word --source lexin: only this Lexin language')
    args = parser.parse_args(argv)
    if args.source and args.clear_cache is None and args.refresh_word is None:
        parser.error('--source requires --clear-cache or --refresh-word')
    if args.database_only and (args.check or args.gui or args.clear_cache is not None or args.clear_source_cache
                               or args.refresh_word is not None or args.refresh_offline or args.fetch_lexin
                               or args.upgrade_cache):
        parser.error('--database-only is a kind of run; it cannot be combined with another mode')
    if args.lexin_translation and (args.refresh_word is None or args.source != 'lexin'):
        parser.error('--lexin-translation requires --refresh-word and --source lexin')
    if hasattr(signal, 'SIGBREAK'):
        # The GUI's Stop button sends Ctrl+Break on Windows; treat it like Ctrl+C so finished words are saved.
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    try:
        if args.gui:
            try:
                from app.gui.server import serve
            except ImportError as exc:
                raise ImportError(f'{exc}; install the GUI dependency with: pip install tomlkit') from exc
            return serve(args.config, Path(__file__), args.port, open_browser=not args.no_browser)
        if args.clear_cache is not None or args.clear_source_cache:
            if args.clear_cache is not None and not args.clear_cache.strip():
                raise ConfigError('--clear-cache word must not be blank')
            # Cache maintenance does not require a readable Excel workbook or browser.
            import tomllib
            from app.dictionary_cache import DictionaryCache
            from app.app_config import Config
            path = args.config.resolve()
            with path.open('rb') as stream:
                data = tomllib.load(stream)
            cache = data.get('dictionary_cache', {})
            config = Config(path, data)
            store = DictionaryCache(config.resolve(cache.get('path', 'Cache/dictionaries.sqlite3')))
            if args.clear_source_cache:
                count, files = store.delete_source(args.clear_source_cache)
                print(f'Removed {count} cached results and {files} archive files for {args.clear_source_cache}. '
                      'Local audio/image folders retained.')
                return 0
            count = store.delete_word(args.clear_cache, args.source)
            print(f'Removed {count} cached results for {args.clear_cache!r} ({args.source or "all sources"}). Local media files retained.')
            return 0
        if args.refresh_word is not None:
            return refresh_word(args.config, args.refresh_word, args.source, args.lexin_translation)
        if args.upgrade_cache:
            return upgrade_cache(args.config)
        if args.refresh_offline:
            return refresh_offline(args.config)
        if args.fetch_lexin:
            return fetch_lexin(args.config, args.fetch_lexin)
        config = load_config(args.config)
        if args.check:
            records, skipped = read_records(config)
            words = [row['Words'] for row in records]
            for item in skipped:
                print(f"SKIP Excel row {item['row']}: {item['message']}")
            print(f'Configuration OK: {len(words)} words. Sources: {", ".join(display_sources(config))}')
            return 0 if records else 1
        return run(config, database_only=args.database_only)
    except (ConfigError, OSError, ValueError, ImportError) as exc:
        print(f'Cannot run: {exc}. Check config.toml and requirements.txt.', file=sys.stderr)
        return 1
    except Exception as exc:
        print(f'Run failed: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
