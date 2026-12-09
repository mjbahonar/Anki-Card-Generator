"""While a run goes on in the GUI: test every worker's connection every few minutes and send progress reports
to a Telegram group. Settings: [monitor] in config.toml (read again on every check, so changes apply during a
run) and the bot token in .env (app.telegram). Nothing here changes the run itself."""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from html import escape as esc

DEFAULTS = {'test_every_minutes': 10, 'report_every_minutes': 15, 'telegram_chat_id': '', 'telegram_proxy': ''}
CHECK_SECONDS = 15
LAST_LINES = 8


def settings(app):
    try:
        found = app._settings().get('monitor', {})
    except Exception:
        found = {}
    return {key: found.get(key, value) for key, value in DEFAULTS.items()}


def worker_proxies(app, count):
    from app.parallel import MAX_WORKERS
    try:
        proxies = list(app._settings().get('runtime', {}).get('worker_proxies', []))
    except Exception:
        proxies = []
    return [(proxies[n].strip() if n < len(proxies) else '') for n in range(min(MAX_WORKERS, max(1, count or 1)))]


def test_workers(app, count):
    """Test each worker's connection at once: [{'worker', 'proxy', 'ok', 'ms', 'ip', 'error', 'sites', 'at'}]."""
    from app.gui.tools import test_proxy
    proxies = worker_proxies(app, count)

    def one(number):
        try:
            result = test_proxy(proxies[number], app.config_path)
        except Exception as exc:
            result = {'ok': False, 'ms': 0, 'ip': '', 'error': str(exc), 'sites': []}
        return {**result, 'worker': number + 1, 'proxy': proxies[number], 'at': time.time()}

    with ThreadPoolExecutor(max_workers=len(proxies)) as pool:
        return list(pool.map(one, range(len(proxies))))


def describe_test(result):
    """'2 127.0.0.1:10808 · Lexin 1353 ms · IP 104.28.165.67' (or the error)."""
    from app.parallel import shown_proxy
    sites = ' · '.join(f"{s['title']} {s['ms']} ms" if s['ok'] else f"{s['title']}: {s['error']}"
                       for s in result.get('sites') or []) or (f"{result['ms']} ms" if result['ok'] else result['error'])
    ip = f" · IP {result['ip']}" if result.get('ip') else ''
    return f"{result['worker']} {shown_proxy(result['proxy'])} · {sites}{ip}"


