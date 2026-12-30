"""Excel exercise records and language-aware presentation, separate from vocabulary."""
import hashlib
import html
from pathlib import Path
import re
import warnings
from string import Formatter

from app.lexin_scraper import MARKERS, audio_filename, normalize_headword

KINDS = ('normal', 'type', 'sentence', 'gap', 'listen', 'reverse', 'direct')  # Order fixes the Anki model IDs: only append.
LOOKUP_KINDS = ('normal', 'reverse')  # Looked up in the dictionaries; the others are exercises.
WORD_AUDIO_KINDS = (*LOOKUP_KINDS, 'direct')  # Spoken by audio.word (Lexin's own recordings first), the others by Google.
EXERCISE_FIELDS = ['ID', 'Question', 'Answer', 'Front', 'Back', 'Sound', 'Info']
GAP_MARKER = re.compile(r'\[(?:…|\.\.\.)\]')


def gap_answers(question, answer):
    count = len(GAP_MARKER.findall(question))
    answers = [line.strip() for line in answer.splitlines()]
    if not count:
        raise ValueError('Gap question must contain […] or [...]')
    if len(answers) != count:
        raise ValueError(f'Gap has {count} blanks but {len(answers)} answer lines; write one answer per line')
    if any(not value for value in answers):
        raise ValueError('Gap answer lines must not be blank')
    return answers


def complete_gap(question, answer, markup=False):
    answers = iter(gap_answers(question, answer))
    if markup:
        # Escape source and inserted answers separately; replacement never interprets backslashes.
        return GAP_MARKER.sub(lambda _: '<strong class="exercise-gap-solution">' + html.escape(next(answers)) + '</strong>',
                              html.escape(question)).replace('\n', '<br>')
    return GAP_MARKER.sub(lambda _: next(answers), question)


LANGUAGES = {'en': 'English', 'no': 'Norwegian', 'nb': 'Norwegian (Bokmål)',
             'nn': 'Norwegian (Nynorsk)', 'fa': 'Persian', 'de': 'German',
             'fr': 'French', 'es': 'Spanish', 'ar': 'Arabic', 'sv': 'Swedish',
             'da': 'Danish', 'it': 'Italian', 'tr': 'Turkish'}
DEFAULTS = {
    'normal': dict(title='', instruction='', audio=True, tag='normal'),
    'type': dict(title='Spelling practice', instruction='Write the equivalent in {answer_language}.', audio=True, tag='type'),
    'sentence': dict(title='Speaking practice', instruction='Say this sentence in {answer_language}.', audio=True, tag='sentence'),
    'gap': dict(title='Fill in the blank', instruction='Complete the sentence in {answer_language}.', audio=True, tag='gap'),
    'listen': dict(title='Listening practice', instruction='Listen and repeat in {answer_language}.', audio=True, tag='listen'),
    'reverse': dict(title='Recall practice', instruction='What is this in {answer_language}?', audio=True, tag='reverse'),
    'direct': dict(title='', instruction='', audio=True, tag='direct'),
}


def lookup_word(record):
    """The word the dictionaries are asked for: a reverse card's word is in Answer, its meaning in Words."""
    return record['Answer'] if record['Kind'] == 'reverse' else record['Words']


def split_answers(text):
    """The words of a reverse or direct card's Answer, with ; (or the Persian ؛) between them: "rask; fort"."""
    words = {}
    for part in re.split('[;؛]', text):
        if part.strip():
            words.setdefault(normalize_headword(part), part.strip())
    return list(words.values())


def lookup_records(records):
    """The records as the run looks them up: a reverse card with several words is one record for each word."""
    result = []
    for record in records:
        answers = split_answers(record['Answer']) if record['Kind'] == 'reverse' else []
        result += [{**record, 'Answer': word, 'Answers': answers} for word in answers] if len(answers) > 1 else \
            [{**record, 'Answer': answers[0]}] if answers else [record]
    return result


