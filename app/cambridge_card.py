"""Cambridge Dictionary cards in the shared card design (card_parts, Styles/cards.css .dict-*), built from
the saved Cambridge page (its .entry-body). The headword with UK/US pronunciation, then each part of speech
of the main (Cambridge Advanced Learner's) dictionary in its colour, with Cambridge's guide words as
headings and numbered meanings with level, grammar, labels and examples; then the idioms, phrasal verbs
and related words it lists, and the American and Business dictionaries' meanings (folded parts)."""
import re

from app import card_parts as cp

MARK = 'dict-cam2'  # Cambridge cards in this design.
DICTIONARIES = {'cacd': 'American English', 'cbed': 'Business English'}
LISTS = (('idioms', 'Idioms'), ('phrasal_verbs', 'Phrasal verbs'), ('synonyms', 'Synonyms'),
         ('see_also', 'Related words'), ('compare', 'Compare'))
OTHER_SHOWN = 6  # Meanings from each other dictionary.


def _text(node):
    if not node:
        return ''
    text = ' '.join(node.get_text(' ', strip=True).split())
    return re.sub(r'\s+([.,!?;:)\]])', r'\1', re.sub(r'([(\[])\s+', r'\1', text))


def _dictionary(entry):
    """'cald4', 'cacd', 'cbed' ... from the entry's first id (cald4-1)."""
    cid = entry.select_one('.cid')
    return (cid.get('id', '') if cid else '').split('-')[0]


def _definition(block):
    """(tags, definition) of a .def-block: level, grammar and labels; the definition without its last ':'."""
    info = block.select_one('.def-info')
    items = []
    if info:
        level = info.select_one('.epp-xref')
        items.append((_text(level), 'cefr'))
        items += [(_text(node), 'sub') for node in info.select('.gram')]
        items += [(_text(node), 'label') for node in info.select('.lab, .var')]
    return items, _text(block.select_one('.def')).rstrip(':').strip()


def _examples(block, limit):
    lines = []
    for item in block.select('.def-body > .examp')[:limit]:
        sentence = item.select_one('.eg')
        if sentence:
            lines.append(cp.example(_text(sentence), pattern=_text(item.select_one('.lu'))))
    return lines


def _head(entry):
    top = entry.select_one('.pos-header') or entry
    sounds = [(accent.upper(), '/' + _text(top.select_one(f'.{accent}.dpron-i .ipa')) + '/')
              for accent in ('uk', 'us') if top.select_one(f'.{accent}.dpron-i .ipa')]
    forms = []
    for group in top.select('.irreg-infls .inf-group'):
        label = _text(group.select_one('.lab'))
        forms += [(label, _text(form)) for form in group.select('.inf')]
    return ('<div class="dict-head"><div class="dict-hw-line">'
            f'<span class="dict-hw" dir="ltr">{cp.esc(_text(top.select_one(".hw")))}</span></div>'
            + cp.phonetics(sounds) + cp.forms(forms, label_dir='ltr') + '</div>')


def _group(entry, limit, seen, number):
    """One part of speech as a coloured group; number counts on across groups. Returns (html, number)."""
    top = entry.select_one('.pos-header') or entry
    pos = _text(top.select_one('.pos'))
    head_tags = [(_text(node), 'sub') for node in top.select('.posgram .gram')]
    pieces = []
    for sense in entry.select('.pos-body > .dsense, .pos-body > .pr.dsense'):
        guide = _text(sense.select_one('.dsense_h .guideword'))
        heading = guide.strip('() ') if guide else ''
        senses = []
        for block in sense.select('.def-block'):
            items, definition = _definition(block)
            if not definition or definition in seen:
                continue
            seen.add(definition)
            phrase = block.find_parent(class_='phrase-block')
            title = _text(phrase.select_one('.phrase-title')) if phrase else ''
            number += 1
            lead = f'<b class="dict-cam-phrase">{cp.esc(title)}</b> ' if title else ''
            senses.append(f'<div class="dict-sense"><span class="dict-num">{number}</span>' + cp.tags(items)
                          + f'<div class="dict-def">{lead}{cp.esc(definition)}</div>' + ''.join(_examples(block, limit))
                          + '</div>')
        if senses:
            pieces.append((f'<div class="dict-shcut">{cp.esc(heading)}</div>' if heading else '') + ''.join(senses))
    if not pieces:
        return '', number
    return (f'<div class="dict-group {cp.pos_class(pos)}"><div class="dict-pos">'
            + cp.pos_pill(pos or 'other', with_persian=False) + cp.tags(head_tags) + '</div>'
            + ''.join(pieces) + '</div>'), number


