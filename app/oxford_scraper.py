"""Oxford Learner's Dictionary definitions; pronunciation is handled separately."""
import html
import re
from urllib.parse import quote, urljoin, urlsplit
import requests
from bs4 import BeautifulSoup
from app.lexin_scraper import form_note, normalize_headword

ROOT = 'https://www.oxfordlearnersdictionaries.com'
DEFINITION = '/definition/english/'


def _text(node):
    return node.get_text(' ', strip=True) if node else ''


def entry_forms(entry):
    """(headword, forms) of an Oxford entry: the headword plus the verb forms, plural, comparative and
    superlative its header lists (run: ran, runs, running; child: children). Forms are normalized."""
    if not entry:
        return '', set()
    top = entry.select_one(':scope > .top-container .webtop') or entry  # Header; a bare entry is its own.
    headword = _text(top.select_one('.headword'))
    forms = {headword}
    for cell in top.select('.verb_forms_table td.verb_form'):
        prefix = _text(cell.select_one('.vf_prefix'))
        value = _text(cell)
        value = value[len(prefix):] if prefix and value.startswith(prefix) else value
        forms.update(re.split(r'[,/]', value))
    forms.update(_text(form) for form in top.select('.inflections .inflected_form'))
    return headword, {normalize_headword(form) for form in forms if normalize_headword(form)}


def oxford_forms(documents):
    """(headword, forms) from the saved Oxford pages of a result, for answering forms (went, children)
    from saved words. Only pages of the first page's headword count (go, not a linked word's page)."""
    headword, forms = '', set()
    for document in documents or []:
        markup = document.get('html', '') if isinstance(document, dict) else ''
        if 'class="entry"' not in markup:
            continue
        soup = BeautifulSoup(markup, 'html.parser')
        word, found = entry_forms(soup.select_one('.entry'))
        if word and (not headword or normalize_headword(word) == normalize_headword(headword)):
            headword = headword or word
            forms |= found
    return headword, forms


def main_senses(entry):
    """The entry's own senses, without idiom, phrasal verb and box senses."""
    return [s for s in entry.select('li.sense') if not s.find_parent(class_=['idioms', 'phrasal_verb', 'unbox'])]


def pointer_target(entry):
    """URL a definition-less entry points to: "went" says only "past tense of go", "mice" "plural of
    mouse". None for entries with definitions of their own."""
    senses = main_senses(entry)
    if not senses or any(s.select_one('.def') for s in senses):
        return None
    link = senses[0].select_one('.xrefs a.Ref[href]')
    return urljoin(ROOT, link['href']) if link else None


def render_entry(word, soup, limit, headword=None):
    entry = soup.select_one('.entry')
    title = entry.select_one('.headword') if entry else None
    if not title or normalize_headword(title.get_text(' ', strip=True)) != normalize_headword(headword or word):
        raise ValueError('No exact Oxford headword')
    pieces = ['<p><strong>' + html.escape(title.get_text(' ', strip=True)) + '</strong></p>']
    pos = entry.select_one('.pos')
    if pos:
        pieces.append('<div class="part-of-speech">' + html.escape(pos.get_text(' ', strip=True)) + '</div>')
    seen = set()
    # Main senses only: exclude idiom/related-entry definitions and site panels.
    for sense in entry.select('.sense'):
        if sense.find_parent(class_=['idioms', 'phrasal_verb', 'unbox']):
            continue
        definition = sense.select_one(':scope > .def, :scope > .sensetop .def')
        if not definition:
            continue
        text = definition.get_text(' ', strip=True)
        if not text or text in seen:
            continue
        seen.add(text)
        pieces.append('<div class="definition-group"><p><strong>' + html.escape(text) + '</strong></p>')
        examples = sense.find(class_='examples', recursive=False)
        if examples:
            for example in examples.select('.x')[:limit]:
                pieces.append('<div class="example" dir="ltr">' + html.escape(example.get_text(' ', strip=True)) + '</div>')
        pieces.append('</div>')
    if not seen:
        raise ValueError('Oxford definitions not found (site may have changed)')
    return ''.join(pieces)


