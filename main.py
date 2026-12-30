"""Unified application. Edit config.toml, then run python main.py."""
import argparse
if __name__ == '__main__':  # The first run downloads the packages the imports below need.
    from app.first_run import ensure_packages
    ensure_packages()
from collections import Counter
import signal
from contextlib import nullcontext
from datetime import datetime
import html
import json
import os
from pathlib import Path
import sys
import threading
import time

from app.anki_exporter import display_sources, generate_anki_package, card_footer, row_back
from app.app_config import ConfigError, load_config
from app.sources import SOURCE_SPECS, SourceContext, dictionary_content, select_audio
from app.parallel import connection_error, word_pause
from app.console_report import NO_ENTRY, ConsoleReport, audio_line, concise, line, note, source_label
from app.exercises import (LOOKUP_KINDS, complete_gap, direction, exercise_audio, joined_rows, language_settings, lookup_records,
                           lookup_word, options, read_records, render_exercise, split_answers)
from app.anki_exporter import write_import_csv
from app import __version__ as VERSION


def read_words(config):
    return [record['Words'] for record in read_records(config)[0]]


def html_preview(rows, config):
    from app.anki_exporter import kind_box
    from app.card_style import read_style
    css = read_style(config.resolve(config.section('style')['file']))
    for font in (config.path.parent / 'fonts').glob('*'):
        if font.is_file():
            css = css.replace(f'url("{font.name}")', f'url("{font.resolve().as_uri()}")')
    cards = []
    audio_dir = config.audio_dir()
    for row in rows:
        front = row.get('FrontField', html.escape(row['Words']))
        if row.get('Kind') == 'type':
            front += '<div class="exercise-type-answer" dir="' + row['AnswerDirection'] + '"><input aria-label="Your answer" placeholder="Your answer"></div>'
        kind, back = row.get('Kind', 'normal'), row_back(row, config)
        front = '<div class="front">' + front + '</div>' if kind == 'normal' else kind_box(kind, front)
        cards.append('<article class="preview-card">' + front + '<hr>' + (back if kind == 'normal' else kind_box(kind, back)) + '</article>')
    output = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
    output += '<title>' + html.escape(config.section('anki')['deck_name']) + '</title><style>' + css + '</style><body>'
    import re
    body = re.sub(r'(<img[^>]+src=["\'])([^/"\']+)(["\'])', r'\1media/\2\3', ''.join(cards))
    body = re.sub(r'(<audio[^>]+src=["\'])([^/"\']+)(["\'])', lambda m: m[1] + html.escape((audio_dir / m[2]).as_uri(), quote=True) + m[3], body)
    body = re.sub(r'\[sound:([^\]]+)\]', lambda m: '<audio controls preload="none" src="' + html.escape((audio_dir / m[1]).as_uri(), quote=True) + '"></audio>', body)
    theme_script = '<script>const appearance=matchMedia("(prefers-color-scheme: dark)");function setTheme(){document.documentElement.dataset.theme=appearance.matches?"dark":"light";document.body.style.background=appearance.matches?"#202124":"#ffffff";}setTheme();appearance.addEventListener("change",setTheme);</script>'
    return output + body + theme_script + '</body></html>'


def write_xlsx(frame, path):
    """The table as a workbook with every value as text: "=..." is no formula, and characters a cell cannot hold are left out."""
    import pandas as pd
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    texts = lambda value: ILLEGAL_CHARACTERS_RE.sub('', value) if isinstance(value, str) else value
    with pd.ExcelWriter(path, engine='openpyxl') as writer:
        frame.apply(lambda column: column.map(texts)).to_excel(writer, index=False)
        for cells in writer.book.active.iter_rows(min_row=2):
            for cell in cells:
                if cell.data_type == 'f':
                    cell.data_type = 's'
    long = int(frame.apply(lambda column: column.map(lambda value: isinstance(value, str) and len(value) > 32767)).sum().sum())
    if long:
        print(f'  WARN  {long} text(s) are longer than an Excel cell can hold and are cut in the .xlsx file; '
              'the deck and the other files have them whole', flush=True)


def export_outputs(rows, config, stem, context, recovery=False):
    import pandas as pd
    rows = joined_rows(rows, config)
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
                write_xlsx(frame, temporary)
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


