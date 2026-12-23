"""Stable V4 Anki schema, configurable presentation and referenced media only."""
import html
from pathlib import Path
import re
from app.lexin_scraper import normalize_headword
from app.sources import SOURCE_SPECS, supported
from app.exercises import EXERCISE_FIELDS, KINDS, meaning_html

FIELDS = ['Word', 'FrontField', *SOURCE_SPECS, 'Info']
# The note type of the decks in anki.compact_decks: every dictionary together in Back. Never rename, add or reorder a
# field here: shared decks already have it.
COMPACT_FIELDS = ['Word', 'Front', 'Back', 'Info']
COMPACT_MODEL_ID = 1559328452
COMPACT_MODEL_NAME = 'Vocabulary Compact'


def is_compact(config):
    """Does the deck in use have the four fields Word, Front, Back, Info instead of one for each dictionary?"""
    settings = config.section('anki')
    return settings['deck_id'] in settings.get('compact_decks', [])


def vocabulary_model(config):
    """(ID, name, fields, template) of the note type of normal cards."""
    settings = config.section('anki')
    if is_compact(config):
        return COMPACT_MODEL_ID, COMPACT_MODEL_NAME, COMPACT_FIELDS, {
            'name': 'Vocabulary', 'qfmt': '<div class="front">{{Front}}</div>',
            'afmt': '{{FrontSide}}<hr id="answer">\n{{Back}}\n{{#Info}}{{Info}}{{/Info}}'}
    return settings['model_id'], 'Unified Vocabulary V5', FIELDS, {
        'name': 'Vocabulary', 'qfmt': '<div class="front">{{FrontField}}</div>', 'afmt': answer_template(config)}


def display_sources(config):
    return [name for name, options in config.section('sources').items()
            if options['enabled'] and supported(name, config.section('language')['source'])]


def info_html(config):
    info = config.section('info')
    if not info['enabled']:
        return ''
    return ('<div class="gt-container info-container"><div class="gt-title">'
            + html.escape(info['title']) + '</div><hr class="gt-separator">'
            '<div class="gt-text info-text">' + html.escape(info['text'])
            + '<div class="info-link-wrapper"><a class="info-link" href="'
            + html.escape(info['url'], quote=True) + '" target="_blank" rel="noopener">'
            + html.escape(info['link_text']) + '</a></div></div></div>')


def tags_html(row, config):
    """With anki.show_tags, the card's tags in a line at the end of its back, without its type's own tag (normal)."""
    if not config.section('anki').get('show_tags', False):
        return ''
    from app.exercises import options
    own = options(config, row.get('Kind', 'normal'))['tag']
    tags = ''.join(f'<span class="card-tag">{html.escape(tag)}</span>' for tag in row.get('Tags', []) if tag != own)
    return f'<div class="card-tags" dir="ltr">{tags}</div>' if tags else ''


def card_footer(row, config):
    """The Info field: the tags, then Info, which stays last. No field or template of its own, so every note type,
    also the ones already in Anki, can show them."""
    return tags_html(row, config) + info_html(config)


def answer_template(config):
    body = '\n'.join('{{#' + name + '}}{{' + name + '}}{{/' + name + '}}'
                     for name in (display_sources(config) or [next(iter(SOURCE_SPECS))]))
    return '{{FrontSide}}<hr id="answer">\n' + body + '\n{{#Info}}{{Info}}{{/Info}}'


def card_content(row, name, config):
    """A dictionary's part of a card. With cards.normal.form_links, the list of everything the word can be goes to
    its entries when tapped."""
    from app.exercises import options
    from app.form_notes import link_forms
    content = str(row.get(name, '') or '')
    return link_forms(content) if options(config, 'normal').get('form_links', True) else content


def vocabulary_back(row, config):
    """A normal card's back without Info: the personal meaning, then every dictionary in its order."""
    return meaning_html(row, config) + ''.join(card_content(row, name, config) for name in display_sources(config))


def row_back(row, config):
    back = vocabulary_back(row, config) if row.get('Kind', 'normal') == 'normal' else row.get('BackField', '')
    return back + str(row.get('Info', '') or '')


def exercise_model_id(kind, config):
    return config.data.get('practice', {}).get('model_id_base', 1559328500) + KINDS.index(kind) - 1


def kind_box(kind, content):
    return f'<div class="kind kind-{kind}">{content}</div>'


def exercise_model_name(kind):
    return 'Vocabulary Exercise · ' + kind


def note_values(row, config):
    if row.get('Kind', 'normal') != 'normal':
        return [row['Identity'], html.escape(row['Words']), html.escape(row['Answer']), row['FrontField'],
                row['BackField'], row.get('Sound', ''), row.get('Info', '')]
    if is_compact(config):
        return [html.escape(row['Words']), row['FrontField'], vocabulary_back(row, config), str(row.get('Info', '') or '')]
    values = {'Word': html.escape(row['Words']), 'FrontField': row['FrontField'],
              **{name: card_content(row, name, config) for name in SOURCE_SPECS}, 'Info': row.get('Info', '')}
    # Reuse the first displayed source field to keep the published schema intact.
    # With all sources disabled, the existing first source field holds only meaning.
    active = display_sources(config)
    first = next(iter(active or SOURCE_SPECS))
    personal_meaning = meaning_html(row, config)
    if personal_meaning:
        values[first] = personal_meaning + (str(values.get(first, '') or '') if active else '')
    return [str(values.get(name, '') or '') for name in FIELDS]