def joined_rows(rows, config):
    """The rows as cards: the words looked up for one reverse card together again, without the ones left out."""
    from app.sources import SOURCE_SPECS
    groups = {}
    for index, row in enumerate(rows):
        groups.setdefault(('card', row['InputRow']) if row.get('Answers') else index, []).append(row)
    cards = []
    for group in groups.values():
        if not group[0].get('Answers'):
            cards += group
            continue
        group.sort(key=lambda row: row['Answers'].index(row['Answer']))
        card = {**group[0], 'Answer': '; '.join(row['Answer'] for row in group),
                'Sound': ' '.join(row['Sound'] for row in group if row.get('Sound')),
                **{name: ''.join(str(row.get(name, '') or '') for row in group) for name in SOURCE_SPECS}}
        render_exercise(card, config, parts=group)
        cards.append({key: value for key, value in card.items() if key != 'Answers'})
    return cards


def split_tags(text):
    """Anki tags written with commas between them; a tag cannot hold spaces."""
    return list(dict.fromkeys(re.sub(r'\s+', '_', tag.strip()) for tag in text.replace('،', ',').split(',') if tag.strip()))


def card_tags(config, kind, own=''):
    """A card's tags: its type's, the deck's (anki.tags) and the ones in its own row."""
    return list(dict.fromkeys([options(config, kind)['tag'], *split_tags(config.section('anki').get('tags', '')), *split_tags(own)]))


def makes_subdeck(tag, wanted):
    """Is this tag one of anki.subdeck_tags (none listed: every tag is)? A listed tag counts with the tags nested in it,
    and * stands for any text (Kapittel*)."""
    from fnmatch import fnmatchcase
    tag = tag.casefold()
    return not wanted or any(fnmatchcase(tag, name.casefold()) or fnmatchcase(tag, name.casefold() + '::*') for name in wanted)


def subdeck(config, own=''):
    """{'Subdeck': name} for a record when anki.subdecks is on: the first tag of its row that makes a subdeck, else the
    first of the deck's tags (anki.tags), never the card type's. :: in a tag nests, as in Anki. Without one: {}, the
    deck itself."""
    settings = config.section('anki')
    if not settings.get('subdecks', False):
        return {}
    wanted = split_tags(settings.get('subdeck_tags', ''))
    for tag in (*split_tags(own), *split_tags(settings.get('tags', ''))):
        name = '::'.join(part for part in tag.split('::') if part)
        if name and makes_subdeck(name, wanted):
            return {'Subdeck': name}
    return {}


def options(config, kind):
    return {**DEFAULTS[kind], **config.data.get('cards', {}).get(kind, {})}


def language_settings(config):
    settings = config.data.get('practice', {})
    return (settings.get('question_language', 'en').lower(),
            settings.get('answer_language', config.section('language')['source']).lower())


def card_languages(config, kind):
    """(question, answer) languages of an exercise card. A reverse or direct card's answer comes from the dictionaries, so it is
    in language.source; its question is in the other language of [practice]."""
    question, answer = language_settings(config)
    if kind not in ('reverse', 'direct'):
        return question, answer
    source = config.section('language')['source'].lower()
    same = lambda code: {'nb': 'no', 'nn': 'no'}.get(code, code) == {'nb': 'no', 'nn': 'no'}.get(source, source)
    return (answer if same(question) else question), source


def direction(language):
    return 'rtl' if language.split('-')[0] in ('fa', 'ar', 'he', 'ur') else 'ltr'


def language_name(config, code):
    return config.data.get('practice', {}).get('language_names', {}).get(code, LANGUAGES.get(code, code))


