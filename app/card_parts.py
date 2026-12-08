"""Shared pieces of the dictionary card design (Fastdic and Oxford): coloured part-of-speech groups,
tags, forms and examples. Styles are in Styles/cards.css (.dict-*). Every card built with this design
carries the class CARD_MARK, so results saved with the older design can be told apart and rebuilt."""
import html

CARD_MARK = 'dict-v2'
FASTDIC_MARK = 'dict-fd4'  # Fastdic cards with word family, English meanings with synonyms,
# collocations, phrasal verbs, idioms, formal/informal tags, meaning notes and Persian marked (5.20.0).
PERSIAN = 'dict-fa'  # Persian text in a Fastdic card: left out when sources.fastdic.english_only is on.
ENGLISH_ALT = 'dict-en-alt'  # English in place of Persian (form labels): hidden unless english_only is on.
ENGLISH_ONLY = 'dict-en-only'  # The card class when english_only is on.
# Fastdic's optional parts: (option in [sources.fastdic], title). The option chooses what a card shows;
# every part is always saved, so changing it needs no lookup and keeps the cache keys.
FASTDIC_PARTS = (('word_family', 'Word family'), ('english', 'English meanings'),
                 ('collocations', 'Collocations'), ('phrasal_verbs', 'Phrasal verbs'), ('idioms', 'Idioms'))
SYNONYMS_SHOWN = 12  # Per meaning; Fastdic lists the closest first.
# Fastdic's Persian names of the word's other forms, in English (English-only cards).
FORMS_EN = {'شکل جمع': 'plural', 'سوم‌شخص مفرد': 'third person', 'شکل سوم': 'past participle',
            'گذشته‌ی ساده': 'past simple', 'وجه وصفی حال': 'present participle', 'صفت تفضیلی': 'comparative',
            'صفت عالی': 'superlative', 'مصدر': 'infinitive'}

# Persian names for Fastdic's labels; any other part of speech (preposition, ...) is coloured as "other".
POS_FA = {'verb': 'فعل', 'noun': 'اسم', 'adjective': 'صفت', 'adverb': 'قید', 'preposition': 'حرف اضافه',
          'pronoun': 'ضمیر', 'conjunction': 'حرف ربط', 'determiner': 'صفت اشاره', 'article': 'حرف تعریف',
          'exclamation': 'صوت', 'interjection': 'صوت', 'number': 'عدد', 'phrasal verb': 'فعل عبارتی',
          'modal verb': 'فعل وجهی', 'auxiliary verb': 'فعل کمکی', 'abbreviation': 'مخفف', 'prefix': 'پیشوند',
          'suffix': 'پسوند', 'idiom': 'اصطلاح'}


def pos_class(name):
    """Colour class for a part of speech: pos-verb, pos-noun, pos-adjective, pos-adverb or pos-other."""
    text = (name or '').lower()
    if 'adverb' in text:
        return 'pos-adverb'
    if 'verb' in text:
        return 'pos-verb'
    for key in ('noun', 'adjective'):
        if key in text:
            return 'pos-' + key
    return 'pos-other'


def esc(text):
    return html.escape(' '.join(str(text or '').split()))


def pos_pill(english, persian='', with_persian=True):
    """The part-of-speech label at the top of a group: the Persian name, then English (Fastdic).
    with_persian=False: English only (Oxford cards hold no Persian)."""
    persian = (persian or POS_FA.get((english or '').lower(), '')) if with_persian else ''
    parts = []
    if persian:
        parts.append(f'<b class="dict-pos-fa {PERSIAN}" dir="rtl">{esc(persian)}</b>')
    if english:
        parts.append(f'<span class="dict-pos-en" dir="ltr">{esc(english)}</span>')
    return f'<span class="dict-pos-pill">{"".join(parts) or esc("—")}</span>'


def tags(items):
    """[(text, kind)] as small labels; kind is sub (grammar), label (subject, register) or cefr."""
    shown = [f'<span class="dict-tag dict-{kind}">{esc(text)}</span>' for text, kind in items if str(text or '').strip()]
    return f'<div class="dict-tags">{"".join(shown)}</div>' if shown else ''


def forms(items, label_dir='rtl'):
    """[(label, value)] such as ("past simple", "ran") as small boxes under the headword. A Persian label
    (Fastdic, label_dir rtl) is marked Persian and followed by its English name, shown on English-only cards."""
    def label_of(label):
        if label_dir != 'rtl':
            return f'<span class="dict-form-label" dir="{label_dir}">{esc(label)}</span>'
        english = FORMS_EN.get(str(label or '').strip())
        return (f'<span class="dict-form-label {PERSIAN}" dir="rtl">{esc(label)}</span>'
                + (f'<span class="dict-form-label {ENGLISH_ALT}" dir="ltr">{esc(english)}</span>' if english else ''))
    shown = [f'<span class="dict-form">{label_of(label)}<b dir="ltr">{esc(value)}</b></span>'
             for label, value in items if str(value or '').strip()]
    return f'<div class="dict-forms">{"".join(shown)}</div>' if shown else ''


