"""Headword recordings from the Oxford Learner's and Cambridge pages (audio providers oxford and cambridge).

The saved dictionary pages already name the US and UK recordings, and the dictionary database usually
archived the MP3 too, so a recording is mostly found without asking the site again. Only a recording of
the word itself is used: Oxford's wd attribute (also on its verb-form rows: adjudges), Cambridge's
headword of the part-of-speech header. A page of another word (children -> child) gives none, so the next
provider says the word as written.
"""
from pathlib import Path
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from app.lexin_scraper import normalize_headword


def _key(text):
    """Oxford and Cambridge write a cappella or 10,000-foot view where a word list may have a-cappella or
    10-000-foot-view: compared without spaces, hyphens and other punctuation."""
    from app.oxford_scraper import _loose
    return _loose(text) or normalize_headword(str(text))

OXFORD_URL = 'https://www.oxfordlearnersdictionaries.com/definition/english/'
CAMBRIDGE_URL = 'https://dictionary.cambridge.org/dictionary/english/'
PROVIDERS = ('oxford', 'cambridge')
OXFORD_ACCENTS = {'us': 'phons_n_am', 'uk': 'phons_br'}


def accents(preferred):
    """The chosen accent first, then the other one."""
    return (preferred, 'uk' if preferred == 'us' else 'us')


def _oxford(soup, word, accent):
    for block in soup.select(f'div.{OXFORD_ACCENTS[accent]}[wd]'):
        if _key(block['wd']) == word:
            sound = block.select_one('[data-src-mp3]')
            if sound and sound['data-src-mp3']:
                return sound['data-src-mp3']
    title = soup.select_one('.entry h1.headword, h1.headword')
    if title is not None and _key(title.get_text(' ', strip=True)) == word:
        # The page of the word itself, its recording named otherwise (10,000-foot view: "ten-thousand-foot view").
        sound = soup.select_one(f'.webtop div.{OXFORD_ACCENTS[accent]} [data-src-mp3], '
                                f'.top-container div.{OXFORD_ACCENTS[accent]} [data-src-mp3]')
        if sound and sound['data-src-mp3']:
            return sound['data-src-mp3']
    return ''


def _cambridge(soup, word, accent):
    for header in soup.select('.pos-header'):
        headword = header.select_one('.hw')
        if not headword or _key(headword.get_text(' ', strip=True)) != word:
            continue
        source = header.select_one(f'.{accent}.dpron-i source[type="audio/mpeg"][src]')
        if source and source['src']:
            return source['src']
    return ''


def _fastdic(soup, word, accent):
    """Fastdic's page is the word's own page: its headword recordings (not the example sentences')."""
    for span in soup.select(f'span.audio.js-audio[data-type="{accent}"][data-src]'):
        if not span.get('data-sentence'):
            return f'https://cdn.fastdic.com/c-en-audios/{accent}/mp3/{span["data-src"]}.mp3'
    return ''


def find_recording(provider, documents, word, accent, other_accent=True):
    """(address, archived file name or '', accent) of word's recording in the saved pages, or None.
    other_accent: the other accent when the pages have only that one."""
    wanted = _key(word)
    finder = {'oxford': _oxford, 'cambridge': _cambridge, 'fastdic': _fastdic}[provider]
    pages = [d for d in documents or () if isinstance(d, dict) and d.get('html')]
    soups = [(d, BeautifulSoup(d['html'], 'html.parser')) for d in pages]
    for choice in accents(accent) if other_accent else (accent,):
        for document, soup in soups:
            found = finder(soup, wanted, choice)
            if found:
                address = urljoin(str(document.get('url') or ''), found)
                assets = document.get('assets') or {}
                return address, assets.get(address) or assets.get(found) or '', choice
    return None


def fetch_pages(provider, word, ctx):
    """The site's page of word, when the dictionary was not looked up in this run."""
    if provider == 'oxford':
        url = OXFORD_URL + quote(word.strip().lower(), safe='')
        response = ctx.fetch(url)
        return [{'url': getattr(response, 'url', url) or url, 'html': response.text}]
    url = CAMBRIDGE_URL + quote(word.strip().lower(), safe='')
    from app.sources import cambridge_page
    soup = cambridge_page(url, '.entry-body, .pr.idiom-block', ctx)  # Downloaded; the browser only as fallback.
    return [{'url': url, 'html': str(soup)}] if soup is not None else []