def validate_cards(data):
    from app.app_config import ConfigError
    practice = data.get('practice', {})
    if not isinstance(practice, dict) or set(practice) - {'question_language', 'answer_language', 'language_names', 'model_id_base'}:
        raise ConfigError('Unknown or invalid [practice] setting')
    for key in ('question_language', 'answer_language'):
        if key in practice:
            value = practice[key]
            if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z]{2,3}(?:-[A-Za-z]{2,4})?', value):
                raise ConfigError(f'practice.{key} must be a language code')
            practice[key] = value.lower()
    base = practice.get('model_id_base', 1559328500)
    count = len(KINDS) - 1  # One model per card type but normal.
    if type(base) is not int or not 1 <= base <= 2**63 - 1 - count or data['anki']['model_id'] in range(base, base + count):
        raise ConfigError(f'practice.model_id_base must reserve {count} IDs separate from anki.model_id')
    names = practice.get('language_names', {})
    if not isinstance(names, dict) or any(not isinstance(v, str) or not v.strip() for v in names.values()):
        raise ConfigError('practice.language_names must map codes to names')
    cards = data.get('cards', {})
    if not isinstance(cards, dict) or set(cards) - set(KINDS):
        raise ConfigError('cards supports ' + ', '.join(KINDS))
    for kind, settings in cards.items():
        allowed = {'title', 'instruction', 'audio', 'tag'} | ({'show_markers', 'form_links'} if kind == 'normal' else set())
        if not isinstance(settings, dict) or set(settings) - allowed:
            raise ConfigError(f'Invalid cards.{kind} setting')
        for key, value in settings.items():
            if key in ('audio', 'show_markers', 'form_links'):
                if type(value) is not bool:
                    raise ConfigError(f'cards.{kind}.{key} must be true or false')
            elif not isinstance(value, str) or (key not in ('instruction', 'title') and not value.strip()):
                raise ConfigError(f'cards.{kind}.{key} must be text')
        if 'tag' in settings and re.search(r'[\s,]', settings['tag']):
            raise ConfigError(f'cards.{kind}.tag must be a single tag')
        try:
            for _, field, spec, conversion in Formatter().parse(settings.get('instruction', '')):
                if field is not None and (field not in ('question_language', 'answer_language') or spec or conversion):
                    raise ValueError('Only {question_language} and {answer_language} are supported')
        except ValueError as exc:
            raise ConfigError(f'cards.{kind}.instruction: {exc}') from exc


TEXT_SUFFIXES = ('.txt',)
# openpyxl says it would drop a workbook's drop-down lists when it saves it. Input workbooks are only read with it.
warnings.filterwarnings('ignore', message='.* extension is not supported and will be removed', category=UserWarning)


def is_text_input(config):
    """input.file is a plain word list (one word per line), not a workbook."""
    return Path(str(config.section('input')['file'])).suffix.lower() in TEXT_SUFFIXES


def read_text_lines(path):
    """Lines of a text file: UTF-8 (with or without BOM), UTF-16 with BOM (Notepad's "Unicode"), else Windows ANSI."""
    data = Path(path).read_bytes()
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = data.decode('utf-16')
    else:
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('cp1252', errors='replace')
    return re.split(r'\r\n|\r|\n', text)


def read_text_records(config):
    """One word per line and nothing else: every line is a normal vocabulary card. No header, types, tags or answers
    (a workbook has those). Sheet, header and column settings are not used; empty lines are passed over."""
    from app.app_config import ConfigError
    settings = config.section('input')
    try:
        lines = read_text_lines(config.resolve(settings['file']))
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f'Cannot read the text file: {exc}') from exc
    first_row, last_row = settings.get('first_row', 0), settings.get('last_row', 0)
    records, seen, last_line = [], set(), 0
    for line, text in enumerate(lines, 1):
        word = text.strip()
        if not word:
            continue
        last_line = line
        if line < first_row or (last_row and line > last_row):
            continue
        key = normalize_headword(word)
        if settings['deduplicate'] and key in seen:
            continue
        seen.add(key)
        records.append(dict(Words=word, Kind='normal', Answer='', Meaning='', Tags=card_tags(config, 'normal'),
                            InputRow=line, **subdeck(config)))
        if settings['max_words'] and len(records) >= settings['max_words']:
            break
    if not records:
        if last_line and (first_row or last_row):
            raise ConfigError(f'No words in lines {first_row or 1}–{last_row or "end"} of the text file '
                              f'(input.first_row/last_row); its last word is in line {last_line}')
        raise ConfigError('The text file contains no words (write one word per line)')
    if settings.get('order', 'excel') == 'random':
        import random
        random.shuffle(records)
    return records, []


