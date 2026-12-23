import unittest

from app.dictionary_cache import indirect_bases
from app.form_notes import describe_forms
from app.lexin_scraper import form_note, merge_form_notes


class MergeFormNotesTests(unittest.TestCase):
    def test_one_note_per_base_word(self):
        content = ('OWN' + form_note('var', 'vare') + 'A1' + form_note('var', 'være') + 'B1'
                   + form_note('var', 'vare') + 'A2' + form_note('var', 'være') + 'B2')
        merged = merge_form_notes(content)
        self.assertEqual(merged, 'OWN' + form_note('var', 'vare') + 'A1A2' + form_note('var', 'være') + 'B1B2')
        self.assertEqual(merged.count('lexin-form-note'), 2)

    def test_unchanged_without_repeats(self):
        for content in ('', 'plain', 'x' + form_note('gikk', 'gå') + 'y',
                        'x' + form_note('var', 'vare') + 'a' + form_note('var', 'være') + 'b'):
            self.assertEqual(merge_form_notes(content), content)


def entry(word_class, table):
    return ('<div class="gt-container lexin-container"><dt><span>Bokmål</span><span class="nor-text-new">ordklasse</span></dt>'
            f'<dd lang="nb"><span>{word_class}</span></dd>{table}</div>')


NOUN = ('<table><tr><th colspan="2">entall</th><th colspan="2">flertall</th></tr>'
        '<tr><th>ubestemt form</th><th>bestemt form</th><th>ubestemt form</th><th>bestemt form</th></tr>'
        '<tr><td><em>en</em> glede</td><td>gleden</td><td><span>gleder</span><button>▶</button></td><td>gledene</td></tr></table>')
VERB = ('<table><tr><th>infinitiv</th><th>presens</th><th>preteritum</th><th>presens perfektum</th></tr>'
        '<tr><td rowspan="2"><em>å</em> glede</td><td rowspan="2">gleder</td><td>gleda</td><td><em>har</em> gleda</td></tr>'
        '<tr><td>gledet</td><td><em>har</em> gledet</td></tr></table>'
        '<table><tr><th colspan="2">perfektum partisipp</th></tr><tr><th>intetkjønn</th><th>flertall</th></tr>'
        '<tr><td>gledet</td><td>gledede</td></tr></table>')


class DescribeFormsTests(unittest.TestCase):
    def text(self, word, body):
        import re
        content = describe_forms(form_note(word, 'glede') + body)
        self.assertEqual(indirect_bases(content), ['glede'])
        self.assertTrue(content.endswith(body))
        note = content[:-len(body)].replace('</div><div>', '\n')
        return re.sub(r'<[^>]+>', '', note)

    def test_the_headings_above_the_form_name_it(self):
        self.assertEqual(self.text('gleder', entry('substantiv', NOUN)),
                         'gleder is the plural indefinite form of glede (flertall ubestemt form)')
        self.assertEqual(self.text('Gledene', entry('substantiv', NOUN)),
                         'Gledene is the plural definite form of glede (flertall bestemt form)')

    def test_spanning_cells_and_repeated_participles(self):
        self.assertEqual(self.text('gledet', entry('verb', VERB)),
                         'gledet is the past and past participle form of å glede (preteritum, perfektum partisipp)')

    def test_one_line_per_word_class(self):
        self.assertEqual(self.text('gleder', entry('verb', VERB) + entry('substantiv', NOUN)),
                         'gleder is the present form of å glede (verb · presens)\n'
                         'gleder is the plural indefinite form of glede (noun · flertall ubestemt form)')

    def test_english_cards(self):
        def forms(*items):
            return '<div class="dict-forms">' + ''.join(
                f'<span class="dict-form"><span class="dict-form-label">{label}</span><b dir="ltr">{form}</b></span>'
                for label, form in items) + '</div>'
        self.assertEqual(self.text('ran', forms(('past simple', 'ran'), ('past participle', 'run'))),
                         'ran is the past simple form of glede')
        self.assertEqual(self.text('cars', forms(('شکل جمع', 'cars'))), 'cars is the plural form of glede (شکل جمع)')

    def test_a_list_on_top_says_everything_the_word_can_be(self):
        import re
        own = entry('substantiv<i>hankjønn</i>', '') * 2
        neuter = entry('adjektiv', '<table><tr><th colspan="2">entall</th></tr><tr><th>hankjønn/hunkjønn</th><th>intetkjønn</th></tr>'
                                   '<tr><td>lys</td><td>lyst</td></tr></table>')
        verb = entry('verb', '<table><tr><th>perfektum partisipp</th></tr><tr><td>lyst</td></tr></table>')
        saved = (own + form_note('lyst', 'lys') + neuter + form_note('lyst', 'lyse') + verb
                 + form_note('lyst', 'lysne') + entry('verb', ''))
        content = describe_forms(saved)
        self.assertTrue(content.endswith(saved))  # Each group keeps its short note.
        self.assertEqual(re.sub(r'<[^>]+>', '', content[:-len(saved)].replace('</div><div>', '\n')).split('\n'), [
            'lyst is a word itself: noun (substantiv)', 'lyst is the neuter form of lys (entall intetkjønn)',
            'lyst is the past participle form of å lyse (perfektum partisipp)', 'lyst is a form of lysne'])
        self.assertEqual(indirect_bases(content), ['lys', 'lyse', 'lysne'])

    def test_an_english_word_with_its_own_card(self):
        own = '<div class="dict-hw">absorbed</div><span class="dict-pos-en" dir="ltr">adjective</span>'
        content = describe_forms(own + form_note('absorbed', 'absorb') + 'card')
        self.assertIn('<strong>absorbed</strong> is a word itself: <strong>adjective</strong></div>'
                      '<div><strong>absorbed</strong> is a form of <b>absorb</b>', content)

    def test_unknown_forms_keep_the_plain_note(self):
        for body in ('', 'x', entry('substantiv', NOUN)):
            content = form_note('gledelig', 'glede') + body
            self.assertEqual(describe_forms(content), content)
            self.assertEqual(indirect_bases(content), ['glede'])
        self.assertEqual(describe_forms(''), '')


