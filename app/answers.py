"""The words for a meaning, from the saved Lexin entries: know -> å vite; å kjenne; å kunne. For "direct" cards whose
Answer cell is empty. Nothing is asked from a website."""
import re
import sqlite3

from app.search_index import ROWS, has_index, has_persian, normalize, words

LIMIT = 4  # Answers on one card.
PLACES = (4, 2, 1)  # The meaning is all the entry says, the first thing or a later one (see _place).
FAR = .2  # A word much less likely than the best one is left out.
SPLIT = re.compile(r'[;؛,،/]')
LEADS = {'to': 'verb', 'a': 'noun', 'an': 'noun', 'the': 'noun'}  # "to light" asks for a verb, "a light" for a noun.
GENDERS = (('hankjønn', 'en'), ('intetkjønn', 'et'), ('hunkjønn', 'ei'))


def _plain(text):
    """("to know") -> ("know", "verb"): the words compared, and the word class they ask for."""
    tokens = words(text)
    if len(tokens) > 1 and tokens[0] in LEADS:
        return ' '.join(tokens[1:]), LEADS[tokens[0]]
    return ' '.join(tokens), ''


def _place(meaning, wanted):
    """Where wanted is in an entry's main meaning "fast, rapid; prompt": 0 all of it, 1 its first item, 2 a later one,
    None nowhere. An item with more words than that, such as "opera (house)", is another meaning."""
    items = [_plain(item)[0] for item in SPLIT.split(normalize(meaning))]
    return None if wanted not in items else 2 if items[0] != wanted else 1 if len(items) > 1 else 0


def _article(text):
    """The article of a noun's genders: en for "hankjønn eller hunkjønn"; '' when it can be et as well as en (heim, hjem)."""
    found = [name for gender, name in GENDERS if re.search(rf'\b{gender}\b', text)]
    return '' if 'et' in found and len(found) > 1 else found[0] if found else ''


def _uses(db, head):
    """How many saved examples, idioms and explanations have this word: a measure of how common it is."""
    return db.execute('SELECT count(*) FROM (SELECT 1 FROM search_docs WHERE search_docs MATCH ? LIMIT 2000)',
                      ('text : "' + ' '.join(words(head)) + '"',)).fetchone()[0]


def _entry(db, ref):
    """(headword, word class, article) of a saved entry."""
    from bs4 import BeautifulSoup
    from app.dictionary_cache import unpack
    row = db.execute('SELECT html FROM entries WHERE id = ?', (ref[2:],)).fetchone()
    if row is None:
        return None
    soup = BeautifulSoup(unpack(row[0]), 'html.parser')
    heads = list(dict.fromkeys(filter(None, (node.get_text().strip().replace('|', '') for node in soup.select('.grunnform')))))
    if len(heads) > 1:  # heim, hjem: the one the saved examples use most.
        heads.sort(key=lambda head: _uses(db, head), reverse=True)
    label = next((node for node in soup.select('dt .reg-text, dt .nor-text-new') if node.get_text(strip=True) == 'ordklasse'), None)
    dd = label.find_parent('dl').find('dd') if label is not None and label.find_parent('dl') else None
    text = dd.get_text(' ').casefold() if dd is not None else ''
    kind = 'verb' if re.search(r'\bverb\b', text) else 'noun' if 'substantiv' in text else 'other'
    article = 'å' if kind == 'verb' else _article(text) if kind == 'noun' else ''
    return (heads[0] if heads else '', kind, article)


def find_answers(path, meaning, language, limit=LIMIT):
    """Norwegian words whose main meaning is this one, the likeliest first, each with å or its article: ["å vite", ...].
    meaning can hold several, buy / purchase. [] when nothing saved fits."""
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
    try:
        if not has_index(db):
            return []
        found = {}  # headword -> {article: score}
        for wanted, asked in dict.fromkeys(_plain(item) for item in SPLIT.split(normalize(meaning))):
            if not wanted:
                continue
            rows = db.execute(
                "SELECT d.meaning, r.ref FROM search_docs d JOIN search_refs r ON r.id = d.rowid / ? WHERE search_docs MATCH ? "
                "AND d.kind = 'main' AND r.source = 'lexin' AND r.language = ? LIMIT 5000",
                (ROWS, f'meaning : "{wanted}"', language)).fetchall()
            matches = {}
            for text, ref in rows:
                place = _place(text, wanted)
                entry = _entry(db, ref) if place is not None and ref.startswith('e:') else None
                if entry and entry[0] and words(entry[0]) and not entry[0].endswith('-'):  # Not a prefix (kjempe-).
                    matches[entry] = min(place, matches.get(entry, 2))
            if asked and any(kind == asked for _, kind, _ in matches):
                matches = {key: place for key, place in matches.items() if key[1] == asked}
            for (head, _, article), place in matches.items():
                scores = found.setdefault(head, {})
                scores[article] = scores.get(article, 0) + PLACES[place] * (1 + _uses(db, head)) ** .3
    finally:
        db.close()
    best = {head: max(scores.values()) for head, scores in found.items()}
    chosen = sorted((head for head in best if best[head] >= max(best.values()) * FAR), key=lambda head: -best[head])[:limit]
    # lys is an adjective and a noun: one answer, without an article that would fit only one of them.
    return [f'{next(iter(found[head]))} {head}' if len(found[head]) == 1 and next(iter(found[head])) else head for head in chosen]


def saved_answers(config, meaning):
    """find_answers for a row of the input file, or a ValueError that says why there are none."""
    from app.exercises import card_languages
    question, source = card_languages(config, 'direct')
    question = 'fa' if has_persian(meaning) else question  # Persian and English meanings can be in one list.
    if source not in ('no', 'nb'):
        raise ValueError('Answer is blank; the program can only find Norwegian (Bokmål) answers itself, so write it')
    cache = config.data.get('dictionary_cache', {})
    path = config.resolve(cache.get('path', 'Cache/dictionaries.sqlite3'))
    try:
        found = find_answers(path, meaning, question) if path.is_file() else []
    except sqlite3.Error as exc:
        raise ValueError(f'Answer is blank, and the saved dictionary cannot be read: {exc}') from exc
    if not found:
        raise ValueError(f'Answer is blank, and no saved Lexin word means "{meaning}"; write the answer')
    return found