def duration(seconds):
    minutes = int(seconds // 60)
    return f'{minutes // 60} h {minutes % 60} min' if minutes >= 60 else f'{minutes} min'


# HTTP 429 (not "1429 ms" or a count), refusals, workers set aside or stopped.
PROBLEM = re.compile(r'(?<![\d.])429(?![\d.]|\s*ms)|Too Many Requests|BLOCKED|set aside for|[Ss]topped:')
RUN_WORD = re.compile(r'^\[\d+/\d+\]\s+(.+)$')  # "[12/400] bok" (a run) or "[12/400] FAIL  bok | why" (Lexin fetch).
LATER = re.compile(r'^(.+?): tried again later \((.*)\)$')


def problem_kind(message):
    """The same problem in one wording: no address, no seconds, at most 90 characters."""
    message = re.sub(r'\s+at\s+https?://\S+', '', str(message))
    message = re.sub(r'\s*·\s*[\d.]+\s*s$', '', message)
    message = re.sub(r'^!?\s*Note\s+', '', message.strip())
    return (message[:89] + '…') if len(message) > 90 else message or 'failed'


def problems(lines):
    """What went wrong in these log lines: [(kind, count, [words])], most frequent first."""
    found, word = {}, ''

    def add(kind, at=''):
        entry = found.setdefault(problem_kind(kind), [0, []])
        entry[0] += 1
        if at and at not in entry[1]:
            entry[1].append(at)

    for line in lines:
        text = line.strip()
        match = RUN_WORD.match(text)
        if match:
            rest = match[1]
            if rest.startswith('FAIL '):
                word, _, why = rest[5:].strip().partition(' | ')
                add(why or 'failed', word.strip())
            else:
                word = re.sub(r'^(OK|EMPTY)\s+', '', rest).split(' | ')[0].strip()
            continue
        match = LATER.match(text)
        if match:
            add(match[2], match[1])
        elif text.startswith('✗'):
            add(text.partition('failed: ')[2] or text[1:], word)
        elif PROBLEM.search(text):
            add(text, word if 'Note' in text else '')
    return sorted(((kind, count, words) for kind, (count, words) in found.items()), key=lambda p: -p[1])


def test_row(result):
    """One worker's test as a row of the report's table: mark, number, connection, time or error, IP."""
    from app.parallel import shown_proxy
    sites = ', '.join(f"{s['title']} {s['ms']} ms" if s['ok'] else f"{s['title']}: {s['error']}"
                      for s in result.get('sites') or []) or (f"{result['ms']} ms" if result['ok'] else result['error'])
    sites = sites if len(sites) <= 40 else sites[:39] + '…'
    connection = shown_proxy(result['proxy']).split('://')[-1]  # 127.0.0.1:10808
    return (f"{'✓' if result['ok'] else '✗'} {result['worker']:>2}  {connection:<15}  "
            f"{sites:<16}  {result.get('ip') or '-'}")


class RunMonitor(threading.Thread):
    """One per GUI job that looks words up (server.PARALLEL_JOBS); ends with the job."""

    def __init__(self, app, job):
        super().__init__(daemon=True, name='run-monitor')
        self.app, self.job = app, job
        self.started = time.time()
        self.next_test = self.started + 60  # A first test a minute in, when every worker has started.
        self.next_report = self.started + 60
        self.samples = []  # (time, words done) for the speed.
        self.reported_lines = 0  # job.seen at the last report.
        self.scanned = 0  # job.seen when the log was last looked at for workers set aside.
        self.failing = set()  # Workers whose last test failed (one alert until they work again).
        self.tests = []
        self.sent_start = False

    # Telegram ------------------------------------------------------------------
    def send(self, text):
        """text: Telegram HTML (app.telegram.send)."""
        from app.telegram import read_token, send
        config = settings(self.app)
        token, chat = read_token(self.app.config_path), str(config['telegram_chat_id']).strip()
        if not token or not chat:
            return False
        try:
            send(token, chat, text, config['telegram_proxy'], html=True)
            return True
        except Exception as exc:
            self.log(f'  Telegram: {exc}')
            return False

    def log(self, line):
        self.job.add_line(line)

    # Report ---------------------------------------------------------------------
    def progress(self):
        progress = self.job.progress or {}
        return progress.get('current', 0), progress.get('total', 0), progress.get('word', '')

    def report(self, title, icon='📘'):
        now = time.time()
        current, total, word = self.progress()
        self.samples = [s for s in self.samples if now - s[0] <= 30 * 60] + [(now, current)]
        first = self.samples[0]
        rate = (current - first[1]) / ((now - first[0]) / 60) if now - first[0] >= 60 else 0
        out = [f'<b>{icon} {esc(title)}</b>', '']
        if total:
            filled = round(12 * current / total)
            out.append(f'<b>Progress</b>  {current:,} / {total:,} · <b>{100 * current // total}%</b>')
            out.append('▰' * filled + '▱' * (12 - filled))
            if word:
                out.append(f'<b>Word</b>  <code>{esc(word)}</code>')
        if rate > 0 and total:
            out.append(f'<b>Speed</b>  {rate:.0f} words/min · ⏳ about {duration((total - current) / rate * 60)} left')
        out.append(f'<b>Running for</b>  {duration(now - self.started)} · 👷 {self.job.workers or 1} '
                   f"worker{'s' if (self.job.workers or 1) > 1 else ''}")
        if self.tests:
            out += ['', f"<b>🧪 Worker test</b>  {time.strftime('%H:%M', time.localtime(self.tests[0]['at']))}",
                    '<pre>' + '\n'.join(esc(test_row(t)) for t in self.tests) + '</pre>']
        found = problems(self.job.recent(self.job.seen - self.reported_lines))
        count = sum(n for _, n, _ in found)
        out.append('')
        if found:
            rows = []
            for kind, n, words in found[:6]:
                rows.append(f'{n:>4} × {kind}')
                if words:
                    shown = ', '.join(words[:5]) + (f', … +{len(words) - 5}' if len(words) > 5 else '')
                    rows.append(f'       {shown}')
            if len(found) > 6:
                rows.append(f'       … and {len(found) - 6} other kinds')
            out += [f'<b>⚠️ Problems since the last report: {count}</b>', '<pre>' + esc('\n'.join(rows)) + '</pre>']
        else:
            out.append('✅ <b>No problems</b> since the last report')
        tail = [re.sub(r'\s+at\s+https?://\S+', '', line.strip())[:150] for line in self.job.recent(LAST_LINES) if line.strip()]
        if tail:
            out += ['', '<b>📜 Last lines</b>', '<pre>' + esc('\n'.join(tail)) + '</pre>']
        self.reported_lines = self.job.seen
        return '\n'.join(out)

    # Loop -----------------------------------------------------------------------
    def check_workers(self):
        self.tests = test_workers(self.app, self.job.workers)
        self.app.worker_tests = self.tests
        self.log(f"  Worker test {time.strftime('%H:%M')}: " + ' | '.join(
            ('' if t['ok'] else '✗ ') + describe_test(t) for t in self.tests))
        failing = {t['worker'] for t in self.tests if not t['ok']}
        new = failing - self.failing
        if new:
            self.send('<b>⚠️ Worker test failed</b>\n<pre>' + esc('\n'.join(
                test_row(t) for t in self.tests if t['worker'] in new)) + '</pre>')
        self.failing = failing

    def check_log(self):
        """Tell the group at once when a worker is set aside (its words kept failing) or is back."""
        new = self.job.recent(self.job.seen - self.scanned)
        self.scanned = self.job.seen
        aside = [line.strip() for line in new if 'set aside for' in line or 'is back: trying again' in line]
        if aside:
            self.send('<b>👷 Workers</b>\n<pre>' + esc('\n'.join(line[:200] for line in aside[-10:])) + '</pre>')

    def run(self):
        while self.job.running:
            config = settings(self.app)
            now = time.time()
            try:
                test_every = max(0, int(config['test_every_minutes'])) * 60
                report_every = max(0, int(config['report_every_minutes'])) * 60
                self.check_log()
                if test_every and now >= self.next_test:
                    self.next_test = now + test_every
                    self.check_workers()
                if not self.sent_start and now >= self.started + 30:
                    self.sent_start = True
                    self.samples.append((now, self.progress()[0]))
                    self.send(self.report('Run started', '🚀'))
                    self.next_report = now + (report_every or 10 ** 9)
                elif report_every and now >= self.next_report:
                    self.next_report = now + report_every
                    self.send(self.report('Run progress'))
            except Exception as exc:  # The monitor never stops the run.
                self.log(f'  Monitor: {exc}')
            self.job.ended.wait(CHECK_SECONDS)
        code = self.job.returncode
        title = ('Run finished' if code == 0 and not self.job.stopping else
                 'Run stopped' if self.job.stopping else f'Run ended with an error (code {code})')
        if self.sent_start or time.time() - self.started >= 30:
            self.check_log()
            self.send(self.report(title, '✅' if title == 'Run finished' else '🛑'))


# The Telegram card on the Advanced page --------------------------------------------------------
COMMENTS = {
    'test_every_minutes': 'Test every worker\'s connection during a run (GUI); 0 = off',
    'report_every_minutes': 'Progress report to Telegram during a run; 0 = only start, end and problems',
    'telegram_chat_id': 'Group (or chat) ID; the bot token is kept in .env (TELEGRAM_BOT_TOKEN)',
    'telegram_proxy': '"" = direct, or a proxy such as socks5://127.0.0.1:10808',
}


def card_state(app):
    from app.telegram import read_token
    return {**settings(app), 'token_saved': bool(read_token(app.config_path))}


def save_card(app, body):
    """Write [monitor] to config.toml (added when missing; comments kept) and the token to .env.
    Returns the settings file's new version."""
    import tomlkit
    from app.gui import config_doc
    from app.app_config import load_config
    from app.telegram import save_token
    values = {}
    for key in ('test_every_minutes', 'report_every_minutes'):
        value = body.get(key, DEFAULTS[key])
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not 0 <= value <= 1440:
            raise ValueError(f'monitor.{key} must be a whole number of minutes from 0 to 1440')
        values[key] = int(value)
    for key in ('telegram_chat_id', 'telegram_proxy'):
        values[key] = str(body.get(key, '') or '').strip()
    path = app.config_path
    text = config_doc.read_text(path)
    doc = tomlkit.parse(text)
    if 'monitor' not in doc:
        table = tomlkit.table()
        for key, value in values.items():
            table.add(key, value)
            table[key].comment(COMMENTS[key])
        doc.add(tomlkit.nl())
        doc.add(tomlkit.comment('Worker tests and Telegram reports while a run goes on in the GUI (Advanced page)'))
        doc['monitor'] = table
    else:
        for key, value in values.items():
            doc['monitor'][key] = value
    updated = tomlkit.dumps(doc)
    check = path.with_name('.' + path.name + '.gui-check.toml')
    try:
        check.write_bytes(updated.encode('utf-8'))
        load_config(check, check_files=False)
    finally:
        check.unlink(missing_ok=True)
    if updated != text:
        config_doc._write_atomic(path, updated)
    if 'token' in body and body['token'] is not None:  # '' removes it; absent keeps the saved one.
        save_token(path, body['token'])
    return config_doc.version(updated)