def duplicate_key(kind, question, answer, question_lang, answer_lang):
    """Rows with the same key are one card (input.deduplicate)."""
    if kind == 'normal':
        return kind, normalize_headword(question)
    key = kind, normalize_headword(question), question_lang, answer_lang
    if kind == 'reverse':  # One meaning can ask for several words (fast: rask, fort), each its own card.
        key = (*key, normalize_headword(split_answers(answer)[0]))
    return key


def join_direct(record, answer, tags, meaning):
    """Another row with the meaning of a direct card adds its answers, tags and note to that card."""
    record['Answer'] = '; '.join(split_answers(record['Answer'] + ';' + answer))
    record['Tags'] = list(dict.fromkeys([*record['Tags'], *tags]))
    if meaning and meaning not in record['Meaning'].split('\n'):
        record['Meaning'] = '\n'.join(filter(None, (record['Meaning'], meaning)))
        record['Joined'] = True  # Its text is no longer that of one cell, so neither is its formatting.


def read_records(config):
    import pandas as pd
    from app.app_config import ConfigError
    settings = config.section('input')
    if is_text_input(config):
        return read_text_records(config)
    try:
        # Cells as they are: pandas would take the words null and nan for empty cells and the tag 01 for a number.
        frame = pd.read_excel(config.resolve(settings['file']), sheet_name=settings['sheet'],
                              header=0 if settings['header'] else None, dtype=object, keep_default_na=False, na_values=[''])
        column = settings['word_column']
        position = column if type(column) is int else frame.columns.get_loc(column)
        if not 0 <= position < len(frame.columns):
            raise IndexError('word column is outside the sheet')
    except Exception as exc:
        raise ConfigError(f'Cannot read input sheet/word column: {exc}') from exc
    def cell(row, offset):
        if position + offset >= len(frame.columns):
            return ''
        value = row.iloc[position + offset]
        return '' if pd.isna(value) else str(value).strip()
    records, skipped, seen, direct = [], [], set(), {}
    question_lang, answer_lang = language_settings(config)
    first_row, last_row = settings.get('first_row', 0), settings.get('last_row', 0)
    last_line = 0
    for index, row in frame.iterrows():
        question, kind, tags, answer, meaning = [cell(row, i) for i in range(5)]
        if not question:
            continue
        kind = kind.lower() or 'normal'
        line = int(index) + (2 if settings['header'] else 1)
        last_line = line
        if line < first_row or (last_row and line > last_row):
            continue
        reason = ''
        if kind not in KINDS:
            reason = f'Unknown card type {kind!r}'
        elif kind in ('type', 'sentence', 'gap', 'reverse') and not answer:
            reason = 'Required answer is blank'
        elif kind == 'type' and len(answer.splitlines()) != 1:
            reason = 'Typing comparison requires a single-line answer'
        elif kind == 'reverse' and len(answer.splitlines()) != 1:
            reason = 'Write the words of a reverse card in one line, with ; between them'
        elif kind == 'reverse' and not split_answers(answer):
            reason = 'Required answer is blank'
        elif kind == 'direct' and answer and (len(answer.splitlines()) != 1 or not split_answers(answer)):
            reason = 'Write the words of a direct card in one line, with ; between them, or leave Answer blank'
        elif kind == 'gap':
            try:
                gap_answers(question, answer)
            except ValueError as exc:
                reason = str(exc)
        if reason:
            skipped.append({'row': line, 'word': question, 'source': 'input', 'message': reason})
            continue
        key = duplicate_key(kind, question, answer, question_lang, answer_lang)
        if key in direct:  # A direct card shows all the answers to its meaning.
            join_direct(direct[key], answer, card_tags(config, kind, tags), meaning)
            direct[key]['LastRow'] = line, question  # Where a finished run got to (main.mark_last_row).
            continue
        if settings['deduplicate'] and key in seen:
            continue
        seen.add(key)
        records.append(dict(Words=question, Kind=kind, Answer=answer, Meaning=meaning, Tags=card_tags(config, kind, tags), InputRow=line,
                            **subdeck(config, tags)))
        if kind == 'direct':
            direct[key] = records[-1]
        if settings['max_words'] and len(records) >= settings['max_words']:
            break
    if not records and not skipped:
        if first_row or last_row:
            span = f'{first_row or 1}–{last_row or "end"}'
            raise ConfigError(f'No words in Excel rows {span} (input.first_row/last_row); '
                              f'the last word in the sheet is in row {last_line}' if last_line
                              else 'The selected sheet/column contains no words')
        raise ConfigError('The selected sheet/column contains no words')
    if any(record['Kind'] != 'normal' for record in records):
        from app.excel_formatting import read_question_formats
        try:
            formats = read_question_formats(config, records, position)
        except Exception as exc:
            raise ConfigError(f'Cannot read Excel prompt formatting: {exc}') from exc
        for record in records:
            if record['InputRow'] in formats:
                record['QuestionRuns'] = formats[record['InputRow']]
    if any(record['Meaning'] for record in records):
        from app.excel_formatting import read_question_formats
        try:
            formats = read_question_formats(config, records, position + 4, field='Meaning', include_normal=True)
        except Exception as exc:
            raise ConfigError(f'Cannot read Excel meaning formatting: {exc}') from exc
        for record in records:
            if record['InputRow'] in formats and not record.pop('Joined', False):
                record['MeaningRuns'] = formats[record['InputRow']]
    if settings.get('order', 'excel') == 'random':
        import random
        random.shuffle(records)
    return records, skipped