def _url(response, fallback):
    url = getattr(response, 'url', None)
    return url if isinstance(url, str) else fallback


def _search(word, ctx, missing):
    """Oxford's own search for a word without a page of its own: children -> child, happier -> happy,
    "ice cream" -> ice-cream. Raises missing (the 404) when the search finds no entry either."""
    url = ROOT + '/search/english/direct/?q=' + quote(word.strip(), safe='')
    response = ctx.fetch(url)
    if not urlsplit(_url(response, url)).path.startswith(DEFINITION):
        raise missing  # Spelling suggestions only: not in Oxford.
    return response, _url(response, url)


def oxford_content(word, ctx):
    url = ROOT + DEFINITION + quote(word.strip().lower(), safe='')
    limit = ctx.config.section('sources')['oxford'].get('examples_per_definition', 3)
    try:
        response = ctx.fetch(url)
    except requests.HTTPError as exc:
        if exc.response is None or exc.response.status_code != 404:
            raise
        response, url = _search(word, ctx, exc)
    url = _url(response, url)
    soup = BeautifulSoup(response.text, 'html.parser')
    headword, forms = entry_forms(soup.select_one('.entry'))
    target = pointer_target(soup.select_one('.entry')) if soup.select_one('.entry') else None
    if target and normalize_headword(headword) == normalize_headword(word):
        # went: "past tense of go"; the card shows go's entry under a "went → go" line.
        if hasattr(ctx, 'capture_entry'):
            ctx.capture_entry(str(soup.select_one('.entry')), url)
        response = ctx.fetch(target)
        url = _url(response, target)
        soup = BeautifulSoup(response.text, 'html.parser')
        headword, forms = entry_forms(soup.select_one('.entry'))
        if not headword:
            raise ValueError('Oxford definitions not found (site may have changed)')
    elif normalize_headword(headword) != normalize_headword(word) and normalize_headword(word) not in forms:
        raise ValueError('No exact Oxford headword')
    is_form = normalize_headword(headword) != normalize_headword(word)
    base = re.sub(r'_\d+$', '', urlsplit(url).path)
    accepted = {urlsplit(url).path}  # The page asked for, found or pointed to: errors here are reported.
    pending, visited, rendered, pieces = [(url, response, soup)], set(), set(), []
    while pending:
        url, response, soup = pending.pop(0)
        path = urlsplit(url).path
        if path in visited:
            continue
        visited.add(path)
        try:
            if response is None:
                response = ctx.fetch(url)
                soup = BeautifulSoup(response.text, 'html.parser')
            if path not in accepted:
                entry = soup.select_one('.entry')
                if entry and not any(s.select_one(':scope > .def, :scope > .sensetop .def') for s in main_senses(entry)):
                    continue  # light_4: only an idiom; lit_2: only "past tense of light".
                if is_form and normalize_headword(word) not in entry_forms(entry)[1]:
                    continue  # fastest: the adjective fast lists it, the noun fast does not.
            content = render_entry(word, soup, limit, headword)
            if hasattr(ctx, 'capture_entry'):
                ctx.capture_entry(str(soup.select_one('.entry')), _url(response, url))
        except Exception as exc:
            if not pieces:
                raise
            ctx.issue(word, 'oxford', exc)
            continue
        canonical = soup.select_one('link[rel="canonical"][href]')
        if canonical:
            visited.add(urlsplit(canonical['href']).path)
        visited.add(urlsplit(_url(response, url)).path)
        if content not in rendered:
            rendered.add(content)
            pieces.append('<div class="oxford-entry">' + content + '</div>')
        for link in soup.select('a[href]'):
            found = urlsplit(urljoin(ROOT, link['href']))
            # Only the same spelling and numbered entry variants, never compounds.
            if found.netloc != 'www.oxfordlearnersdictionaries.com':
                continue
            if re.fullmatch(re.escape(base) + r'(?:_\d+)?', found.path) and found.path not in visited:
                next_url = ROOT + found.path
                if all(next_url != item[0] for item in pending):
                    pending.append((next_url, None, None))
    if not pieces:
        raise ValueError('No exact Oxford headword')
    return (form_note(word, headword) if is_form else '') + ''.join(pieces)