class FormLinkTests(unittest.TestCase):
    @staticmethod
    def linked(content):
        """[(line, text right after the place it goes to)]"""
        import re
        from app.form_notes import link_forms
        card = link_forms(describe_forms(content))
        lines = re.findall(r"!=='(\d+)'.*?this\.blur\(\)\">(.*?)</button>", card)
        places = dict(re.findall(r'data-form="(\d+)">(?:<button.*?</button>)?</div>(?=(.{0,400}))', card, re.S))
        return [(re.sub('<[^>]+>', '', line), places[number]) for number, line in lines]

    def test_each_line_goes_to_its_entry(self):
        own = entry('substantiv', '')
        verb = entry('verb', '<table><tr><th>perfektum partisipp</th></tr><tr><td>lyst</td></tr></table>')
        found = self.linked(own * 2 + form_note('lyst', 'lyse') + verb + form_note('lyst', 'lysne') + entry('verb', ''))
        self.assertEqual([line.split(' (')[0] for line, _ in found], [
            'lyst is a word itself: noun', 'lyst is the past participle form of å lyse', 'lyst is a form of lysne'])
        self.assertTrue(found[0][1].startswith(own))
        self.assertTrue(found[1][1].startswith(form_note('lyst', 'lyse')))
        self.assertTrue(found[2][1].startswith(form_note('lyst', 'lysne')))

    def test_two_word_classes_of_one_base_word(self):
        found = self.linked(form_note('gleder', 'glede') + entry('verb', VERB) + entry('substantiv', NOUN))
        self.assertIn('verb', found[0][0])
        self.assertTrue(found[0][1].startswith(entry('verb', VERB)[:400]))
        self.assertIn('noun', found[1][0])
        self.assertTrue(found[1][1].startswith(entry('substantiv', NOUN)[:400]))

    def test_dictionary_page_buttons_carry_no_code(self):
        from app.form_notes import link_forms, page_links
        content = describe_forms(entry('substantiv', '') + form_note('lyst', 'lyse') + entry('verb', ''))
        self.assertIn('onclick', link_forms(content))
        page = page_links(content)
        self.assertIn('class="form-jump" data-to="1"', page)
        self.assertIn('class="form-jump" data-to="2"', page)
        self.assertNotRegex(page, 'class="form-jump" onclick')
        self.assertEqual((page_links(''), page_links('plain card')), ('', 'plain card'))

    def test_nothing_to_choose_from_stays_as_it_is(self):
        from app.form_notes import link_forms
        for content in ('', 'plain card', describe_forms(form_note('gleder', 'glede') + entry('substantiv', NOUN)),
                        form_note('gledelig', 'glede')):
            self.assertEqual(link_forms(content), content)

    def test_the_switch_and_both_card_structures(self):
        import tomllib
        from pathlib import Path
        from app.anki_exporter import note_values, vocabulary_back
        from app.app_config import Config, ConfigError
        from app.exercises import render_exercise, validate_cards
        path = Path(__file__).resolve().parents[1] / 'config.toml'
        content = describe_forms(entry('substantiv', '') + form_note('lyst', 'lyse') + entry('verb', ''))
        for value, expected in ((None, True), (True, True), (False, False)):
            data = tomllib.loads(path.read_text(encoding='utf-8'))
            data['sources']['lexin']['enabled'] = True
            data['language']['source'] = 'no'
            data['cards']['normal'].pop('form_links', None)
            if value is not None:
                data['cards']['normal']['form_links'] = value
            row = {'Kind': 'normal', 'Words': 'lyst', 'FrontField': 'lyst', 'lexin': content}
            for compact in ([], [data['anki']['deck_id']]):
                data['anki']['compact_decks'] = compact
                config = Config(path, data)
                self.assertEqual('form-jump' in vocabulary_back(row, config), expected)
                self.assertEqual('form-jump' in ''.join(note_values(row, config)), expected)
            card = render_exercise({**row, 'Kind': 'reverse', 'Words': 'desire', 'Answer': 'lyst'}, config)
            self.assertEqual('form-jump' in card['BackField'], expected)
            self.assertEqual(row['lexin'], content)  # The looked-up result itself never changes.
        data['cards']['normal']['form_links'] = 'yes'
        with self.assertRaises(ConfigError):
            validate_cards(data)

    def test_the_settings_window_offers_it_to_older_files(self):
        import tomlkit
        from app.gui import config_doc
        text = '[cards]\n[cards.normal]\ntag = "normal"\n\n# Next\n[cards.type]\ntag = "type"\n'
        shown = tomlkit.dumps(config_doc._with_added(tomlkit.parse(text)))
        self.assertIs(tomlkit.parse(shown)['cards']['normal']['form_links'], True)
        self.assertLess(shown.index('form_links'), shown.index('# Next'))


if __name__ == '__main__':
    unittest.main()
