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
        form = normalize_headword(span.get_text(' ', strip=True))
        filename = (table_sounds or {}).get(form)
        if filename:
            audio = soup.new_tag('audio', preload='none', src=filename)
            audio['class'] = ['lexin-form-audio']
            audio['aria-label'] = 'Pronunciation: ' + span.get_text(' ', strip=True)
            span.insert_after(audio)
            button = soup.new_tag('button', type='button')
            button['class'] = ['lexin-form-play']
            button['aria-label'] = audio['aria-label']
            button['onclick'] = 'var a=this.nextElementSibling;a.currentTime=0;a.play().catch(function(){});'
            button.string = '▶'
            audio.insert_before(button)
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


def download_table_audio(entry, page, audio_directory, language, timeout_ms, on_error=None,
                         on_media=None, cache=True, fallback=None, cached_fallback=None, native_state=None,
                         fetch=True):
    """Only the exact entry's desktop inflection controls; repeated forms share media.
    fetch=False: only sounds already saved (text-only lookups such as other Lexin languages)."""
    sounds = {}
    speech_off = False  # Google refused this connection (429): no more forms of this word are asked.
    native_state = native_state if native_state is not None else {'unavailable': False}
    entry.locator('details').evaluate_all('(nodes) => nodes.forEach(node => node.open = true)')
    buttons = entry.locator('.ordbank-table.desktop td .tts-btn')
    for index in range(buttons.count()):
        button = buttons.nth(index)
        form = button.locator('xpath=..').locator('span').first.inner_text().strip()
        key = normalize_headword(form)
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
                    with page.expect_response(lambda response: '.mp3' in response.url.lower() and 'leseweb.dk/' in response.url,
                                              timeout=wait) as pending:
                        button.click(timeout=wait)
                    save_lexin_audio(pending.value, form, directory, '', language, 'lexin_table')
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
