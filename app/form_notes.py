"""What form of the base word an inflected word is: "gleder is the plural indefinite form of glede (flertall
ubestemt form)". Results are saved with a plain note ("gleder → glede"); the sentence is written when a result is
shown or put on a card, from the forms the result itself lists, so saved results need no new lookup."""

import html
import re

from bs4 import BeautifulSoup

NOTE = re.compile(r'<div class="lexin-form-note">((?:(?!</div>).)*?) → <b>(.*?)</b></div>', re.S)
TABLE = re.compile(r'<table\b.*?</table>', re.S)
WORD_CLASS = re.compile(r'>ordklasse</span></dt><dd[^>]*>(.*?)</dd>', re.S)
LEXIN_ENTRY = '<div class="gt-container lexin-container"'
PARTICLES = {'å', 'en', 'ei', 'et', 'ei/en', 'en/ei', 'har', 'er', '!'}  # Beside a form in Lexin's tables.

# Headings of Lexin's inflection tables. "gradbøyning" and "kjønn" only name a table or a column.
LEXIN_LABELS = {
    'entall': 'singular', 'flertall': 'plural', 'ubestemt form': 'indefinite', 'bestemt form': 'definite',
    'infinitiv': 'infinitive', 'presens': 'present', 'preteritum': 'past', 'imperativ': 'imperative',
    'presens perfektum': 'past participle', 'perfektum partisipp': 'past participle',
    'presens partisipp': 'present participle', 'hankjønn/hunkjønn': 'masculine/feminine', 'hankjønn': 'masculine',
    'hunkjønn': 'feminine', 'intetkjønn': 'neuter', 'positiv': 'positive', 'komparativ': 'comparative',
    'superlativ': 'superlative',
    'eintal': 'singular', 'fleirtal': 'plural', 'ubunden form': 'indefinite', 'bunden form': 'definite',  # Nynorsk
    'hankjønn/hokjønn': 'masculine/feminine', 'hokjønn': 'feminine', 'inkjekjønn': 'neuter',
    'subjektsform': 'subject', 'objektsform': 'object'}
WORD_CLASSES = {'substantiv': 'noun', 'verb': 'verb', 'adjektiv': 'adjective', 'adverb': 'adverb',
                'pronomen': 'pronoun', 'determinativ': 'determiner', 'preposisjon': 'preposition',
                'konjunksjon': 'conjunction', 'subjunksjon': 'subjunction', 'interjeksjon': 'interjection',
                'forkortelse': 'abbreviation', 'tallord': 'numeral'}
# Fastdic (Persian, or English on English-only cards) and Oxford. Any other label says nothing about the form.
ENGLISH_LABELS = {
    'شکل جمع': 'plural', 'سوم‌شخص مفرد': 'third-person singular', 'شکل سوم': 'past participle',
    'گذشته‌ی ساده': 'past simple', 'وجه وصفی حال': 'present participle', 'صفت تفضیلی': 'comparative',
    'صفت عالی': 'superlative', 'third person': 'third-person singular', 'he / she / it': 'third-person singular',
    '-ing form': 'present participle', 'past simple': 'past simple', 'past participle': 'past participle',
    'present participle': 'present participle', 'plural': 'plural', 'singular': 'singular',
    'comparative': 'comparative', 'superlative': 'superlative', 'feminine': 'feminine'}


def _key(text):
    return ' '.join(text.replace('|', '').split()).casefold()


def _cell_form(cell):
    """The form in a table cell without its particle: "et hus" -> hus, "har gått" -> gått; "mer sporty" stays."""
    for node in cell.select('button, audio'):
        node.decompose()
    for node in cell.find_all('em'):
        if _key(node.get_text()) in PARTICLES:
            node.decompose()
    return _key(cell.get_text(' '))


def _table_labels(table, word):
    """[(Norwegian, English)] for the cells of an inflection table that hold word, from the headings above them."""
    grid, found = {}, []
    for r, row in enumerate(table.find_all('tr')):
        c = 0
        for cell in row.find_all(['th', 'td']):
            while (r, c) in grid:
                c += 1
            rows, columns = (max(1, int(cell.get(name) or 1)) for name in ('rowspan', 'colspan'))
            form = _cell_form(cell)
            if cell.name == 'td' and form == word:
                above = dict.fromkeys(grid[i, c][1] for i in range(r) if grid.get((i, c), ('', ''))[0] == 'th')
                names = [name for name in above if name in LEXIN_LABELS]
                if names:
                    english = ' '.join(LEXIN_LABELS[name] for name in names)
                    if re.match(r'singular (masculine|feminine|neuter)', english):
                        english = english[len('singular '):]  # Only the singular has a gender.
                    found.append((' '.join(names), english))
            for i in range(rows):
                for j in range(columns):
                    grid[r + i, c + j] = (cell.name, form)
            c += columns
    return found