def recording(provider, word, ctx):
    """(MP3 bytes, accent) of word's headword recording from Oxford or Cambridge. Raises ValueError
    when the page has no recording of the word itself."""
    accent = ctx.config.section('audio')['english_accent']
    documents = ctx.dictionary_pages.get((provider, _key(word)))
    found = find_recording(provider, documents, word, accent) if documents else None
    if found is None and documents is None:
        found = find_recording(provider, fetch_pages(provider, word, ctx), word, accent)
    if found is None:
        raise ValueError('Pronunciation not found')
    address, archived, choice = found
    data = read_archive(getattr(ctx, 'archived', None), archived)  # Kept in the dictionary database.
    return (data if _is_mp3(data) else ctx.fetch(address).content), choice


def read_archive(archive, name):
    """An archived file's data ('' when missing): archive is a function (name -> data, the dictionary
    database's archived) or a folder."""
    if archive is None or not name or Path(name).name != name:
        return b''
    if callable(archive):
        return archive(name) or b''
    path = Path(archive) / name
    return path.read_bytes() if path.is_file() else b''


def _is_mp3(data):
    return bool(data) and len(data) >= 128 and (data.startswith(b'ID3') or (data[0] == 255 and data[1] & 224 == 224))


def saved_recording(provider, documents, word, accent, audio_dir, archive_dir=None, fetch=None, language='en'):
    """File name in audio_dir of word's recording in accent from the Oxford or Cambridge pages, saved there
    when needed: from the copy the dictionary database archived (archive_dir: read_archive), else with fetch(address)
    when given. The name is the headword recording's (oxford_uk_en_...), so each is saved once. '' when
    the pages have none for this accent."""
    from app.lexin_scraper import audio_filename
    name = audio_filename(word, f'{provider}_{accent}', language)
    path = Path(audio_dir) / name
    if path.is_file():
        return name
    kept = read_archive(archive_dir, name)  # Kept in the database under this name (sound_files).
    if _is_mp3(kept):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(kept)
        return name
    found = find_recording(provider, documents, word, accent, other_accent=False)
    if found is None:
        return ''
    address, archived, _ = found
    data = read_archive(archive_dir, archived)
    if not _is_mp3(data) and fetch is not None:
        data = fetch(address)
    if not _is_mp3(data):
        return ''
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return name


CARD_PROVIDERS = ('oxford', 'cambridge', 'fastdic')  # Cards with UK / US pronunciations.


def add_play_buttons(provider, content, documents, audio_dir, archive_dir=None, fetch=None, register=None,
                     word=''):
    """content (an Oxford, Cambridge or Fastdic card) with a play button next to each UK / US pronunciation whose
    recording the saved pages name. The button and its <audio> are the ones Lexin's inflection tables use
    (lexin-form-play), so cards in Anki and the Dictionary page play them alike. register(path): each
    recording used (the deck packs it). word: the word looked up, so its recordings keep the name the
    headword recording has (a card may show the headword in other letter case)."""
    if provider not in CARD_PROVIDERS or 'dict-phon' not in (content or '') or not documents or not audio_dir:
        return content
    soup = BeautifulSoup(content, 'html.parser')
    changed = False
    for head in soup.select('.dict-head'):
        headword = head.select_one('.dict-hw')
        if headword is None:
            continue
        shown = headword.get_text(' ', strip=True)
        name_word = word if word and _key(word) == _key(shown) else shown
        for phon in head.select('.dict-phon'):
            label = phon.find('b')
            accent = label.get_text(strip=True).lower() if label else ''
            if accent not in ('uk', 'us') or phon.select_one('.lexin-form-play'):
                continue
            try:
                name = saved_recording(provider, documents, name_word, accent, audio_dir, archive_dir, fetch)
            except Exception:
                name = ''  # A recording that cannot be had leaves the card as it is.
            if not name:
                continue
            if register is not None:
                register(Path(audio_dir) / name)
            button = soup.new_tag('button', type='button')
            button['class'] = ['lexin-form-play']
            button['aria-label'] = f'Pronunciation ({accent.upper()}): {shown}'
            button['onclick'] = 'var a=this.nextElementSibling;a.currentTime=0;a.play().catch(function(){});'
            button.string = '▶'
            audio = soup.new_tag('audio', preload='none', src=name)
            audio['class'] = ['lexin-form-audio']
            phon.append(button)
            phon.append(audio)
            changed = True
    return str(soup) if changed else content