def retry_refused(retry_later, config, context, report, stop, rows=(), skip_empty=False):
    """End of a run: look up once more the dictionaries that failed for a word (HTTP 429 too many requests,
    a dropped connection ...), before the files are written. What still fails stays out of that card only (the
    word is kept) and is not saved, so the next run looks it up again. A word that turns out to be in no dictionary leaves
    rows, as in the run itself (skip_empty)."""
    if not retry_later:
        return
    context.skip_check = None  # These words are finished; Stop still works.
    print(f'\nTrying again {len(retry_later)} failed lookup(s) (too many requests, connection ...) ...', flush=True)
    for index, (row, name, word, number, entry) in enumerate(retry_later, 1):
        stop.check()
        earlier = [e for e in context.errors if e['word'] == word and e['source'] == name]
        context.errors[:] = [e for e in context.errors if e not in earlier]  # The second try's outcome replaces them.
        content, before, answered = '', len(context.errors), False
        try:
            with context.source_budget():
                found = dictionary_content(name, word, number, context)
            content, answered = found, not any(e['source'] == name and e['message'] != NO_ENTRY for e in context.errors[before:])
        except Exception as exc:
            context.issue(word, name, exc)
        if content:
            row[name] = content
            if row.get('Kind') == 'reverse':  # Its back is one field: make it again with this part.
                render_exercise(row, config)
            context.errors[:] = [e for e in context.errors if not (e['word'] == word and e['source'] == name)]
            report.counts[name]['FAIL'] -= 1
            report.counts[name]['OK'] += 1
            entry['sources'][name].update(status='OK', detail='found on the second try')
            line('✓', source_label(name), f'{word}: found on the second try')
        elif answered:  # The dictionary works again and does not have the word.
            if len(context.errors) == before:
                context.issue(word, name, NO_ENTRY)
            report.counts[name]['FAIL'] -= 1
            report.counts[name]['EMPTY'] += 1
            entry['sources'][name].update(status='EMPTY', detail=NO_ENTRY, not_found=True)
            line('–', source_label(name), f'{word}: not in this dictionary (second try)')
            if (skip_empty and not row.get('Meaning') and any(kept is row for kept in rows)
                    and all(source['status'] == 'EMPTY' for source in entry['sources'].values())):
                rows[:] = [kept for kept in rows if kept is not row]
                hint = did_you_mean(context, word)
                context.issue(word, 'not_found', 'Left out of the deck: no dictionary has this word' + hint)
                line('✗', 'Left out', 'no dictionary has this word, so no card is made' + hint)
                entry.update(saved=False, note='Not found; left out' + hint)
        else:
            if not any(e['word'] == word and e['source'] == name for e in context.errors):
                context.errors.extend(earlier)
            line('!', source_label(name), f'{word}: failed again; the card has no {source_label(name)} part, '
                                          'looked up again next run')
        if index < len(retry_later) and not getattr(context, 'last_cache_hit', False):
            time.sleep(word_pause(config))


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


def direct_answers(row, number, context, config):
    """Fill a direct card's answers, from its Answer cell or else the saved Lexin words, and their recordings. False
    when there is no answer, so no card."""
    from app.answers import saved_answers
    from app.lexin_scraper import split_lookup
    found = row.pop('FoundAnswers', None)
    if not row['Answer']:
        try:
            row['Answer'] = '; '.join(found or saved_answers(config, row['Words']))
        except ValueError as exc:
            context.issue(row['Words'], 'direct', exc)
            line('✗', 'Left out', str(exc))
            return False
        line('✓', 'Answers', row['Answer'] + ' · from the saved Lexin words')
    row['Sounds'] = []
    for answer in split_answers(row['Answer']):
        sound = ''
        if config.section('audio')['enabled'] and options(config, 'direct')['audio']:
            try:
                with context.source_budget():
                    sound = select_audio(split_lookup(answer, config.section('language')['source'])[0], number, context, spoken=answer)
            except Exception as exc:
                context.issue(answer, 'audio', exc)
        row['Sounds'].append(sound)
    row['Sound'] = ' '.join(filter(None, row['Sounds']))
    return True


def output_stem(config, now=None):
    """Input workbook name first, then the prefix and timestamp."""
    import re
    source = re.sub(r'[^\w-]+', '_', config.resolve(config.section('input')['file']).stem).strip('_') or 'input'
    stamp = (now or datetime.now()).strftime('%Y-%m-%d_%H-%M-%S_%f')
    return f"{source}_{config.section('output')['filename_prefix']}_{stamp}"


def language_mismatch(config, records):
    """Why no dictionary would be asked: every enabled one is for another language.source (Oxford with
    "no"). '' when a dictionary fits, none is enabled, or there are only exercise rows."""
    language = config.section('language')['source']
    requested = [name for name, options in config.section('sources').items() if options['enabled']]
    if display_sources(config) or not requested or not any(r['Kind'] in LOOKUP_KINDS for r in records):
        return ''
    needs = ', '.join(f'{name} needs {"/".join(SOURCE_SPECS[name].languages)}' for name in requested)
    return (f'No enabled dictionary works with language.source = "{language}" ({needs}). Change language.source '
            '(settings window: Languages page) or enable a dictionary for this language; otherwise every card would be empty')


