"""Oxford Learner's Dictionary definitions; pronunciation is handled separately."""
import html
import re
from urllib.parse import quote, urljoin, urlsplit
import requests
from bs4 import BeautifulSoup
from app.lexin_scraper import form_note, normalize_headword

ROOT = 'https://www.oxfordlearnersdictionaries.com'
DEFINITION = '/definition/english/'


class NotInOxford(ValueError):
    """Oxford answered and the word is not in it (spelling suggestions only, or no entry for it)."""


def _text(node):
    return node.get_text(' ', strip=True) if node else ''


def entry_forms(entry):
    """(headword, forms) of an Oxford entry: the headword plus the verb forms, plural, comparative and
    superlative its header lists (run: ran, runs, running; child: children), and plurals given in its own
    senses (mouse: mice); not those of idioms or phrasal verbs. Forms are normalized."""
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
    if top is not entry:  # Nouns may give the plural per meaning (mouse: plural mice; computer mouse: mice or mouses).
        for sense in main_senses(entry):
            forms.update(_text(form) for form in sense.select('.inflections .inflected_form'))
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


VERB_FORMS = {'thirdps': 'he / she / it', 'past': 'past simple', 'pastpart': 'past participle', 'prespart': '-ing form'}


def _prose(node):
    """Text of a sentence without the spaces get_text puts before punctuation ("a candle ." -> "a candle.")."""
    return re.sub(r'\s+([.,!?;:)])', r'\1', re.sub(r'([(])\s+', r'\1', _text(node)))


def _level(node):
    """'A1' from Oxford 3000/5000 symbols such as <span class="ox3ksym_a1">, '' without one."""
    symbol = node.select_one('[class*="ksym_"]') if node else None
    match = re.search(r'ox[35]ksym_([abc][12])', ' '.join(symbol.get('class', []))) if symbol else None
    return match.group(1).upper() if match else ''


def _forms(top):
    """[(label, form)]: verb forms (past simple: ran) or inflections (comparative: lighter)."""
    found = []
    for row in top.select('.verb_forms_table tr.verb_form'):
        label = VERB_FORMS.get(row.get('form'))
        cell = row.select_one('td.verb_form')
        if not label or not cell:
            continue
        prefix = _text(cell.select_one('.vf_prefix'))
        value = _text(cell)
        found.append((label, value[len(prefix):].strip() if prefix and value.startswith(prefix) else value))
    for box in top.select('.inflections'):
        label = ''
        for node in box.children:
            if getattr(node, 'get', None) and 'inflected_form' in node.get('class', []):
                found.append((label.strip(' (),') or 'form', _text(node)))
                label = ''
            else:
                label += node.get_text(' ') if hasattr(node, 'get_text') else str(node)
    return found


def render_entry(word, soup, limit, headword=None):
    """One Oxford entry as a card: headword, part of speech (in its colour), level, UK/US pronunciation
    and verb forms or inflections, then the numbered senses under Oxford's sense-group headings, with
    grammar, labels and up to limit examples. Idioms, phrasal verbs and boxes are left out."""
    from app import card_parts as cp
    entry = soup.select_one('.entry')
    title = entry.select_one('.headword') if entry else None
    if not title or not _same(title.get_text(' ', strip=True), headword or word):
        raise ValueError('No exact Oxford headword')
    top = entry.select_one('.webtop') or entry
    pos = _text(top.select_one('.pos'))
    sounds = [(accent, _text(top.select_one(f':scope > .phonetics .{name} .phon')))
              for accent, name in (('UK', 'phons_br'), ('US', 'phons_n_am'))]
    level = _level(top.select_one(':scope > .symbols'))
    head_tags = [(level, 'cefr')] + [(_text(x), 'label') for x in top.select(':scope > .labels, :scope > .grammar')]
    shown = BeautifulSoup(str(title), 'html.parser')
    for number in shown.select('.hm'):
        number.decompose()  # bid1: Oxford's homograph number is not part of the word.
    pieces = ['<div class="dict-head"><div class="dict-hw-line">'
              f'<span class="dict-hw" dir="ltr">{cp.esc(shown.get_text(" ", strip=True))}</span>'
              + (cp.pos_pill(pos, with_persian=False) if pos else '') + cp.tags(head_tags) + '</div>'
              + cp.phonetics(sounds) + cp.forms(_forms(top), label_dir='ltr') + '</div>']
    seen, heading, number = set(), None, 0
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
        group = sense.find_parent(class_='shcut-g')
        title_node = group.select_one(':scope > .shcut') if group else None
        if title_node and title_node is not heading:
            heading = title_node
            pieces.append(f'<div class="dict-shcut">{cp.esc(_text(title_node))}</div>')
        number += 1
        items = [(sense.get('cefr', '').upper(), 'cefr')]
        for selector, kind in ((':scope > .grammar, :scope > .sensetop > .grammar', 'sub'),
                               (':scope > .labels, :scope > .sensetop > .labels', 'label'),
                               (':scope > .variants', 'sub'), (':scope > .cf', 'sub')):
            items += [(_prose(node), kind) for node in sense.select(selector)]
        examples = sense.find(class_='examples', recursive=False)
        lines = []
        for item in (examples.find_all('li', recursive=False) if examples else [])[:limit]:
            sentence = item.select_one('.x')
            if sentence:
                pattern = _text(item.select_one(':scope > .cf'))
                lines.append(cp.example(_prose(sentence), pattern=pattern))
        pieces.append(f'<div class="dict-sense"><span class="dict-num">{number}</span>' + cp.tags(items)
                      + f'<div class="dict-def">{cp.esc(_prose(definition))}</div>' + ''.join(lines) + '</div>')
    extras = _entry_extras(entry, limit)
    if not seen and not extras:
        raise ValueError('Oxford definitions not found (site may have changed)')
    pieces.append(extras)  # aback: only "be taken aback"; allude: only "allude to".
    return f'<div class="{cp.CARD_MARK} {MARK} dict-oxford dict-group {cp.pos_class(pos)}">' + ''.join(pieces) + '</div>'