def identity(row, config):
    """What makes a note the same one at the next import. A reverse card with several words goes by the first one, so
    words can be added after it later; a direct card by its meaning alone, so its answers can change."""
    qlang, alang = card_languages(config, row['Kind'])
    if row.get('FromWord'):  # Its meaning comes from the dictionaries and can change; the word cannot.
        return hashlib.sha256('\0'.join(('direct word', alang, normalize_headword(row['Answer']))).encode('utf-8')).hexdigest()
    content = '\0'.join((row['Kind'], qlang, alang, normalize_headword(row['Words']),
                         *([normalize_headword((row.get('Answers') or [row['Answer']])[0])] if row['Kind'] == 'reverse' else [])))
    return hashlib.sha256(content.encode('utf-8')).hexdigest()


def meaning_html(row, config=None):
    """Optional personal meaning, independent of dictionary caching and note IDs."""
    if (config is not None and not config.data.get('meaning', {}).get('enabled', True)) or not row.get('Meaning', '').strip():
        return ''
    if config is not None and config.data.get('meaning', {}).get('html', False):
        # Cell text is HTML; Excel formatting is ignored and unsafe markup is removed.
        from app.sources import clean_html
        text = clean_html(row['Meaning'], extra_tags=('u', 's', 'h1', 'h5', 'h6', 'code', 'pre', 'blockquote'),
                          extra_attributes=('style', 'title'))
    else:
        from app.excel_formatting import formatted_question
        text = formatted_question({'Words': row['Meaning'], 'QuestionRuns': row.get('MeaningRuns')})
    title = str(config.data.get('meaning', {}).get('title', 'meaning')).strip() if config is not None else 'meaning'
    heading = f'<div class="gt-title" dir="auto">{html.escape(title)}</div><hr class="gt-separator">' if title else ''
    if title == 'meaning':
        heading = heading.replace(' dir="auto"', '')
    return ('<div class="gt-container custom-meaning-container">' + heading + '<div class="source-content" dir="auto">' + text + '</div></div>')


def cached_exercise_audio(text, language, ctx):
    """Return only an existing valid TTS file; never generate or request audio."""
    spoken = 'no' if language in ('nb', 'nn') else language
    path = ctx.audio_dir / audio_filename(text, 'google_tts', spoken)
    restore = getattr(ctx, 'restore_audio', None)  # Taken back from the database when only kept there.
    if ctx.config.section('audio')['cache'] and (restore(path) if restore else path.is_file()):
        data = path.read_bytes()
        if len(data) >= 128 and (data.startswith(b'ID3') or (data[0] == 255 and data[1] & 224 == 224)):
            return ctx.register_audio(path)
    return ''


