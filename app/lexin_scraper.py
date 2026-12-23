"""Exact Bokmål/Nynorsk entries and their headword pronunciation from Lexin."""

import hashlib
import html
import os
from pathlib import Path
import re
import shutil
import unicodedata
from urllib.parse import quote

from bs4 import BeautifulSoup
from dotenv import load_dotenv

from app.google_tts import SpeechPaused


# Lexin's translation languages offered here (the part after "bokmal-" in Lexin's address). The
# Lexin card field holds one of them: the card structure is the same whichever is chosen.
LEXIN_TRANSLATIONS = {'english': ('English', 'en'), 'persian': ('Persian', 'fa'), 'ukrainian': ('Ukrainian', 'uk')}
RTL_LANGUAGES = {'fa', 'ar', 'ur', 'ckb', 'he'}


def normalize_headword(text):
    return " ".join(unicodedata.normalize("NFC", text).replace("|", "").split()).casefold()


def audio_filename(word, provider, language='no'):
    stem = re.sub(r'[^\w-]', '_', str(word), flags=re.UNICODE).strip('_')[:80] or 'word'
    digest = hashlib.sha256(str(word).encode('utf-8')).hexdigest()[:10]
    return f"{provider}_{language}_{stem}_{digest}.mp3"


FORM_PREFIXES = ('ei/en ', 'å ', 'har ', 'en ', 'ei ', 'et ', 'mer ', 'mest ')

# Markers written before a Norwegian word: "å" for verbs, "en/ei/et" for nouns of that gender.
MARKERS = {'å': 'verb', 'en': 'noun:masculine', 'ei': 'noun:feminine', 'et': 'noun:neuter',
           'ei/en': 'noun:feminine', 'en/ei': 'noun:masculine'}


def split_lookup(text, language='no'):
    """("en skål!", "no") -> ("skål", "noun:masculine"): the word to look up and what its marker says.

    A final "!" or "." is always dropped, except the dots of an abbreviation ("f.eks.", "bl.a.").
    Markers are read only for Norwegian (no/nb/nn) and only when a word follows them, so a marker
    typed alone ("en", "å") is looked up as itself. They never filter results: every meaning is shown."""
    written = ' '.join(str(text).split())
    words = written.rstrip('!.').strip()
    kept = written.rstrip('!').strip()
    if '.' in kept.rsplit(' ', 1)[-1].rstrip('.'):  # An abbreviation ("f.eks.") keeps its final dot.
        words = kept
    if language in ('no', 'nb', 'nn'):
        first, _, rest = words.partition(' ')
        if rest.strip() and first.casefold() in MARKERS:
            return rest.strip(), MARKERS[first.casefold()]
    return words or written or str(text).strip(), None


def inflected_forms(entry_html):
    """Normalized word forms in an entry's inflection tables (articles, "å", "har" and "!" removed)."""
    soup = BeautifulSoup(entry_html, 'html.parser')
    forms = set()
    for span in soup.select('.ordbank-table td > div > span, .ordbank-table td > span'):
        text = span.get_text(' ', strip=True).rstrip('!').strip()
        for prefix in FORM_PREFIXES:
            if text.startswith(prefix):
                text = text[len(prefix):]
                break
        if text and text != '—':
            forms.add(normalize_headword(text))
    return forms


# Lexin marks the searched word inside an entry (<span class="highlight">) and its read-aloud tool
# adds vFact_* spans. They depend on the search, not the entry, and cards do not style them.
SEARCH_MARK = re.compile(r'<span class="(?:highlight|vFact[^"]*)">((?:(?!<span\b|</span>).)*)</span>', re.S)


# Lexin also marks the inflection-table rows that matched the search: class="... g-row-0 g-row-1".
ROW_MARK = re.compile(r'class="([^"]*\bg-row-\d+[^"]*)"')


def _drop_row_marks(match):
    kept = [name for name in match.group(1).split() if not re.fullmatch(r'g-row-\d+', name)]
    return f'class="{" ".join(kept)}"'


