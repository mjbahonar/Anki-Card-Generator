"""Google text-to-speech (gTTS) through the worker's own connection, with a pause after "too many requests".

gTTS itself sends every request directly (or through the process-wide proxy variables), so helper workers with
runtime.worker_proxies all reached Google from one address and Google answered 429 to all of them. speak()
sends gTTS's prepared requests through the SourceContext's proxy instead. After a 429 that connection is not
asked again for PAUSE_SECONDS: every word would otherwise wait for a refusal per inflection form."""
import base64
import re
import threading
import time
import urllib.request

import requests

PAUSE_SECONDS = 600
_paused = {}  # Connection ('' = direct, else the proxy URL) -> time.monotonic() when it may be asked again.
_lock = threading.Lock()
AUDIO = re.compile(r'jQ1olc","\[\\"(.*)\\"]')


class SpeechPaused(Exception):
    """Google speech is not asked on this connection for now (after a 429). first is True for the 429 itself."""

    def __init__(self, route, until, first=False):
        self.route, self.until, self.first = route, until, first
        name = route or 'the direct connection'
        minutes = max(1, round((until - time.monotonic()) / 60))
        super().__init__(f'Google speech refused {name} (429, too many requests); not asked there for '
                         f'{minutes} min. Other workers\' proxies are not affected.')


def paused_until(route):
    with _lock:
        until = _paused.get(route, 0)
        if until and until <= time.monotonic():
            del _paused[route]
            return 0
        return until


def pause(route, seconds=PAUSE_SECONDS):
    with _lock:
        _paused[route] = time.monotonic() + seconds
        return _paused[route]


def speak(text, lang, ctx):
    """MP3 bytes of text spoken in lang, through ctx.proxy ('' = direct). Raises SpeechPaused while that
    connection is paused, and on the 429 that pauses it."""
    from gtts import gTTS
    from gtts.tts import gTTSError
    from app.parallel import requests_proxies
    route = getattr(ctx, 'proxy', '') or ''
    until = paused_until(route)
    if until:
        raise SpeechPaused(route, until)
    tts = gTTS(text=text, lang=lang, timeout=ctx.timeout)
    proxies = requests_proxies(route) if route else urllib.request.getproxies()
    audio = bytearray()
    with requests.Session() as session:
        for prepared in tts._prepare_requests():
            try:
                response = session.send(prepared, proxies=proxies, timeout=ctx.timeout)
            except requests.RequestException as exc:
                raise gTTSError(tts=tts) from exc
            if response.status_code == 429:
                raise SpeechPaused(route, pause(route), first=True)
            if not response.ok:
                raise gTTSError(tts=tts, response=response)
            found = AUDIO.search(response.text)
            if not found:
                raise gTTSError(tts=tts, response=response)
            audio += base64.b64decode(found.group(1).encode('ascii'))
    return bytes(audio)