def exercise_audio(text, language, ctx):
    """TTS cache is keyed by text AND spoken language; no dictionary lookup."""
    cached = cached_exercise_audio(text, language, ctx)
    if cached:
        return cached
    from app.google_tts import speak
    spoken = 'no' if language in ('nb', 'nn') else language
    path = ctx.audio_dir / audio_filename(text, 'google_tts', spoken)
    data = speak(text, spoken, ctx)  # Through the worker's proxy; paused there after a 429.
    if len(data) < 128 or not (data.startswith(b'ID3') or (data[0] == 255 and data[1] & 224 == 224)):
        raise ValueError('TTS response is not an MP3')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return ctx.register_audio(path)


def render_direct(row, config):
    """A meaning on the front and only its words on the back, one line each with its recording (row['Sounds'])."""
    from app.excel_formatting import formatted_question
    from app.search_index import has_persian
    settings, (qlang, alang) = options(config, 'direct'), card_languages(config, 'direct')
    if has_persian(row['Words']) and direction(qlang) == 'ltr':  # A Persian meaning among English ones.
        qlang = 'fa'
    qname, aname = language_name(config, qlang), language_name(config, alang)
    answers = split_answers(row['Answer'])
    sounds = row.get('Sounds') or [''] * len(answers)
    title = f'<div class="gt-title">{html.escape(settings["title"])}</div>' if settings['title'] else ''
    instruction = settings['instruction'].format(question_language=qname, answer_language=aname)
    row['FrontField'] = (
        '<div class="gt-container exercise-container direct-card" dir="ltr">' + title
        + f'<div class="exercise-language">{html.escape(qname)} → {html.escape(aname)}</div>'
        + (f'<div class="exercise-instruction">{html.escape(instruction)}</div>' if instruction else '')
        + f'<div class="exercise-question" dir="{direction(qlang)}" lang="{qlang}">{formatted_question(row)}</div>'
        + (f'<div class="exercise-hint">{len(answers)} words</div>' if len(answers) > 1 else '') + '</div>')
    lines = []
    for answer, sound in zip(answers, sounds):
        first, _, rest = answer.partition(' ')
        text = (f'<span class="direct-article">{html.escape(first)}</span> {html.escape(rest)}'
                if rest and alang in ('no', 'nb', 'nn') and first.casefold() in MARKERS else html.escape(answer))
        lines.append(f'<div class="direct-row"><div class="exercise-answer" dir="{direction(alang)}" lang="{alang}">{text}</div>'
                     + (f'<div class="exercise-audio">{sound}</div>' if sound else '') + '</div>')
    row['BackField'] = ('<div class="gt-container exercise-container direct-card direct-answers' + (' direct-one' if len(lines) == 1 else '')
                        + '">' + ''.join(lines) + '</div>' + meaning_html(row, config))
    row['Identity'] = identity(row, config)
    row['AnswerDirection'] = direction(alang)
    return row