def run(config, context_factory=SourceContext, database_only=False):
    """Look the Excel words up and write the deck and other output.formats. database_only: look every word
    up exactly the same way (results go to the dictionary database as usual) but write no deck or other
    files, only the run report and the error list; exercise rows are skipped (they are not looked up)."""
    records, input_skips = read_records(config)
    mismatch = language_mismatch(config, records)
    if mismatch:
        raise ConfigError(mismatch)
    from app.answers import from_words, word_meaning
    # Direct cards that give only the word are looked up too, for their meaning.
    cards, records = records, lookup_records(from_words(records, config))  # Several words in one reverse card are looked up one by one.
    words, active = [lookup_word(record) for record in records], display_sources(config)
    for skipped_row in input_skips:
        print(f"SKIP Excel row {skipped_row['row']}: {skipped_row['message']}", flush=True)
    from app.run_summary import print_summary, summary_rows
    print(f'Anki Card Generator V{VERSION}', flush=True)
    print_summary(summary_rows(config, cards, database_only))
    limit = config.section('runtime').get('source_timeout_seconds', 30)
    print(f'Source time budget: {limit}s' if limit else 'Source time budget: disabled', flush=True)
    if database_only:
        print('Database only: the words are looked up and saved in the dictionary database; no deck or other '
              'files are made, only the run report.', flush=True)
    stem = output_stem(config) + ('_database' if database_only else '')
    from app.parallel import (LiveProxies, Prefetcher, apply_proxy, requested_workers, shown_proxy, switch_proxy,
                              worker_count, worker_proxy)
    workers = worker_count(config)
    if workers > 1 and not config.data.get('dictionary_cache', {}).get('enabled', True):
        print('Parallel lookups need the dictionary cache (dictionary_cache.enabled); looking words up one at a time.',
              flush=True)
        workers = 1
    if workers > 1:
        print(f'Parallel lookups: {workers} (helpers look the next words up ahead and save them)', flush=True)
        others = [name for name in active if name != 'lexin']
        if others:
            print('WARN  parallel lookups also query ' + ', '.join(others) + '; these sites may block fast lookups, '
                  'so runtime.parallel_lookups = 1 is safer while they are on.', flush=True)
    rows, context = [], apply_proxy(context_factory(config), worker_proxy(config, 0))
    if database_only:
        context.copy_to_anki = False  # No deck is made: nothing goes to Anki's media folder.
    live_proxies = LiveProxies(config)  # Worker proxies saved in the settings GUI during the run.
    if context.proxy:
        print(f'Proxy (worker 1): {shown_proxy(context.proxy)}', flush=True)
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
    prefetcher = None
    normal = [(number, lookup_word(record)) for number, record in enumerate(records, 1) if record['Kind'] in LOOKUP_KINDS]
    position = {number: index for index, (number, _) in enumerate(normal)}
    if config.data.get('dictionary_cache', {}).get('enabled', True) and normal and active:
        def prefetch(helper, number, word):
            fresh = found = False
            helper.lookup_failed = False  # A dictionary itself failed (not images, a table or a recording).
            for name in active:
                helper.definitely_absent = False
                before = len(helper.errors)
                try:
                    with helper.source_budget():
                        content = dictionary_content(name, word, number, helper)
                except Exception as exc:  # The run looks it up again; only a connection problem counts here.
                    if connection_error(exc) and not helper.lookup_failed:
                        helper.lookup_failed = str(exc) or type(exc).__name__
                    raise
                found = bool(content) or found
                failed = [e for e in helper.errors[before:] if e['source'] == name]
                if not content and failed and not helper.lookup_failed:
                    helper.lookup_failed = failed[0]['message'] or 'failed'
                fresh = fresh or not (getattr(helper, 'last_cache_hit', False) or getattr(helper, 'last_offline', False))
            if found and config.section('audio')['enabled'] and options(config, records[number - 1]['Kind'])['audio']:
                # The headword recording too, so the run finds it in the Audio folder and needs no pause.
                downloads = getattr(helper, 'audio_downloads', 0)
                with helper.source_budget():
                    select_audio(word, number, helper, spoken=front_word(word, config))
                fresh = fresh or getattr(helper, 'audio_downloads', 0) != downloads
            return fresh
        prefetcher = Prefetcher(config, normal, prefetch, context_factory, workers)
    completed = 0  # Records the run is through with, in their order.
    retry_later = []  # (row, source, word, number, report entry): a dictionary failed (HTTP 429, connection ...).
    try:
        with keep_awake, StopRequest() as stop:
            context.skip_check = stop.check_skip
            context.stop_check = stop.check  # Also during a wait after HTTP 429.
            for number, record in enumerate(records, 1):
                completed = number - 1
                stop.check()
                stop.skip_done()  # A Skip that came after the previous word finished has nothing left to skip.
                word = lookup_word(record)  # For a reverse card the word in Answer; its front asks the meaning.
                if prefetcher is not None:
                    prefetcher.resize(requested_workers(prefetcher.count))  # The GUI can change it during the run.
                proxy = live_proxies.proxy(0)
                if proxy != getattr(context, 'proxy', ''):
                    switch_proxy(context, proxy)
                    print(f'  Worker 1: new connection ({shown_proxy(proxy)})', flush=True)
                print(f'\n[{number}/{len(words)}] {word}' + ('  (direct)' if record.get('FromWord') else f'  (reverse: {record["Words"]})' if record['Kind'] == 'reverse' else ''),
                      flush=True)
                report.word(number, word, record['Kind'])
                if record.get('FromWord') and report.words:
                    report.words[-1]['from_word'] = True
                errors_before, rows_before = len(context.errors), len(rows)
                try:
                    row = {**record, **{name: '' for name in SOURCE_SPECS}, 'Info': card_footer(record, config)}
                    if row['Kind'] not in LOOKUP_KINDS and database_only:
                        line('»', 'Skipped', f'{row["Kind"]} exercise: nothing to look up (database only)')
                        report.skip('Exercise row (database only)')
                        continue
                    if row['Kind'] not in LOOKUP_KINDS:
                        previous = len(context.errors)
                        downloads = getattr(context, 'audio_downloads', 0)
                        row['Sound'] = ''
                        if row['Kind'] == 'direct':
                            if not direct_answers(row, number, context, config):
                                report.skip('No answer found; left out')
                                continue
                        elif config.section('audio')['enabled'] and options(config, row['Kind'])['audio']:
                            text = word if row['Kind'] == 'listen' else row['Answer']
                            if row['Kind'] == 'gap':
                                text = complete_gap(word, row['Answer'])
                            try:
                                with context.source_budget():
                                    row['Sound'] = exercise_audio(text, language_settings(config)[1], context)
                            except Exception as exc:
                                context.issue(word, 'google_tts', exc)
                        report.audio(row['Sound'])
                        for issue in audio_line(row['Sound'], context.errors[previous:], config.section('audio')['enabled']
                                                and options(config, row['Kind'])['audio']):
                            note(issue)
                        if row['Kind'] == 'listen' and not row['Sound']:
                            context.issue(word, 'listen', 'Skipped: listening card has no audio')
                            line('✗', 'Left out', 'a listening card needs a recording')
                            report.skip('Listening card has no audio')
                            continue
                        rows.append(render_exercise(row, config))
                        line('✓', 'Card added', f'{row["Kind"]} exercise')
                        every = config.section('output')['autosave_every']
                        if every and number % every == 0 and not database_only:
                            _, failed = export_outputs(rows, config, stem + '_recovery', context, recovery=True)
                            recovery_failures.extend(failed)
                        if number < len(words) and (row['Kind'] != 'direct' or getattr(context, 'audio_downloads', 0) != downloads):
                            time.sleep(word_pause(config))  # Not after a direct card that only used saved recordings.
                        continue
                    rows.append(row)
                    worker_one = f'worker 1 ({shown_proxy(context.proxy)})'
                    context.worker_label = worker_one if prefetcher is not None and prefetcher.count > 1 else ''
                    pending = prefetcher.claim(position[number]) if prefetcher is not None else None
                    while pending is not None and not pending.is_set():  # A helper is looking it up now:
                        stop.check(skip=True)  # meanwhile the run looks the next free word up itself.
                        if not prefetcher.help_once(context):
                            pending.wait(0.25)
                    helper = prefetcher.helper_of(position[number]) if prefetcher is not None else ''
                    fresh = False  # A dictionary was asked for this word (else: no pause before the next one).
                    for name in active:
                        stop.check(skip=True)
                        started = time.monotonic()
                        previous = len(context.errors)
                        context.definitely_absent = False
                        try:
                            with context.source_budget():
                                row[name] = dictionary_content(name, word, number, context)
                            asked = not (getattr(context, 'last_cache_hit', False) or getattr(context, 'last_offline', False))
                            fresh = fresh or asked
                            # Where the answer came from, in words: saved before, a helper just now, ...
                            how = ('dictionary unreachable · built from saved forms, not saved'
                                   if getattr(context, 'store_skipped', False) and getattr(context, 'last_offline', False)
                                   else 'Lexin had no match · built from saved entries' if getattr(context, 'last_lexin_missed', False)
                                   else 'built from saved entries (no lookup)' if getattr(context, 'last_offline', False)
                                   else f'looked up just now by {helper}' if helper and not asked
                                   else 'saved before this run' if not asked
                                   else f'looked up now by {worker_one}' if prefetcher is not None and prefetcher.count > 1
                                   else 'looked up now')
                            if not row[name]:
                                if len(context.errors) == previous:
                                    context.issue(word, name, NO_ENTRY)
                                failed = any(error['source'] == name for error in context.errors[previous:]
                                             if error['message'] != NO_ENTRY)
                                report.source(name, 'FAIL' if failed else 'EMPTY', started,
                                              context.errors[-1]['message'],
                                              cached=getattr(context, 'last_cache_hit', False),
                                              not_found=not failed and (getattr(context, 'last_not_found', False)
                                                                        or getattr(context, 'definitely_absent', False)),
                                              how=how)
                            else:
                                report.source(name, 'OK', started, cached=getattr(context, 'last_cache_hit', False)
                                              or getattr(context, 'last_offline', False), how=how)
                                for issue in context.errors[previous:]:
                                    note(issue)
                        except Exception as exc:
                            fresh = True  # The site was asked (and failed): still pause before the next word.
                            context.issue(word, name, exc)
                            row[name] = ''
                            report.source(name, 'FAIL', started, context.errors[-1]['message'])
                    stop.check(skip=True)
                    statuses = [source['status'] for source in report.words[-1]['sources'].values()] if report.words else []
                    left_out = bool(skip_empty and active and statuses and all(status == 'EMPTY' for status in statuses)
                                    and not row.get('Meaning'))  # Errors are not "not found": those words stay.
                    no_front = bool(row.get('FromWord') and not left_out and 'FAIL' not in statuses and not database_only
                                    and not word_meaning(row, config))  # Found, but without a translation to ask.
                    left_out = left_out or no_front
                    previous = len(context.errors)
                    downloads = getattr(context, 'audio_downloads', 0)
                    if left_out:  # No recording for a word that is not in the deck.
                        row['Sound'] = ''
                    else:
                        try:
                            with context.source_budget():
                                row['Sound'] = (select_audio(word, number, context, spoken=front_word(word, config))
                                                if options(config, row['Kind'])['audio'] else '')
                        except Exception as exc:
                            context.issue(word, 'audio', exc)
                            row['Sound'] = ''
                    fresh = fresh or getattr(context, 'audio_downloads', 0) != downloads
                    report.audio(row['Sound'])
                    warnings = context.errors[previous:]
                    if not left_out:  # A word left out needs no recording; its last line says why.
                        warnings = audio_line(row['Sound'], warnings, config.section('audio')['enabled']
                                              and options(config, row['Kind'])['audio'])
                    for issue in warnings:
                        note(issue)
                    row['FrontField'] = f'<span dir="{direction(config.section("language")["source"])}">' + html.escape(front_word(word, config)) + '</span>' + (' ' + row['Sound'] if row['Sound'] else '')
                    normal_options = options(config, 'normal')
                    if row['Kind'] == 'reverse':
                        render_exercise(row, config)
                    elif normal_options['title'] or normal_options['instruction']:
                        qlang, alang = language_settings(config)
                        from app.exercises import language_name
                        hint = normal_options['instruction'].format(question_language=language_name(config, qlang), answer_language=language_name(config, alang))
                        row['FrontField'] = '<div class="gt-title">' + html.escape(normal_options['title']) + '</div><div class="exercise-instruction">' + html.escape(hint) + '</div>' + row['FrontField']
                    if no_front:
                        rows.remove(row)
                        reason = 'the enabled dictionaries give no meaning for the front; write it in Meaning'
                        context.issue(word, 'direct', 'Left out of the deck: ' + reason)
                        line('✗', 'Left out', reason)
                        report.skip('No meaning for the front; left out')
                    elif left_out:
                        rows.remove(row)
                        hint = did_you_mean(context, word)
                        context.issue(word, 'not_found', 'Left out of the deck: no dictionary has this word' + hint)
                        line('✗', 'Left out', 'no dictionary has this word, so no card is made' + hint)
                        report.skip('Not found; left out' + hint)
                    else:
                        failed = [n for n, s in report.words[-1]['sources'].items() if s['status'] == 'FAIL'] if report.words else []
                        if failed:  # The word stays; the missing dictionary is never saved as "not found".
                            line('!', 'Saved' if database_only else 'Card added',
                                 'without ' + ', '.join(source_label(n) for n in failed) + ' · tried again at the end of this run')
                            retry_later.extend((row, n, word, number, report.words[-1]) for n in failed)
                        else:
                            line('✓', 'Saved' if database_only else 'Card added',
                                 'in the dictionary database' if database_only else '')
                    every = config.section('output')['autosave_every']
                    if every and number % every == 0 and not database_only:
                        _, autosave_failures = export_outputs(rows, config, stem + '_recovery', context, recovery=True)
                        recovery_failures.extend(autosave_failures)
                except SkipWord:
                    del rows[rows_before:]
                    context.errors[errors_before:] = [{'word': word, 'source': 'skipped', 'message': 'Skipped by the user'}]
                    line('»', 'Skipped', 'by you; this word is not saved')
                    report.skip('Skipped by the user')
                    stop.skip_done()
                    continue
                if number < len(words) and fresh:  # Only after asking a site; saved results need no pause.
                    time.sleep(word_pause(config))
            completed = len(records)
            retry_refused(retry_later, config, context, report, stop, rows, skip_empty)
    except KeyboardInterrupt:
        interrupted = True
        print('Stopped; saving completed and partial words.', flush=True)
    except Exception as exc:
        fatal = True
        context.issue('', 'runtime', exc)
        print('Run stopped; saving available words: ' + concise(exc), flush=True)
    finally:
        context.skip_check = context.stop_check = None  # Saving the files is not a word to skip.
        if prefetcher is not None:
            prefetcher.close()
        try:
            context.close()
        except Exception as exc:
            context.issue('', 'cleanup', exc)
    if ((interrupted or fatal) and rows and 'Sound' not in rows[-1] and not rows[-1].get('Meaning')
            and not any(rows[-1].get(name) for name in active)):  # Stopped before any dictionary had answered:
        rows.pop()  # a card without content would replace a good one in Anki.
        report.skip('Stopped before it was looked up')
    for row in rows:
        row.setdefault('Sound', '')
        if row['Kind'] == 'reverse' and 'Identity' not in row:  # Stopped during this word's lookups.
            render_exercise(row, config)
        row.setdefault('FrontField', html.escape(row['Words']))
    for row in [] if database_only else [row for row in rows if row.get('FromWord') and not row['Words'].strip()]:
        rows.remove(row)  # Its dictionary failed, also at the second try: no meaning for the front.
        for entry in report.words:
            if entry['word'] == row['Answer'] and entry.get('from_word'):  # Not a reverse row with the same word.
                entry.update(saved=False, note='No meaning for the front; left out')
        context.issue(row['Answer'], 'direct', 'Left out of the deck: no meaning was found for the front; run it again')
        print(f'  Left out: {row["Answer"]} (its meaning could not be looked up; run it again)', flush=True)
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
    if paths and not database_only:
        mark_last_row(config, records, completed, {number for _, _, _, number, _ in retry_later}, interrupted or fatal)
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