def note_guid(row, config):
    import genanki
    settings = config.section('anki')
    kind = row.get('Kind', 'normal')
    # The same for both structures: a compact deck never gets a second note for a word Anki already has in this deck.
    if kind != 'normal':
        return genanki.guid_for(exercise_model_id(kind, config), settings['deck_id'], row['Identity'])
    return genanki.guid_for(settings['model_id'], settings['deck_id'],
                           config.section('language')['source'], normalize_headword(row['Words']))


def deck_names(rows, config):
    """The full deck name of every row: the deck, or its subdeck (anki.subdecks). Anki does not tell a1 from A1 in deck
    names, so the spelling that came first is used."""
    names, seen = [], {}
    for row in rows:
        name = config.section('anki')['deck_name']
        for part in row.get('Subdeck', '').split('::') if row.get('Subdeck') else ():
            name = seen.setdefault(f'{name}::{part}'.casefold(), f'{name}::{part}')
        names.append(name)
    return names


def subdeck_id(name, config):
    """A fixed ID for a subdeck, made from the deck's ID and the rest of the name."""
    import hashlib
    settings = config.section('anki')
    rest = name[len(settings['deck_name']):].casefold()
    return (1 << 52) + int(hashlib.sha256(f'{settings["deck_id"]}{rest}'.encode('utf-8')).hexdigest()[:12], 16)


def write_import_csv(rows, path, config):
    """Positional field mapping supports distinct existing note types in one file."""
    import csv
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        subdecks = config.section('anki').get('subdecks', False)
        stream.write('#separator:Comma\n#html:true\n#notetype column:1\n#tags column:2\n#guid column:3\n'
                     + ('#deck column:4\n' if subdecks else ''))
        writer = csv.writer(stream)
        for row, deck in zip(rows, deck_names(rows, config)):
            kind = row.get('Kind', 'normal')
            name = vocabulary_model(config)[1] if kind == 'normal' else exercise_model_name(kind)
            values = note_values(row, config)
            writer.writerow([name, ' '.join(row.get('Tags', [])), note_guid(row, config), *([deck] if subdecks else []), *values, *([''] * (len(FIELDS) - len(values)))])


def generate_anki_package(rows, output_path, config, media_files):
    import genanki
    settings = config.section('anki')
    from app.card_style import read_style
    css = read_style(config.resolve(config.section('style')['file']))
    model_id, model_name, fields, template = vocabulary_model(config)
    model = genanki.Model(model_id, model_name, fields=[{'name': name} for name in fields], templates=[template],
                          css=css, sort_field_index=0)
    decks = {settings['deck_name']: genanki.Deck(settings['deck_id'], settings['deck_name'])}
    exercise_models = {}
    references = set()
    for row, deck_name in zip(rows, deck_names(rows, config)):
        if deck_name not in decks:
            decks[deck_name] = genanki.Deck(subdeck_id(deck_name, config), deck_name)
        word = row['Words']
        values = note_values(row, config)
        kind = row.get('Kind', 'normal')
        selected_model = model
        if kind != 'normal':
            if kind not in exercise_models:
                typed = ('<div class="exercise-type-answer">{{type:Answer}}</div>'
                         '<script>(function(){var front=document.querySelector("[data-answer-direction]");'
                         'var answer=document.getElementById("typeans");if(front&&answer){'
                         'var direction=front.getAttribute("data-answer-direction");answer.setAttribute("dir",direction);'
                         'answer.style.direction=direction;answer.style.textAlign=direction==="rtl"?"right":"left";}})();</script>') if kind == 'type' else ''
                exercise_models[kind] = genanki.Model(
                    exercise_model_id(kind, config), exercise_model_name(kind),
                    fields=[{'name': name} for name in EXERCISE_FIELDS],
                    # The type's class is in the template, so a style's colours also reach notes made before it.
                    templates=[{'name': kind, 'qfmt': kind_box(kind, '{{Front}}' + typed),
                                'afmt': '{{FrontSide}}<hr id="answer">' + kind_box(kind, '{{Back}}') + '{{#Info}}{{Info}}{{/Info}}'}],
                    css=css, sort_field_index=1)
            selected_model = exercise_models[kind]
        guid = note_guid(row, config)
        decks[deck_name].add_note(genanki.Note(model=selected_model, fields=values, guid=guid, tags=row.get('Tags', [])))
        content = ''.join(values)
        references.update(re.findall(r'\[sound:([^\]]+)\]', content))
        references.update(re.findall(r'<(?:img|audio)[^>]+src=["\']([^"\']+)', content))
    references.update(re.findall(r'url\(["\']?([^"\')]+)', css))
    package = genanki.Package(list(decks.values()))
    package.media_files = [str(Path(path).resolve()) for path in sorted(set(media_files))
                           if Path(path).is_file() and Path(path).name in references]
    package.write_to_file(str(output_path))