def render_exercise(row, config, parts=None):
    """Front and back of an exercise card. parts: the looked-up rows of a reverse card with several words."""
    kind = row['Kind']
    if kind == 'direct':
        return render_direct(row, config)
    settings = options(config, kind)
    qlang, alang = card_languages(config, kind)
    if row.get('FromWord'):  # Only the word was given: its meaning is asked.
        from app.answers import word_meaning
        from app.search_index import has_persian
        row['Words'] = word_meaning(row, config)
        qlang = 'fa' if has_persian(row['Words']) else qlang
    qname, aname = language_name(config, qlang), language_name(config, alang)
    instruction = settings['instruction'].format(question_language=qname, answer_language=aname)
    label = f'{qname} → {aname}' if kind in ('type', 'sentence', 'reverse') else aname
    from app.excel_formatting import formatted_question
    question = formatted_question(row)
    if kind == 'gap':
        number = 0
        def input_box(match):
            nonlocal number
            number += 1
            return (f'<input class="exercise-gap exercise-gap-entry" aria-label="Answer {number}" '
                    f'dir="{direction(alang)}" lang="{alang}" autocomplete="off" '
                    'autocapitalize="off" spellcheck="false" placeholder="…">')
        question = formatted_question(row, input_box)
    lang = qlang if kind in ('type', 'sentence', 'reverse') else alang
    header = ('<div class="gt-container exercise-container" dir="ltr">'
              f'<div class="gt-title">{html.escape(settings["title"])}</div>'
              f'<div class="exercise-language">{html.escape(label)}</div><hr class="gt-separator">'
              f'<div class="exercise-instruction">{html.escape(instruction)}</div>')
    if kind == 'listen':
        body = '<div class="exercise-audio">' + row.get('Sound', '') + '</div><div class="exercise-hint">Listen, then repeat aloud.</div>'
    else:
        gap_class = ' exercise-gap-text' if kind == 'gap' else ''
        alignment = f' style="text-align: {"right" if direction(lang) == "rtl" else "left"};"' if kind == 'gap' else ''
        body = f'<div class="exercise-question{gap_class}" dir="{direction(lang)}" lang="{lang}"{alignment}>{question}</div>'
        if kind == 'sentence':
            body += '<div class="exercise-hint">Say your answer aloud.</div>'
    if parts and len(parts) > 1:
        body += f'<div class="exercise-hint">{len(parts)} words</div>'
    row['FrontField'] = header + body + '</div>'
    if kind == 'type':
        row['FrontField'] = row['FrontField'].replace('dir="ltr">', f'dir="ltr" data-answer-direction="{direction(alang)}">', 1)
    answer = row['Words'] if kind == 'listen' else row['Answer']
    if kind == 'gap':
        answer = complete_gap(row['Words'], row['Answer'])
    answer_html = complete_gap(row['Words'], row['Answer'], markup=True) if kind == 'gap' else html.escape(answer).replace('\n', '<br>')
    gap_class = ' exercise-gap-text' if kind == 'gap' else ''
    alignment = f' style="text-align: {"right" if direction(alang) == "rtl" else "left"};"' if kind == 'gap' else ''
    back = (f'<div class="gt-container exercise-container"><div class="exercise-answer{gap_class}" dir="{direction(alang)}" lang="{alang}"{alignment}>'
            + answer_html + '</div>')
    if kind == 'listen' and row['Answer']:
        back += f'<div class="exercise-meaning" dir="{direction(qlang)}">{html.escape(row["Answer"]).replace(chr(10), "<br>")}</div>'
    # FrontSide does not replay front audio on the back; repeat it explicitly.
    back += '<div class="exercise-audio">' + row.get('Sound', '') + '</div></div>'
    row['BackField'] = meaning_html(row, config) + back
    if kind == 'reverse':  # The word and its recording first, then its dictionary card as on a normal card's back.
        from app.anki_exporter import card_content, display_sources
        cards = [''.join(card_content(part, name, config) for name in display_sources(config)) for part in parts or [row]]
        if parts:  # All the words on top, each with its recording; then their dictionary cards, word by word.
            from app.form_notes import word_jump, word_target
            words = [html.escape(part['Answer']) for part in parts]
            if len(parts) > 1 and options(config, 'normal').get('form_links', True):  # A tap on a word goes to its cards.
                words = [word_jump(number, word) if card else word for number, (word, card) in enumerate(zip(words, cards), 1)]
                cards = [word_target(number) + card if card else '' for number, card in enumerate(cards, 1)]
            back = '<div class="gt-container exercise-container word-list">' + ''.join(
                f'<div class="exercise-answer" dir="{direction(alang)}" lang="{alang}">{word}</div>'
                f'<div class="exercise-audio">{part.get("Sound", "")}</div>' for part, word in zip(parts, words)) + '</div>'
        row['BackField'] = back + meaning_html(row, config) + ''.join(cards)
    row['Identity'] = identity(row, config)
    row['AnswerDirection'] = direction(alang)
    return row