def phonetics(items):
    """[(accent, ipa)] such as ("UK", "/rʌn/")."""
    shown = [f'<span class="dict-phon"><b>{esc(accent)}</b> {esc(ipa)}</span>' for accent, ipa in items if ipa]
    return f'<div class="dict-phons" dir="ltr">{"".join(shown)}</div>' if shown else ''


def extra(part, body, title=None):
    """A part after the meanings (FASTDIC_PARTS: word family, English synonyms and antonyms, collocations,
    phrasal verbs, idioms; Cambridge's lists and other dictionaries); its class dict-part-<part> lets the
    card leave it out (cards keep only classes)."""
    title = title or dict(FASTDIC_PARTS).get(part, part)
    return (f'<div class="dict-extra dict-part-{part}"><div class="dict-extra-title" dir="ltr"><span>{esc(title)}</span></div>'
            f'<div class="dict-extra-body">{body}</div></div>' if body else '')


def without_parts(content, hidden):
    """content without the parts named in hidden, e.g. {'idioms'} (class dict-part-idioms)."""
    if not hidden or not any(f'dict-part-{part}' in (content or '') for part in hidden):
        return content
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(content, 'html.parser')
    for part in hidden:
        for node in soup.select(f'.dict-extra.dict-part-{part}'):
            node.decompose()
    return str(soup)


def english_only(content):
    """A Fastdic card without Persian: Persian text left out, English names of the forms shown, the English
    meanings moved up under the headword, and meanings left with no example removed."""
    if PERSIAN not in (content or ''):
        return content
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(content, 'html.parser')
    for node in soup.select('.' + PERSIAN):
        node.decompose()
    for node in soup.select('.' + ENGLISH_ALT):
        node['class'] = [c for c in node.get('class', []) if c != ENGLISH_ALT]
    for sense in soup.select('.dict-fastdic .dict-sense'):
        if not sense.select_one('.dict-ex'):
            sense.decompose()
    for group in soup.select('.dict-fastdic .dict-group'):
        if not group.select_one('.dict-sense'):
            group.decompose()
    for card in soup.select('.dict-fastdic'):
        card['class'] = card.get('class', []) + [ENGLISH_ONLY]
        english, head = card.select_one('.dict-part-english'), card.select_one('.dict-head')
        if english is not None:
            english.extract()
            if head is not None:
                head.insert_after(english)
            else:
                card.insert(0, english)
    return str(soup)


def family(english, words, current=''):
    """One part of speech of the word family: 'noun  adaptability · adaptation · adapter'."""
    shown = ''.join(f'<span class="dict-chip dict-fam{" dict-fam-self" if w.lower() == current.lower() else ""}">'
                    f'{esc(w)}</span>' for w in words if str(w or '').strip())
    return (f'<div class="dict-chips dict-fam-row {pos_class(english)}" dir="ltr">'
            f'<span class="dict-tag dict-sub">{esc(english)}</span>{shown}</div>' if shown else '')


def chips(label, words, kind):
    """'Synonyms: leader · ruler ...' as small word boxes; kind is syn or ant."""
    shown = ''.join(f'<span class="dict-chip dict-{kind}">{esc(w)}</span>' for w in words if str(w or '').strip())
    return (f'<div class="dict-chips" dir="ltr"><span class="dict-chips-label">{esc(label)}</span>{shown}</div>'
            if shown else '')


def phrase(english, persian):
    """A collocation, phrasal verb or idiom: English, then its Persian meanings right-to-left (one per line)."""
    meanings = [persian] if isinstance(persian, str) else list(persian or [])
    shown = ''.join(f'<div>{esc(m)}</div>' for m in meanings if str(m or '').strip())
    return ('<div class="dict-phrase">' + f'<div class="dict-phrase-en" dir="ltr">{esc(english)}</div>'
            + (f'<div class="dict-phrase-fa {PERSIAN}" dir="rtl">{shown}</div>' if shown else '') + '</div>')


def example(english, persian='', pattern=''):
    """An example sentence; pattern is Oxford's grammar pattern before it (be lit (by something))."""
    lead = f'<b class="dict-ex-cf">{esc(pattern)}</b> ' if str(pattern or '').strip() else ''
    return ('<div class="dict-ex">' + f'<div class="dict-ex-en" dir="ltr">{lead}{esc(english)}</div>'
            + (f'<div class="dict-ex-fa {PERSIAN}" dir="rtl">{esc(persian)}</div>' if str(persian or '').strip() else '')
            + '</div>')