MARK = 'dict-ox2'  # Oxford cards with the entry's idioms and phrasal verbs (5.21.0).


def _entry_extras(entry, limit):
    """The entry's idioms (each with its meanings, labels and examples) and the phrasal verbs it links to,
    as parts after the meanings (card_parts.extra)."""
    from app import card_parts as cp
    rows = []
    for group in entry.select('.idioms .idm-g'):
        phrase = _text(group.select_one('.idm'))
        for sense in group.select('.sense'):
            definition = sense.select_one('.def')
            if not phrase or not definition:
                continue
            items = [(_prose(node), 'label') for node in sense.select(':scope > .labels, :scope > .sensetop > .labels')]
            examples = sense.find(class_='examples', recursive=False)
            lines = [cp.example(_prose(item.select_one('.x'))) for item in
                     (examples.find_all('li', recursive=False) if examples else [])[:min(limit, 2)] if item.select_one('.x')]
            rows.append('<div class="dict-sense">' + f'<b class="dict-cam-phrase">{cp.esc(phrase)}</b>' + cp.tags(items)
                        + f'<div class="dict-def">{cp.esc(_prose(definition))}</div>' + ''.join(lines) + '</div>')
    verbs = list(dict.fromkeys(_text(node) for node in entry.select('.phrasal_verb_links .xh') if _text(node)))
    chips = ''.join(f'<span class="dict-chip dict-syn">{cp.esc(v)}</span>' for v in verbs)
    return (cp.extra('idioms', ''.join(rows), 'Idioms')
            + (cp.extra('phrasal_verbs', f'<div class="dict-chips" dir="ltr">{chips}</div>', 'Phrasal verbs') if chips else ''))


def _url(response, fallback):
    url = getattr(response, 'url', None)
    return url if isinstance(url, str) else fallback


def _search(word, ctx, missing):
    """Oxford's own search for a word without a page of its own: children -> child, happier -> happy,
    "ice cream" -> ice-cream. Raises NotInOxford when the search finds no entry either."""
    url = ROOT + '/search/english/direct/?q=' + quote(word.strip(), safe='')
    try:
        response = ctx.fetch(url)
    except requests.HTTPError as exc:
        if exc.response is None or exc.response.status_code != 404:
            raise
        raise NotInOxford('Not in Oxford') from missing
    if not urlsplit(_url(response, url)).path.startswith(DEFINITION):
        raise NotInOxford('Not in Oxford') from missing  # Spelling suggestions only.
    return response, _url(response, url)


# Raised when Oxford's headword matching changes, so words saved as "not in Oxford" are looked up again.
MATCH_RULES = 2


def _loose(text):
    """A headword without accents, spaces and punctuation (™ is TM): the same for Oxford's "bird's nest soup",
    "blasé", "AS (level)", "bid 1", "BlackBerry™" and a word list's bird-s-nest-soup, blase, as-level, bid1,
    blackberrytm."""
    import unicodedata
    text = unicodedata.normalize('NFKD', normalize_headword(str(text))).casefold()  # ™ -> TM -> tm.
    return re.sub(r'[\W_]+', '', ''.join(c for c in text if not unicodedata.combining(c)))


def _same(headword, word):
    """Oxford writes some headwords otherwise than a word list: address bar / address-bar, blasé / blase."""
    a, b = _loose(headword), _loose(word)
    return a == b if a and b else normalize_headword(headword) == normalize_headword(word)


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
    exact = _same(headword, word)
    if target and exact:
        # went: "past tense of go"; the card shows go's entry under a "went → go" line.
        if hasattr(ctx, 'capture_entry'):
            ctx.capture_entry(str(soup.select_one('.entry')), url)
        response = ctx.fetch(target)
        url = _url(response, target)
        soup = BeautifulSoup(response.text, 'html.parser')
        headword, forms = entry_forms(soup.select_one('.entry'))
        if not headword:
            raise ValueError('Oxford definitions not found (site may have changed)')
    elif not exact and normalize_headword(word) not in forms:
        raise NotInOxford('No exact Oxford headword')
    is_form = not _same(headword, word)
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
        raise NotInOxford('No exact Oxford headword')
    return (form_note(word, headword) if is_form else '') + ''.join(pieces)