def _lists(entries):
    """{part: chips html} from the idioms, phrasal verbs and related words the main entries list."""
    found = {}
    for entry in entries:
        for part, title in LISTS:
            for box in entry.select(f'.xref.{part}'):
                words = [_text(item) for item in box.select('.item')]
                found.setdefault(part, [])
                found[part] += [w for w in words if w and w not in found[part]]
    return {part: ''.join(f'<span class="dict-chip dict-syn">{cp.esc(w)}</span>' for w in words)
            for part, words in found.items() if words}


def _other(entries, seen):
    """A short list of another dictionary's meanings (those not already shown), each with its part of speech."""
    rows = []
    for entry in entries:
        pos = _text((entry.select_one('.pos-header') or entry).select_one('.pos'))
        for block in entry.select('.def-block'):
            items, definition = _definition(block)
            if not definition or definition in seen or len(rows) >= OTHER_SHOWN:
                continue
            seen.add(definition)
            example = next((_text(x.select_one('.eg')) for x in block.select('.def-body > .examp') if x.select_one('.eg')), '')
            rows.append(f'<div class="dict-sense {cp.pos_class(pos)}">'
                        + cp.tags([(pos, 'sub')] + items) + f'<div class="dict-def">{cp.esc(definition)}</div>'
                        + (cp.example(example) if example else '') + '</div>')
    return ''.join(rows)


def render_cambridge(soup, limit):
    """A saved Cambridge page (BeautifulSoup) as a card; ValueError when it has no meaning."""
    for node in soup.select('audio, script, style, amp-accordion, .daccord, .smartt, .dwla, .dwl'):
        node.decompose()
    entries = soup.select('.entry-body__el')
    if not entries:
        raise ValueError('Cambridge definitions not found')
    first = _dictionary(entries[0])
    main = [e for e in entries if _dictionary(e) == first]
    seen, number, groups = set(), 0, []
    for entry in main:
        group, number = _group(entry, limit, seen, number)
        groups.append(group)
    if not number:
        raise ValueError('Cambridge definitions not found')
    pieces = [_head(main[0])] + groups
    lists = _lists(main)
    pieces += [cp.extra(part, f'<div class="dict-chips" dir="ltr">{lists[part]}</div>', title)
               for part, title in LISTS if part in lists]
    others = {}
    for entry in entries:
        name = _dictionary(entry)
        if name != first:
            others.setdefault(name, []).append(entry)
    for name, items in others.items():
        body = _other(items, seen)
        if body:
            pieces.append(cp.extra(name, body, DICTIONARIES.get(name, 'More meanings')))
    return f'<div class="{cp.CARD_MARK} {MARK} dict-cambridge">' + ''.join(pieces) + '</div>'


def render_saved(content):
    """A Cambridge card saved without its page (before pages were kept): its meanings and examples in this
    design, without parts of speech. None when content has no meaning."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(content or '', 'html.parser')
    senses = []
    for number, group in enumerate(soup.select('.definition-group'), 1):
        definition = ' '.join(_text(group.select_one('p')).rstrip(':').split())
        if not definition:
            continue
        lines = [cp.example(_text(x)) for x in group.select('.example')]
        senses.append(f'<div class="dict-sense"><span class="dict-num">{number}</span>'
                      f'<div class="dict-def">{cp.esc(definition)}</div>' + ''.join(lines) + '</div>')
    if not senses:
        return None
    return (f'<div class="{cp.CARD_MARK} {MARK} dict-cambridge"><div class="dict-group pos-other">'
            + ''.join(senses) + '</div></div>')