def _lexin_labels(entry, word):
    labels = []
    for table in TABLE.findall(entry):
        labels += _table_labels(BeautifulSoup(table, 'html.parser'), word)
    labels = list(dict.fromkeys(labels))
    if len(labels) > 1:  # "gledet" is also four agreement forms of the participle: named once, without them.
        short = [('perfektum partisipp', 'past participle') if english.startswith('past participle')
                 else (norwegian, english) for norwegian, english in labels]
        labels = list(dict.fromkeys(short))
    return labels


def _listed_labels(entry, word):
    """Labels of the forms a Fastdic or Oxford card lists under its headword."""
    if 'dict-form-label' not in entry:
        return []
    labels = []
    for form in BeautifulSoup(entry, 'html.parser').select('.dict-form'):
        label, value = form.select_one('.dict-form-label'), form.find('b')
        name = ' '.join(label.get_text().split()) if label else ''
        if value and name in ENGLISH_LABELS and word in [_key(v) for v in re.split(r'[,/]', value.get_text())]:
            labels.append((name, ENGLISH_LABELS[name]))
    return list(dict.fromkeys(labels))


def _and(names):
    names = list(dict.fromkeys(names))
    return ' and '.join(filter(None, [', '.join(names[:-1]), names[-1]]))


def _sentence(word, base, labels, word_class='', verb=False):
    """word and base are HTML already. Only the base word is in <b>: readers of the note look for it there."""
    base = ('<strong>å</strong> ' if verb else '') + f'<b>{base}</b>'
    if not labels:
        return f'<div><strong>{word}</strong> is a form of {base}</div>'
    english = _and(e for _, e in labels)
    original = ', '.join(dict.fromkeys(o for o, e in labels if o not in ENGLISH_LABELS or not o.isascii()))
    detail = ' · '.join(filter(None, [word_class, f'<bdi>{html.escape(original)}</bdi>' if original else '']))
    return (f'<div><strong>{word}</strong> is the <strong>{english}</strong> form of {base}'
            + (f' <span>({detail})</span>' if detail else '') + '</div>')


def _word_class(entry):
    """Lexin's word class of an entry: 'substantiv' ('' when it gives none)."""
    found = WORD_CLASS.search(entry)
    text = _key(html.unescape(re.sub(r'<[^>]+>', ' ', found.group(1)))) if found else ''
    return next((name for name in WORD_CLASSES if re.search(rf'\b{name}\b', text)), text.split(' ')[0])


def _own_sentence(word, content):
    """"lyst is a word itself: noun (substantiv)", from the word's own entries (before the first note); '' without any."""
    entries = content.split(LEXIN_ENTRY)[1:]
    if entries:
        names = list(dict.fromkeys(filter(None, map(_word_class, entries))))
        english, original = [WORD_CLASSES.get(name, name) for name in names], ', '.join(names)
        if original == ', '.join(english):
            original = ''  # verb (verb)
    elif 'class="dict-hw"' in content:  # Fastdic, Oxford
        english = list(dict.fromkeys(re.findall(r'class="dict-pos-en"[^>]*>([^<]+)<', content)))
        original = ''
    else:
        return ''
    return (f'<div><strong>{word}</strong> is a word itself' + (f': <strong>{_and(english)}</strong>' if english else '')
            + (f' <span>(<bdi>{html.escape(original)}</bdi>)</span>' if original else '') + '</div>')


def _note_lines(word, base, body):
    """{sentence: position of the first entry it is about} of one note, from the entries under it (body); {} when
    they do not list the word."""
    key = _key(html.unescape(word))
    found = {}  # (labels, is it a verb) -> (word class, position); glede is a noun and a verb, and gleder a form of both.
    for start, following in _spans([m.start() for m in re.finditer(re.escape(LEXIN_ENTRY), body)], len(body)):
        entry = body[start:following]
        labels = _lexin_labels(entry, key)
        if labels:
            name = _word_class(entry)
            found.setdefault((tuple(labels), name == 'verb'), (WORD_CLASSES.get(name, ''), start))
    if not found:
        labels = _listed_labels(body, key)
        if labels:
            found[tuple(labels), False] = ('', 0)
    return {_sentence(word, base, labels, word_class if len(found) > 1 else '', verb): start
            for (labels, verb), (word_class, start) in found.items()}


def _spans(starts, end):
    return list(zip(starts, starts[1:] + [end]))


def _block(lines):
    return f'<div class="lexin-form-note described" dir="ltr">{"".join(lines)}</div>'


