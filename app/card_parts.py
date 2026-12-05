"""Shared pieces of the dictionary card design (Fastdic and Oxford): coloured part-of-speech groups,
tags, forms and examples. Styles are in Styles/cards.css (.dict-*). Every card built with this design
carries the class CARD_MARK, so results saved with the older design can be told apart and rebuilt."""
import html

CARD_MARK = 'dict-v2'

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
        parts.append(f'<b class="dict-pos-fa" dir="rtl">{esc(persian)}</b>')
    if english:
        parts.append(f'<span class="dict-pos-en" dir="ltr">{esc(english)}</span>')
    return f'<span class="dict-pos-pill">{"".join(parts) or esc("—")}</span>'


def tags(items):
    """[(text, kind)] as small labels; kind is sub (grammar), label (subject, register) or cefr."""
    shown = [f'<span class="dict-tag dict-{kind}">{esc(text)}</span>' for text, kind in items if str(text or '').strip()]
    return f'<div class="dict-tags">{"".join(shown)}</div>' if shown else ''


def forms(items, label_dir='rtl'):
    """[(label, value)] such as ("past simple", "ran") as small boxes under the headword."""
    shown = [f'<span class="dict-form"><span class="dict-form-label" dir="{label_dir}">{esc(label)}</span>'
             f'<b dir="ltr">{esc(value)}</b></span>' for label, value in items if str(value or '').strip()]
    return f'<div class="dict-forms">{"".join(shown)}</div>' if shown else ''


def phonetics(items):
    """[(accent, ipa)] such as ("UK", "/rʌn/")."""
    shown = [f'<span class="dict-phon"><b>{esc(accent)}</b> {esc(ipa)}</span>' for accent, ipa in items if ipa]
    return f'<div class="dict-phons" dir="ltr">{"".join(shown)}</div>' if shown else ''


def example(english, persian='', pattern=''):
    """An example sentence; pattern is Oxford's grammar pattern before it (be lit (by something))."""
    lead = f'<b class="dict-ex-cf">{esc(pattern)}</b> ' if str(pattern or '').strip() else ''
    return ('<div class="dict-ex">' + f'<div class="dict-ex-en" dir="ltr">{lead}{esc(english)}</div>'
            + (f'<div class="dict-ex-fa" dir="rtl">{esc(persian)}</div>' if str(persian or '').strip() else '')
            + '</div>')