def mark_last_row(config, records, completed, failing, partial):
    """Remember the last row this run made a card of (app.input_progress; coloured in the workbook with
    input.mark_last_row), so the next run can start below it. A stopped run in random order has no last row, and the
    words it stopped at because their dictionary failed do not count. Never makes the run fail: the deck is saved."""
    if partial:
        if config.section('input').get('order', 'excel') == 'random':
            print('  A run in random order was stopped, so there is no last row to continue from.', flush=True)
            return
        while completed in failing:
            completed -= 1
    if not completed:
        return
    from app.input_progress import remember
    # A direct card may also have answers from a row further down; a stopped run did not do the rows in between.
    row, word = max((item['LastRow'] if 'LastRow' in item and not partial else (item['InputRow'], item['Words'])
                     for item in records[:completed]), key=lambda place: place[0])
    try:
        text = remember(config, row, word)
    except Exception as exc:
        text = f'WARN  The last row done ({row}) could not be remembered: {concise(exc)}'
    encoding = getattr(sys.stdout, 'encoding', None) or 'utf-8'
    print(text.encode(encoding, 'replace').decode(encoding), flush=True)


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
    # Base words only (hus, not husene): an inflected form shows its base word's entry, which the run
    # then finds saved (or answers offline from the form index), so fetching the forms is not needed.
    rows = store.search(source='lexin', limit=10_000_000)['rows']
    done = {row['word'].casefold() for row in rows if row['translation'] == translation}
    setting = config.section('sources')['lexin'].get('variant', 'bokmal')
    variants = {'bokmal', 'nynorsk'} if setting == 'both' else {setting}
    words = list(dict.fromkeys(item['word'] for item in store.base_words()
                               if item['variants'] & variants and 'english' in item['translations']
                               and translation not in item['translations'] and item['word'].casefold() not in done))
    if not words:
        print(f'Every base word saved from Lexin is already saved in Lexin {translation.title()}.')
        return 0
    config.data['sources']['lexin']['translation'] = translation
    print(f'Saving {len(words)} base words in Lexin {translation.title()} (text only) ...', flush=True)

    def fetch(lookup, word):
        item = lookup.word(word, sources=['lexin'], audio=False).source('lexin')
        return item.status, item.message, item.cached

    code, counts = fetch_each(config, words, fetch)
    if code:
        return code
    print(f'Done: {counts["ok"]} saved, {counts["empty"]} not in Lexin {translation.title()}, {counts["fail"]} failed.', flush=True)
    return 0 if not counts['fail'] else 1