def describe_forms(content):
    """content with its "gleder → glede" note written out. With several notes, or entries of the word itself before
    them, one list on top says everything the word can be ("lyst": a noun, the neuter of lys, the past participle of
    å lyse) and the short notes stay above their entries. A single note the result does not explain stays as it is."""
    if not content or 'lexin-form-note' not in content:
        return content
    notes = list(NOTE.finditer(content))
    if not notes:
        return content
    lines = []
    for note, following in zip(notes, notes[1:] + [None]):
        word, base = note.groups()
        lines.append(_note_lines(word, base, content[note.end():following.start() if following else len(content)]))
    first = notes[0]
    own = _own_sentence(first.group(1), content[:first.start()])
    if len(notes) == 1 and not own:
        return content[:first.start()] + (_block(lines[0]) if lines[0] else first.group(0)) + content[first.end():]
    everything = [own] if own else []
    for note, sentences in zip(notes, lines):
        everything += sentences or [_sentence(*note.groups(), [])]
    return _block(dict.fromkeys(everything)) + content


# On cards: a line of the list goes to its entry, and an arrow there goes back. The places are found from the element
# that was clicked, never by an id: a page can hold several cards. Links to #... do not work inside Anki. The focus is
# given up, so the space bar still answers the card.
LIST = re.compile(r'<div class="lexin-form-note described" dir="ltr">((?:<div>(?:(?!</div>).)*</div>)+)</div>', re.S)
LINE = re.compile(r'<div>(.*?)</div>', re.S)
JUMP = ("var e=this.closest('.lexin-form-note');do e=e.nextElementSibling;"
        "while(e?e.getAttribute('data-form')!=='%d':false);if(e)e.scrollIntoView();this.blur()")
# Drawn, not the character ↑: many phones have no such letter in the card's font and show a box.
ARROW = ('<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" '
         'stroke-linejoin="round" aria-hidden="true"><path d="M12 20V4M5 11l7-7 7 7"></path></svg>')
WORD_JUMP = ("var e=this.closest('.word-list');do e=e.nextElementSibling;"
             "while(e?e.getAttribute('data-word')!=='%d':false);if(e)e.scrollIntoView();this.blur()")
WORD_BACK = ("var e=this.closest('.form-target');do e=e.previousElementSibling;"
             "while(e?!e.classList.contains('word-list'):false);if(e)e.scrollIntoView();this.blur()")
BACK = ("var e=this.closest('.form-target');do e=e.previousElementSibling;"
        "while(e?!e.classList.contains('described'):false);if(e)e.scrollIntoView();this.blur()")


def link_forms(content):
    """describe_forms' content with every line of its list a button that goes to the entry it is about. A list of one
    line stays as it is: its entry is right below it."""
    found = LIST.search(content or '')
    lines = LINE.findall(found.group(1)) if found else []
    if len(lines) < 2:
        return content
    after = content[found.end():]
    notes = list(NOTE.finditer(after))
    places = {}  # Line -> position in after.
    if notes:
        for note, (start, end) in zip(notes, _spans([n.start() for n in notes], len(after))):
            word, base = note.groups()
            body = after[note.end():end]
            first = body.find(LEXIN_ENTRY)
            for sentence, position in (_note_lines(word, base, body) or {_sentence(word, base, []): 0}).items():
                # The note above the first entry belongs to it.
                places[sentence] = start if position <= max(first, 0) else note.end() + position
    else:  # One base word: describe_forms wrote the list in place of its note.
        word, base = (re.search(rf'<{tag}>(.*?)</{tag}>', lines[0], re.S) for tag in ('strong', 'b'))
        if word and base:
            places = _note_lines(word.group(1), base.group(1), after)
    positions = [places.get(f'<div>{line}</div>', 0) for line in lines]  # The word's own entries come first.
    numbers = {position: number for number, position in enumerate(sorted(set(positions)), 1)}
    if len(numbers) < 2:
        return content
    linked = ''.join(f'<div><button type="button" class="form-jump" onclick="{JUMP % numbers[position]}">{line}</button></div>'
                     for line, position in zip(lines, positions))
    out, last = [content[:found.start()], '<div class="lexin-form-note described" dir="ltr">', linked, '</div>'], 0
    for position, number in numbers.items():
        arrow = (f'<button type="button" class="form-back" aria-label="Back to the list" onclick="{BACK}">{ARROW}</button>'
                 if position else '')  # The first entry is right below the list.
        out += [after[last:position], f'<div class="form-target" data-form="{number}">{arrow}</div>']
        last = position
    return ''.join(out) + after[last:]


def word_jump(number, text):
    """A word of the list on a reverse card with several words: a tap goes to its dictionary cards."""
    return f'<button type="button" class="form-jump" onclick="{WORD_JUMP % number}">{text}</button>'


def word_target(number):
    """Where word_jump goes, with the arrow back to the list."""
    return (f'<div class="form-target" data-word="{number}"><button type="button" class="form-back" '
            f'aria-label="Back to the list" onclick="{WORD_BACK}">{ARROW}</button></div>')


def page_links(content):
    """link_forms for the settings GUI's Dictionary page. Its security policy runs no code inside the HTML, so a
    button only says where it goes (data-to) and the page does it."""
    return re.sub(r'(class="form-jump") onclick="[^"]*!==\'(\d+)\'[^"]*"', r'\1 data-to="\2"', link_forms(content) or '')