def clean_entry(entry_html):
    """The entry without search marks; every other byte is kept, so one entry has one stored form."""
    previous = None
    while previous != entry_html:  # Innermost first: the read-aloud marks are nested.
        previous, entry_html = entry_html, SEARCH_MARK.sub(r'\1', entry_html)
    return ROW_MARK.sub(_drop_row_marks, entry_html)


def form_note(word, base):
    """Short line above an entry found through an inflected form, e.g. "gikk → gå"."""
    return ('<div class="lexin-form-note">' + html.escape(str(word)) + ' → <b>' + html.escape(base)
            + '</b></div>')


FORM_NOTE = re.compile(r'<div class="lexin-form-note">.*?<b>(.*?)</b></div>', re.S)


def merge_form_notes(content):
    """One "var → være" line per base word: entries of a base word that came with their own copy of the
    note (several meanings, or added from the saved entries later) are moved under its first note."""
    parts = FORM_NOTE.split(content or '')
    if len(parts) < 5:  # Fewer than two notes.
        return content
    groups = {}  # Base word -> indices of its notes in parts, in order of first appearance.
    for i in range(1, len(parts), 2):
        groups.setdefault(html.unescape(parts[i]).strip().casefold(), []).append(i)
    if all(len(indices) == 1 for indices in groups.values()):
        return content
    notes = [match.group(0) for match in FORM_NOTE.finditer(content)]
    out = [parts[0]]
    for indices in groups.values():
        out.append(notes[(indices[0] - 1) // 2])
        out.extend(parts[i + 1] for i in indices)
    return ''.join(out)


def render_lexin_entry(entry_html, variant='bokmal', table_sounds=None, translation='english'):
    """Keep the full entry, including inflection, without site controls or scripts."""
    soup = BeautifulSoup(entry_html, 'html.parser')
    for node in soup.select('.tts-btn, .ordbank-table.mobile, summary, script, style, iframe, img, audio, button'):
        node.decompose()
    for node in soup.find_all('details'):
        node.unwrap()
    for node in soup.find_all('a'):
        node.unwrap()
    # Retain structural attributes only; site IDs, event handlers and styles are unnecessary.
    allowed = {'div', 'span', 'ul', 'ol', 'li', 'dl', 'dt', 'dd', 'b', 'strong',
               'i', 'em', 'p', 'br', 'hr', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'sup', 'sub'}
    for node in list(soup.find_all(True)):
        if node.name not in allowed:
            node.unwrap()
            continue
        node.attrs = {key: value for key, value in node.attrs.items()
                      if key in {'class', 'lang', 'colspan', 'rowspan'}}
        if node.get('lang') in RTL_LANGUAGES:
            node['dir'] = 'rtl'  # Persian and other right-to-left translations.
    for span in soup.select('.ordbank-table.desktop td > div > span'):
        form = form_key(span.get_text())
        filename = (table_sounds or {}).get(form)
        if filename:
            span.insert_after(BeautifulSoup(form_player(span.get_text(' ', strip=True), filename), 'html.parser'))
    title = 'Nynorsk' if variant == 'nynorsk' else 'Bokmål'
    target = LEXIN_TRANSLATIONS.get(translation, (str(translation).title(),))[0]
    return (f'<div class="gt-container lexin-container"><div class="gt-title">Lexin · {title}–{target}</div>'
            '<hr class="gt-separator"><div class="lexin-content"><ul class="search-table">'
            + str(soup) + '</ul></div></div>')


def choose_norwegian_audio(word, word_number, lexin_sound, google_tts):
    """Call Google only when Lexin did not return a successfully saved pronunciation."""
    if lexin_sound:
        return lexin_sound
    source = BeautifulSoup(google_tts(word, word_number), 'html.parser').find('source')
    if source and source.get('src'):
        return f"[sound:{source['src']}]"
    return ''


def save_lexin_audio(response, word, audio_directory=None, copy_to=None, language='no', provider='lexin'):
    if not response.ok:
        raise ValueError(f'Pronunciation HTTP {response.status}')
    data = response.body()
    if len(data) < 128 or not (data.startswith(b'ID3') or
                             (data[0] == 0xff and data[1] & 0xe0 == 0xe0)):
        raise ValueError('Pronunciation response is not an MP3')
    filename = audio_filename(word, provider, language)
    audio_dir = Path(audio_directory) if audio_directory else Path(__file__).resolve().parents[1] / 'Audio'
    audio_dir.mkdir(parents=True, exist_ok=True)
    local_path = audio_dir / filename
    local_path.write_bytes(data)
    load_dotenv()
    media_dir = os.getenv('ADDRESS') if copy_to is None else copy_to
    if media_dir:
        try:
            destination = Path(media_dir) / filename
            if destination.resolve() != local_path.resolve():
                shutil.copyfile(local_path, destination)
        except OSError as exc:
            print(f'[LEXIN] Could not copy pronunciation to ADDRESS: {exc}')
    return f'[sound:{filename}]'


# Lexin's player takes a click during playback as "stop", so the next form's click asked for no recording.
# Muted and at 16 times the speed, a recording is over before the next click.
QUICK_PLAYBACK = ('const play = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function () '
                  '{ this.muted = true; this.playbackRate = 16; return play.apply(this, arguments); };')
TABLE_BUTTONS = '.ordbank-table.desktop td .tts-btn'


def click_for_recording(button, page, wait):
    """Click one play button and return the response with its MP3."""
    with page.expect_response(lambda response: '.mp3' in response.url.lower() and 'leseweb.dk/' in response.url,
                              timeout=wait) as pending:
        button.click(timeout=wait)
    return pending.value


def fetch_form_audio(word, wanted, page, audio_directory, variant='bokmal', timeout_seconds=20, on_media=None):
    """Lexin's own recordings of a word's inflected forms (--fetch-lexin-audio); no text is saved.

    wanted: the normalized forms. Returns ({form: file name}, forms Lexin has a button for but did not give).
    A form with no button on the page is in neither. A page that does not open raises."""
    language = 'nn' if variant == 'nynorsk' else 'no'
    timeout = timeout_seconds * 1000
    page.add_init_script(QUICK_PLAYBACK)
    page.goto(f'https://lexin.oslomet.no/#/findwords/message.{variant}-english?q=' + quote(str(word), safe=''),
              wait_until='domcontentloaded', timeout=timeout)
    results = page.locator('.search-table dd[data-type="LEM"]')
    no_results = page.locator('div.text-danger', has_text='Ingen treff')
    results.or_(no_results).first.wait_for(timeout=timeout)
    page.locator('ul.search-table details').evaluate_all('(nodes) => nodes.forEach(node => node.open = true)')
    buttons = page.locator('ul.search-table ' + TABLE_BUTTONS)
    texts = buttons.evaluate_all("(nodes) => nodes.map(n => (n.parentElement.querySelector('span') || n).innerText)")
    sounds, failed = {}, []
    for index, text in enumerate(texts):
        form = ' '.join(text.split())
        key = form_key(form)
        if key not in wanted or key in sounds or key in failed:
            continue
        for attempt in range(2):  # A click that only stopped the player is followed by one that plays.
            try:
                response = click_for_recording(buttons.nth(index), page, min(4000, timeout))
                tag = save_lexin_audio(response, form, audio_directory, '', language, 'lexin_table')
            except Exception:
                continue
            sounds[key] = tag[7:-1]
            if on_media:
                on_media(Path(audio_directory) / sounds[key])
            break
        else:
            failed.append(key)
            page.wait_for_timeout(1500)  # A late answer must not be taken for the next form's.
            if len(failed) >= 3 and not sounds:
                raise RuntimeError('Lexin gives no recordings now')
    return sounds, failed


FORM_CELL = re.compile(r'(<td\b[^>]*>)(.*?)(</td>)', re.S)
FORM_PLAYER = re.compile(r'<button\b[^>]*\blexin-form-play\b.*?</button>\s*<audio\b[^>]*\bsrc="([^"]+)"[^>]*></audio>', re.S)


def form_key(text):
    """A table form as it is compared: "les!" also when its "!" has its own tag (<span>les<em>!</em></span>)."""
    return normalize_headword(' '.join(text.split()))


def cell_form(cell):
    """(form, its recording's file name or '') of one table cell; ('', '') for a cell without a form."""
    if '<span' not in cell or '</div>' not in cell:
        return '', ''
    player = FORM_PLAYER.search(cell)
    text = FORM_PLAYER.sub('', cell)
    form = form_key(html.unescape(re.sub(r'<!--.*?-->|<[^>]+>', '', text, flags=re.S)))
    if not any(letter.isalpha() for letter in form):
        return '', ''
    return form, player.group(1) if player else ''


def table_forms(markup):
    """(form, its recording's file name or '') for every cell of a saved entry's inflection table. Read
    without parsing the page: a whole database is searched this way."""
    for match in FORM_CELL.finditer(markup):
        form, name = cell_form(match.group(2))
        if form:
            yield form, name


def form_player(label, filename):
    """The play button and recording of one form."""
    label = html.escape('Pronunciation: ' + label)
    return (f'<button aria-label="{label}" class="lexin-form-play" onclick="var a=this.nextElementSibling;'
            'a.currentTime=0;a.play().catch(function(){});" type="button">▶</button>'
            f'<audio aria-label="{label}" class="lexin-form-audio" preload="none" src="{html.escape(filename)}"></audio>')


def with_form_sounds(markup, sounds):
    """A saved entry with these recordings (form -> file name) in its table; the rest stays as it is.
    Returns (entry, names added, names replaced, cells changed)."""
    added, replaced, changed = set(), set(), 0

    def cell(match):
        nonlocal changed
        content = match.group(2)
        form, old = cell_form(content)
        name = sounds.get(form)
        if not name or name == old:
            return match.group(0)
        added.add(name)
        changed += 1
        player = form_player(form, name)
        if old:
            replaced.add(old)
            content = FORM_PLAYER.sub(lambda _: player, content, count=1)
        else:
            end = content.rindex('</div>')
            content = content[:end] + player + content[end:]
        return match.group(1) + content + match.group(3)
    return FORM_CELL.sub(cell, markup), added, replaced, changed


def download_table_audio(entry, page, audio_directory, language, timeout_ms, on_error=None,
                         on_media=None, cache=True, fallback=None, cached_fallback=None, native_state=None,
                         fetch=True):
    """Only the exact entry's desktop inflection controls; repeated forms share media.
    fetch=False: only sounds already saved (text-only lookups such as other Lexin languages)."""
    sounds = {}
    speech_off = False  # Google refused this connection (429): no more forms of this word are asked.
    native_state = native_state if native_state is not None else {'unavailable': False}
    entry.locator('details').evaluate_all('(nodes) => nodes.forEach(node => node.open = true)')
    buttons = entry.locator(TABLE_BUTTONS)
    for index in range(buttons.count()):
        button = buttons.nth(index)
        form = button.locator('xpath=..').locator('span').first.inner_text().strip()
        key = form_key(form)
        if not key or key in sounds:
            continue
        directory = Path(audio_directory) if audio_directory else Path(__file__).resolve().parents[1] / 'Audio'
        path = directory / audio_filename(form, 'lexin_table', language)
        asked = False  # The fallback was already asked for this form: its error is not asked again.
        try:
            data = path.read_bytes() if cache and path.is_file() else b''
            valid = len(data) >= 128 and (data.startswith(b'ID3') or (data[0] == 255 and data[1] & 224 == 224))
            if not valid and cache and cached_fallback:
                cached_sound = cached_fallback(form, language)
                if cached_sound:
                    sounds[key] = cached_sound[7:-1]
                    continue
            if not valid and not fetch:
                continue  # Text only: no new recordings, only those already saved.
            if not valid:
                if native_state['unavailable'] and fallback:
                    if speech_off:
                        continue
                    asked = True
                    fallback_sound = fallback(form, language)
                    sounds[key] = fallback_sound[7:-1]
                    continue
                try:
                    # Once this word's table service fails, avoid repeating a timeout
                    # for every remaining form. Original cached files still take priority.
                    wait = min(1500 if fallback else 3000, timeout_ms())
                    save_lexin_audio(click_for_recording(button, page, wait), form, directory, '', language,
                                     'lexin_table')
                except Exception:
                    native_state['unavailable'] = True
                    raise
            if on_media:
                on_media(path)
            sounds[key] = path.name
        except Exception as exc:
            error = exc
            if speech_off:
                continue  # The refusal was reported; Lexin's own sound failing now adds nothing.
            if fallback and not asked and not isinstance(exc, SpeechPaused):
                try:
                    sounds[key] = fallback(form, language)[7:-1]
                    continue
                except Exception as fallback_error:
                    error = fallback_error
            if isinstance(error, SpeechPaused):
                # Google refused this connection: the word's other forms are not asked (each would be refused
                # too), and only the refusal that started the pause is reported.
                speech_off = True
                if not error.first:
                    continue
            if on_error:
                on_error('lexin_table_audio', error)
    return sounds


def scrape_and_process_lexin(word, word_number, page, *, download_audio=True,
                             audio_directory=None, copy_to=None, timeout_seconds=20,
                             verbose=True, on_error=None, remaining_timeout=None, variant='bokmal',
                             table_audio=False, on_table_media=None, audio_cache=True, table_fallback=None, on_entry=None,
                             table_cached_fallback=None, max_entries=2, on_not_found=None, form_entries=0,
                             also_forms=False, translation='english', fetch_audio=True):
    """Inspect only the first max_entries results; return exact matches and one headword sound.

    Without an exact headword, the first form_entries results are checked for the typed word in
    their inflection tables (an inflected form); those entries are returned with a short note.
    With also_forms they are checked even when there is one ("var" is also the past of "være").
    translation: Lexin's translation language (english, persian, ukrainian). fetch_audio=False: text only;
    table buttons are added only for recordings that are already saved.
    on_not_found() is called only when Lexin answered and the word is definitely absent:
    the page says "Ingen treff" or no inspected result matches as a headword or form.
    Timeouts and other failures go to on_error instead."""
    def log(message):
        if verbose:
            print(message)

    def timeout_ms():
        return (remaining_timeout() if remaining_timeout else timeout_seconds) * 1000

    if variant not in ('bokmal', 'nynorsk'):
        raise ValueError('Lexin variant must be bokmal or nynorsk')
    if translation not in LEXIN_TRANSLATIONS:
        raise ValueError('Lexin translation must be one of: ' + ', '.join(LEXIN_TRANSLATIONS))
    language = 'nn' if variant == 'nynorsk' else 'nb'
    lemma_selector = f'dd[data-type="LEM"][lang="{language}"]'
    log(f'[LEXIN] ({word_number}) {word}')
    contents, seen_entries = [], set()
    sound_tag = ''
    try:
        page.add_init_script(QUICK_PLAYBACK)
        page.goto(f'https://lexin.oslomet.no/#/findwords/message.{variant}-{translation}?q=' + quote(str(word), safe=''),
                  wait_until='domcontentloaded', timeout=timeout_ms())
        results = page.locator('.search-table ' + lemma_selector)
        no_results = page.locator('div.text-danger', has_text='Ingen treff')
        results.or_(no_results).first.wait_for(timeout=timeout_ms())
        if not results.count() and no_results.count():
            log(f'[LEXIN] Ingen treff for {word!r}')
            if on_not_found:
                on_not_found()
            return '', ''
        audio_attempted = False
        table_native_state = {'unavailable': False}
        entries = page.locator('ul.search-table')
        wanted = normalize_headword(str(word))
        # Exact headwords first; only without one, entries whose inflection table holds the typed
        # form (gikk -> gå, husene -> hus). Lexin lists the base word among the first results.
        exact = []
        for index in range(min(max_entries, entries.count())):
            lemmas = entries.nth(index).locator(lemma_selector)
            if not lemmas.count():
                continue
            forms = lemmas.first.locator('.grunnform')
            texts = forms.all_text_contents() if forms.count() else [lemmas.first.inner_text()]
            if any(normalize_headword(text) == wanted for text in texts):
                exact.append(index)
        matches = [(index, None) for index in exact]
        if form_entries and (also_forms or not matches):
            for index in range(min(form_entries, entries.count())):
                if index in exact:
                    continue
                entry = entries.nth(index)
                lemmas = entry.locator(lemma_selector)
                if lemmas.count() and wanted in inflected_forms(entry.inner_html()):
                    grunnform = lemmas.first.locator('.grunnform')
                    base = (grunnform.first.inner_text() if grunnform.count() else lemmas.first.inner_text()).strip()
                    if normalize_headword(base) != wanted:
                        matches.append((index, base))
            if any(base for _, base in matches):
                log(f'[LEXIN] {word!r} is an inflected form of ' + ', '.join(sorted({b for _, b in matches if b})))
        for index, base in matches:
            page.set_default_timeout(timeout_ms())
            entry = entries.nth(index)
            lemma = entry.locator(lemma_selector).first
            forms = lemma.locator('.grunnform')
            markup = entry.inner_html()
            rendered = render_lexin_entry(markup, variant, translation=translation)
            if rendered in seen_entries:
                continue
            seen_entries.add(rendered)
            # Keep valid text even if audio subsequently fails.
            contents.append(form_note(word, base) + rendered if base else rendered)
            if on_entry:
                on_entry('<ul class="search-table">' + markup + '</ul>')
            # The headword recording says the base word, not the typed form; other providers say the form.
            if download_audio and fetch_audio and not audio_attempted and base is None:
                audio_attempted = True
                button = lemma.locator('.tts-btn').first
                for form_index in range(forms.count()):
                    if normalize_headword(forms.nth(form_index).inner_text()) == normalize_headword(str(word)):
                        button = forms.nth(form_index).locator('xpath=..').locator('.tts-btn').first
                        break
                try:
                    with page.expect_response(lambda r: '.mp3' in r.url.lower() and 'leseweb.dk/' in r.url,
                                              timeout=timeout_ms()) as pending:
                        button.click(timeout=min(5000, timeout_ms()))
                    sound_tag = save_lexin_audio(pending.value, word, audio_directory, copy_to,
                                                'nn' if variant == 'nynorsk' else 'no')
                except Exception as exc:
                    if on_error:
                        on_error('lexin_audio', exc)
                    log(f'[LEXIN] Pronunciation unavailable: {exc}')
            if table_audio:
                sounds = download_table_audio(entry, page, audio_directory,
                                              'nn' if variant == 'nynorsk' else 'no', timeout_ms,
                                              on_error, on_table_media, audio_cache, table_fallback,
                                              cached_fallback=table_cached_fallback, native_state=table_native_state,
                                              fetch=fetch_audio)
                rendered = render_lexin_entry(entry.inner_html(), variant, sounds, translation)
                contents[-1] = form_note(word, base) + rendered if base else rendered
        if not contents:
            log(f'[LEXIN] No exact headword or inflected form for {word!r}')
            if on_not_found:
                on_not_found()
    except Exception as exc:
        if on_error:
            on_error('lexin', exc)
        log(f'[LEXIN] Search failed for {word!r}: {exc}')
    return ''.join(contents), sound_tag