def fetch_lexin_audio(config_path, which, limit=None):
    """Lexin's own recordings for the inflection tables already saved. which: missing (forms with no
    recording), input (the words of the input file, Google's recordings replaced too) or all. limit: stop
    choosing words after about this many forms. A form Lexin does not give keeps what it has; a later start
    goes on where this one stopped."""
    from app import api
    from app.dictionary_cache import DictionaryCache
    from app.lexin_scraper import fetch_form_audio, split_lookup
    config = load_config(config_path, check_files=which == 'input')
    if not config.data.get('dictionary_cache', {}).get('enabled', True):
        print('The dictionary cache is disabled; there are no saved tables.')
        return 1
    if 'lexin' not in api.enabled_sources(config):
        print('Lexin is not enabled in config.toml (and the source language must be Norwegian).')
        return 1
    store = DictionaryCache(config.resolve(config.data['dictionary_cache']['path']))
    setting = config.section('sources')['lexin'].get('variant', 'bokmal')
    words = None
    if which == 'input':
        words = {split_lookup(record['Answer'] if record['Kind'] == 'reverse' else record['Words'], 'no')[0]
                 for record in lookup_records(read_records(config)[0]) if record['Kind'] in LOOKUP_KINDS}
    found = store.lexin_forms(('bokmal', 'nynorsk') if setting == 'both' else (setting,), which == 'missing', words)
    items, total = {}, 0
    for key, item in sorted(found.items()):
        if limit is not None and total >= limit:
            break
        items[key] = item
        total += sum(len(forms) for forms in item['forms'].values())
    if not items:
        print('Every form already has a recording.' if which == 'missing' else
              'Every form already has a Lexin recording.')
        return 0
    from app.search_index import back_up
    backup = store.path.with_name(f'{store.path.stem}.before-lexin-audio{store.path.suffix}')
    if not backup.exists():
        print(f'Backing up {store.path.name} to {backup.name} (once) ...', flush=True)
        back_up(store.path, backup)
    print(f'Fetching Lexin recordings: {total} forms of {len(items)} words ...', flush=True)
    tally, lock = Counter(), threading.Lock()

    def fetch(lookup, key):
        context, tried = lookup._context, Counter()
        for language, forms in items[key]['forms'].items():
            with context.page() as page:
                sounds, failed = fetch_form_audio(items[key]['word'], forms, page, context.audio_dir, language,
                                                  context.timeout, context.register_audio)
            store.set_form_sounds(key, language, sounds, context.audio_dir)
            tried.update(saved=len(sounds), missed=len(failed), absent=len(forms) - len(sounds) - len(failed))
        with lock:
            tally.update(tried)
        status = 'ok' if tried['saved'] else 'fail' if tried['missed'] else 'empty'
        return status, f'Lexin gave none of {tried["missed"]} recordings', False

    code, counts = fetch_each(config, list(items), fetch)
    print(f'{"So far" if code else "Done"}: {tally["saved"]} recordings saved, {tally["missed"]} not given, '
          f'{tally["absent"]} without a play button in Lexin; {counts["fail"]} words failed.', flush=True)
    return code or (1 if counts['fail'] else 0)


