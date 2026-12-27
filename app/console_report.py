"""Readable progress and final run summary, without external dependencies."""
from collections import Counter
from datetime import datetime
import time


def concise(message):
    text = str(message).strip()
    if 'Source time limit exceeded' in text:
        return 'Source time limit exceeded; skipped'
    if 'ERR_NAME_NOT_RESOLVED' in text:
        return 'DNS lookup failed; source address unavailable'
    if 'wait_for' in text or 'waiting for locator' in text:
        return 'Page opened in the browser, but no meaning appeared on it in time (a page layout the program does not know?)'
    if 'Page.goto' in text:
        return 'Page did not load in the browser in time'
    if 'Read timed out' in text or 'ReadTimeout' in text:
        return 'The site did not answer in time (slow site, connection or proxy)'
    if 'ConnectTimeout' in text or 'connect timeout' in text:
        return 'Could not connect in time (connection or proxy down?)'
    if 'Timeout' in text or 'timed out' in text:
        return 'Request timed out'
    return (text.splitlines() or ['Unknown error'])[0][:180]


NO_ENTRY = 'No exact entry/content received'
MARKS = {'OK': '✓', 'EMPTY': '–', 'FAIL': '✗'}  # Also how the settings GUI colours the log lines.


def line(mark, label, text=''):
    """One step of a word: '  ✓ Lexin         found · ...'."""
    text = f'  {mark} {label:<13} {text}'.rstrip()
    try:
        print(text, flush=True)
    except UnicodeEncodeError:  # A console without ✓ / ♪: show '?' rather than stop the run.
        import sys
        encoding = getattr(sys.stdout, 'encoding', None) or 'ascii'
        print(text.encode(encoding, 'replace').decode(encoding), flush=True)


def source_label(name):
    """Short dictionary name for the log: 'Lexin', 'Cambridge Dictionary'."""
    from app.sources import SOURCE_SPECS
    spec = SOURCE_SPECS.get(name)
    return (spec.title.split(' · ')[0] if spec else name)[:13]


def audio_line(sound, warnings=(), enabled=True):
    """'♪ Audio  Lexin recording · lexin_no_hus_….mp3'; warnings about a recording that was replaced by
    another one are folded into the line (Lexin has no recording). Returns the warnings still to show."""
    names = sound.count('[sound:')  # A direct card has one for each answer.
    name = sound.split(']')[0][7:] if names else sound
    replaced = [w for w in warnings if w['source'].endswith('_audio')] if name else []
    if name:
        kind = ('Lexin recording' if name.startswith('lexin_') else 'Google text-to-speech'
                if name.startswith('google_tts_') else 'Fastdic recording' if name.startswith('fastdic_')
                else 'Oxford recording' if name.startswith('oxford_')
                else 'Cambridge recording' if name.startswith('cambridge_') else 'Recording')
        note = ' (Lexin has no recording)' if any(w['source'] == 'lexin_audio' for w in replaced) else ''
        more = f' and {names - 1} more' if names > 1 else ''
        line('♪', 'Audio', f'{kind}{note} · {name}{more}')
    else:
        line('♪', 'Audio', 'none available' if enabled else 'off')
    return [w for w in warnings if w not in replaced]


def note(issue):
    line('!', 'Note', f'{issue["source"]}: {concise(issue["message"])}')


class ConsoleReport:
    def __init__(self, sources, total):
        self.started = time.monotonic()
        self.started_at = datetime.now()
        self.total = total
        self.counts = {source: Counter() for source in sources}
        self.words = []  # One record per processed input row, for the PDF/PNG run report.

    def word(self, number, word, kind):
        self.words.append({'number': number, 'word': word, 'kind': kind, 'sources': {}, 'audio': False,
                           'saved': True, 'note': ''})

    def audio(self, available):
        if self.words:
            self.words[-1]['audio'] = bool(available)

    def skip(self, reason):
        if self.words:
            self.words[-1].update(saved=False, note=reason)

    def source(self, name, status, started, detail='', cached=False, not_found=False, how=''):
        """Record one dictionary's result and print it as one line: what came back and where from."""
        self.counts[name][status] += 1
        seconds = time.monotonic() - started
        if self.words:
            self.words[-1]['sources'][name] = {'status': status, 'seconds': round(seconds, 1),
                                               'detail': concise(detail) if detail else '',
                                               'cached': bool(cached), 'not_found': bool(not_found)}
        parts = ['found' if status == 'OK' else 'not in this dictionary' if status == 'EMPTY'
                 else 'failed: ' + concise(detail)]
        if status == 'EMPTY' and detail and detail != NO_ENTRY:
            parts.append(concise(detail))
        if how:
            parts.append(how)
        if seconds >= 0.1 and not cached:
            parts.append(f'{seconds:.1f} s')
        line(MARKS.get(status, '?'), source_label(name), ' · '.join(parts))

    def status(self, rows, errors, failures, partial=False):
        return ('PARTIAL' if partial else 'FAILED' if failures or not rows
                else 'COMPLETED WITH WARNINGS' if errors else 'COMPLETED')

    def finish(self, rows, errors, paths, failures, partial=False):
        print('\n' + '=' * 64)
        print('FINAL REPORT' + (' | PARTIAL RUN' if partial else ''))
        print(f'Words saved: {len(rows)}/{self.total} | Time: {time.monotonic() - self.started:.1f}s')
        print(f'{"Source":<22} {"OK":>6} {"Empty":>6} {"Failed":>6}')
        for name, counts in self.counts.items():
            print(f'{name:<22} {counts["OK"]:>6} {counts["EMPTY"]:>6} {counts["FAIL"]:>6}')
        audio = sum(bool(row.get('Sound')) for row in rows)
        print(f'Audio: {audio} words with audio, {len(rows) - audio} without audio')
        print(f'Issues: {len(errors)} | Export/report failures: {len(failures)}')
        for path in paths:
            print(f'Saved: {path}')
        for failure in failures:
            print('FAILED: ' + concise(failure))
        print('Status: ' + ('PARTIAL' if partial else 'FAILED' if failures else 'COMPLETED WITH WARNINGS' if errors else 'COMPLETED'))
        self.elapsed = time.monotonic() - self.started
        print('=' * 64, flush=True)