def fetch_each(config, words, fetch):
    """fetch(lookup, word) -> (status, message, cached) for every word, on the configured parallel workers and
    proxies. Returns (exit code, words by status); 2 when stopped, 1 when no connection works."""
    from app import api
    from app.parallel import (LiveProxies, WorkerHealth, apply_proxy, requested_workers, shown_proxy, switch_proxy,
                              worker_count)
    from app.sources import SourceContext
    workers = worker_count(config)
    if workers > 1:
        print(f'Parallel lookups: {workers}', flush=True)
    counts, lock = Counter(), threading.Lock()
    state = {'next': 0, 'done': 0, 'failed_in_row': 0, 'count': workers, 'unreachable': False}
    halt = threading.Event()
    live_proxies = LiveProxies(config)  # Worker proxies saved in the settings GUI during the run.
    health = WorkerHealth()  # A worker whose words keep failing rests; the others go on.
    again, retried = [], set()  # (word, worker) a failing worker dropped: another worker tries it once more.

    def work(number):
        proxy = live_proxies.proxy(number)
        factory = lambda c: apply_proxy(SourceContext(c), proxy)
        word = None  # The word this worker has taken and not counted yet.
        try:
            with api.Lookup(config, context_factory=factory) as lookup:
                lookup._context.lexin_text_only = True  # No new recordings: the Norwegian ones are shared.
                lookup._context.stop_event = halt  # Stop waiting after HTTP 429 when the run halts.
                if number or proxy:
                    print(f'  Worker {number + 1} started ({shown_proxy(proxy)})', flush=True)
                while not halt.is_set():
                    if number >= state['count']:  # Fewer workers asked for: close its browser (frees memory).
                        print(f'  Worker {number + 1} closed', flush=True)
                        closed.add(number)
                        return
                    now = live_proxies.proxy(number)  # Saved in the settings GUI during the run.
                    if now != getattr(lookup._context, 'proxy', ''):
                        switch_proxy(lookup._context, now)
                        print(f'  Worker {number + 1}: new connection ({shown_proxy(now)})', flush=True)
                    if health.resting(number):
                        if state['done'] >= len(words):
                            return
                        halt.wait(2)
                        continue
                    with lock:
                        other = next((item for item in again if item[1] != number), None)
                        alone = health.available(range(state['count'])) == [number]  # Nobody else can take it.
                        if other is not None or (again and state['next'] >= len(words) and alone):
                            other = other or again[0]
                            again.remove(other)
                            word = other[0]
                        elif state['next'] < len(words):
                            word = words[state['next']]
                            state['next'] += 1
                        elif state['done'] >= len(words):
                            return
                        else:  # Others still have words that may come back here.
                            word = None
                    if word is None:
                        halt.wait(0.5)
                        continue
                    try:
                        status, message, cached = fetch(lookup, word)
                    except Exception as exc:
                        status, message, cached = 'fail', str(exc), False
                    proxy_now = getattr(lookup._context, 'proxy', '')
                    health.record(number, status != 'fail', concise(message) if status == 'fail' else '',
                                  proxy_now, range(state['count']))
                    with lock:
                        if status == 'fail' and word not in retried:  # Once more, by another worker if there is one.
                            retried.add(word)
                            again.append((word, number))
                            print(f'  {word}: tried again later ({concise(message)})', flush=True)
                        else:
                            counts[status] += 1
                            state['done'] += 1
                            print(f"[{state['done']}/{len(words)}] {status.upper():<5} {word}"
                                  + (f' | {concise(message)}' if status == 'fail' else ''), flush=True)
                        state['failed_in_row'] = state['failed_in_row'] + 1 if status == 'fail' else 0
                        # Only when no connection works: a worker with a dead proxy fails fast while the
                        # others still save words.
                        if state['failed_in_row'] >= MAX_FAILS_IN_ROW and health.all_failing(range(state['count'])):
                            state['unreachable'] = True
                            halt.set()
                    word = None
                    if not cached:
                        halt.wait(word_pause(config))
        except Exception as exc:
            health.retire(number)  # The others no longer wait for it (nor for words only it could retry).
            with lock:
                if word is not None:  # Taken but not finished: another worker does it.
                    again.append((word, number))
            print(f'  Worker {number + 1} stopped: {concise(exc)}', flush=True)

    threads, closed = {}, set()
    try:
        with StopRequest() as stop:
            while True:
                stop.check()
                state['count'] = requested_workers(state['count'])
                for number in range(state['count']):
                    if number not in threads or (number in closed and not threads[number].is_alive()
                                                 and (state['next'] < len(words) or again) and not halt.is_set()):
                        closed.discard(number)  # A closed worker can be asked for again.
                        threads[number] = threading.Thread(target=work, args=(number,), daemon=True)
                        threads[number].start()
                if not any(thread.is_alive() for thread in threads.values()):
                    break
                time.sleep(0.25)
    except KeyboardInterrupt:
        halt.set()
        for thread in threads.values():
            thread.join(120)
        print(f"Stopped after {state['done']} of {len(words)} words; start again to go on.", flush=True)
        return 2, counts
    if state['unreachable']:
        print(f'Stopped: {MAX_FAILS_IN_ROW} words failed in a row on every connection, so Lexin cannot be reached '
              '(is the internet connected?). Failed words are not saved; start again later to go on.', flush=True)
        return 1, counts
    return 0, counts


def refresh_word(config_path, word, source=None, translation=None):
    """Fetch one word again now and put the new results in place of its cached ones (all settings variants). What
    cannot be fetched keeps its saved result. translation (Lexin only): just that Lexin language."""
    from app import api
    from app.dictionary_cache import DictionaryCache
    word = word.strip()
    if not word:
        raise ConfigError('--refresh-word word must not be blank')
    config = load_config(config_path, check_files=False)  # No workbook needed for one word.
    config.data['sources'].get('lexin', {})['offline_forms'] = False  # "Look it up again" means ask Lexin.
    cache = config.data['dictionary_cache']
    store = DictionaryCache(config.resolve(cache['path']))
    if translation:
        config.data['sources'].setdefault('lexin', {})['translation'] = translation
        saved = [(row['key'], 'lexin') for row in store.search(word, 'lexin', limit=10_000)['rows']
                 if row['word'] == word and row['translation'] == translation]
    else:
        saved = store.word_keys(word, source)
    enabled = api.enabled_sources(config)
    names = [source] if source else enabled
    if source and source not in enabled:
        print(f'{source} is not enabled in config.toml; turn it on to look the word up again. Nothing was changed.')
        return 0
    if not cache.get('enabled', True):
        print('The dictionary cache is disabled, so the new result is not saved.')
    print(f'Looking up {word!r}: {", ".join(names)}', flush=True)
    cache['refresh'] = True  # Ask the dictionaries, whatever is saved.
    written, own_cache = {}, None  # Dictionary -> keys saved now.
    with api.Lookup(config) as lookup:
        own_cache = getattr(getattr(lookup, '_context', None), 'dictionary_cache', None)
        if own_cache is not None:
            put = own_cache.put

            def record(key, name, *values):
                put(key, name, *values)
                written.setdefault(name, set()).add(key)
            own_cache.put = record
        result = lookup.word(word, sources=names, audio=False)
    # The old results go only where a new one took their place.
    done = {item.name for item in result.sources if (item.name in written if own_cache is not None
                                                     else item.status != 'fail' and cache.get('enabled', True))}
    removed = store.delete_keys([key for key, name in saved if name in done and key not in written.get(name, ())])
    removed += sum(name in done and key in written.get(name, ()) for key, name in saved)
    print(f'Removed {removed} cached results for {word!r} ({source or "all sources"}).', flush=True)
    kept = sorted({name for _, name in saved if name in names and name not in done})
    if kept:
        print(f'Kept the saved result of {", ".join(kept)}: no new one could be saved.', flush=True)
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
                       help="Look one word up again now (enabled dictionaries) and replace its cached results")
    modes.add_argument('--refresh-offline', action='store_true',
                       help='Look up every answer built offline from saved entries again in Lexin')
    modes.add_argument('--fetch-lexin', metavar='LANGUAGE', choices=['persian', 'ukrainian'],
                       help='Save the words saved from Lexin (English) in Lexin Persian or Ukrainian too (text only)')
    modes.add_argument('--fetch-lexin-audio', metavar='WHICH', choices=['missing', 'input', 'all'],
                       help="Lexin's own recordings for the saved inflection tables: missing (forms without any), "
                            "input (the input file's words, Google's replaced too) or all")
    modes.add_argument('--upgrade-cache', action='store_true',
                       help='Store saved Lexin entries once and compressed (a backup is made first)')
    modes.add_argument('--split-audio', action='store_true',
                       help='Move the recordings in the shared audio folder into one subfolder per database')
    modes.add_argument('--build-search-index', action='store_true',
                       help='Build the Dictionary page search index in every database of the database folder '
                            '(a backup copy of each is made first)')
    modes.add_argument('--pack-audio', action='store_true',
                       help='Keep the recordings of each database\'s audio folder inside that database too, so the '
                            'database file alone holds them (the folders are left as they are)')
    modes.add_argument('--export-styles', action='store_true',
                       help='Write every card style whole into "Styles/For Anki", to paste into Anki by hand')
    modes.add_argument('--setup', nargs='?', const='all', choices=['all', 'packages', 'browser'],
                       help='Download what the program needs and does not have yet: Python packages and the browser')
    modes.add_argument('--gui', action='store_true', help='Open the settings window for config.toml')
    parser.add_argument('--dry-run', action='store_true', help='With --split-audio, only show what would move')
    parser.add_argument('--limit', type=int, metavar='N', help='With --fetch-lexin-audio, about this many forms')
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
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='replace')  # A console without ✓ / ♪ shows '?' instead of failing.
        except (AttributeError, ValueError):
            pass
    if args.source and args.clear_cache is None and args.refresh_word is None:
        parser.error('--source requires --clear-cache or --refresh-word')
    if args.database_only and (args.check or args.gui or args.clear_cache is not None or args.clear_source_cache
                               or args.setup or args.refresh_word is not None or args.refresh_offline or args.fetch_lexin or args.fetch_lexin_audio
                               or args.upgrade_cache or args.split_audio or args.build_search_index or args.pack_audio):
        parser.error('--database-only is a kind of run; it cannot be combined with another mode')
    if args.limit is not None and (not args.fetch_lexin_audio or args.limit < 1):
        parser.error('--limit requires --fetch-lexin-audio and a number above 0')
    if args.dry_run and not args.split_audio:
        parser.error('--dry-run requires --split-audio')
    if args.lexin_translation and (args.refresh_word is None or args.source != 'lexin'):
        parser.error('--lexin-translation requires --refresh-word and --source lexin')
    if hasattr(signal, 'SIGBREAK'):
        # The GUI's Stop button sends Ctrl+Break on Windows; treat it like Ctrl+C so finished words are saved.
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    try:
        if args.setup:
            from app.first_run import setup
            with StopRequest() as stopping:
                return setup(args.setup, lambda: stopping.requested or bool(stopping.file and stopping.file.exists()))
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
        if args.export_styles:
            from app.card_style import export_styles
            for path in export_styles(args.config.resolve().parent / 'Styles'):
                print(f'Saved: {path}')
            return 0
        if args.refresh_word is not None:
            return refresh_word(args.config, args.refresh_word, args.source, args.lexin_translation)
        if args.upgrade_cache:
            return upgrade_cache(args.config)
        if args.split_audio:
            from app.audio_split import split_audio
            split_audio(load_config(args.config, check_files=False), dry_run=args.dry_run)
            return 0
        if args.pack_audio:
            from app import search_index
            from app.app_config import database_audio_dir
            from app.dictionary_cache import DictionaryCache
            config = load_config(args.config, check_files=False)
            root = config.resolve(config.section('audio')['directory'])
            for path in search_index.databases(config.resolve(
                    config.data.get('dictionary_cache', {}).get('path') or 'Cache/dictionaries.sqlite3')):
                folder = database_audio_dir(root, path)
                if not folder.is_dir():
                    continue
                print(f'{path.name}: keeping the recordings of {folder} ...', flush=True)
                added, kept, skipped = DictionaryCache(path).pack_sounds(folder, log=lambda t: print(t, flush=True))
                print(f'{path.name}: {added} recordings added, {kept} already kept'
                      + (f', {skipped} files left out (not MP3)' if skipped else ''), flush=True)
            return 0
        if args.build_search_index:
            from app import search_index
            config = load_config(args.config, check_files=False)
            for path in search_index.databases(config.resolve(
                    config.data.get('dictionary_cache', {}).get('path') or 'Cache/dictionaries.sqlite3')):
                print(f'{path.name}: {search_index.build(path)} entries indexed', flush=True)
            return 0
        if args.refresh_offline:
            return refresh_offline(args.config)
        if args.fetch_lexin_audio:
            return fetch_lexin_audio(args.config, args.fetch_lexin_audio, args.limit)
        if args.fetch_lexin:
            return fetch_lexin(args.config, args.fetch_lexin)
        config = load_config(args.config)
        if args.check:
            from app.run_summary import print_summary, summary_rows
            records, skipped = read_records(config)
            for item in skipped:
                print(f"SKIP Excel row {item['row']}: {item['message']}")
            mismatch = language_mismatch(config, records)
            if mismatch:
                raise ConfigError(mismatch)
            print('Configuration OK' if records else 'No usable words in the input')
            print_summary(summary_rows(config, records))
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
