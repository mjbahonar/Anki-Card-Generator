"""Direct reverse cards: a word alone (its meaning is looked up for the front), or a meaning with only its words on the back."""
import contextlib
import io
import json
import re
import sqlite3
import tomllib
import unittest
from unittest.mock import patch

import main
from app import search_index
from app.answers import find_answers
from app.dictionary_cache import pack
from app.exercises import read_records, render_exercise
from tests import test_text_and_reverse
from tests.test_text_and_reverse import ROOT, InputCase


def entry(head, kind, meaning, lang='en', example=''):
    line = lambda label, body: f'<li><dl><dt><span class="reg-text">{label}</span></dt>{body}</dl></li>'
    heads = ''.join(f'<span class="grunnform">{h}</span>' for h in head.split(','))
    return ('<ul class="search-table">' + line('oppslagsord', f'<dd lang="nb">{heads}</dd>') + f'<li><dl><dd lang="{lang}">{meaning}</dd></dl></li>'
            + line('ordklasse', f'<dd>{kind}</dd>') + ''.join(line('eksempel', f'<dd lang="nb">{e}</dd>') + f'<li><dl><dd lang="{lang}">x</dd></dl></li>'
                                                              for e in example.split('|') if e) + '</ul>')


class DirectTests(InputCase):
    sheet = test_text_and_reverse.ReverseTests.sheet

    def database(self, *entries):
        path = self.folder / 'd.sqlite3'
        db = sqlite3.connect(path)
        db.executescript('CREATE TABLE results (key TEXT PRIMARY KEY, source TEXT, word TEXT, content TEXT, sound TEXT, documents TEXT, saved_at TEXT);'
                         'CREATE TABLE entries (id TEXT PRIMARY KEY, source TEXT, variant TEXT, headword TEXT, headword_key TEXT, lexin_id TEXT, html BLOB, raw BLOB);'
                         'CREATE TABLE entry_forms (form TEXT, entry_id TEXT);')
        for number, (variant, html) in enumerate(entries):
            db.execute('INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (str(number), 'lexin', variant, 'x', 'x', str(number), pack(html), b''))
        search_index.create(db)
        search_index.update(db)
        db.commit()
        db.close()
        return path

    def run_main(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main.run(self.config)
        return output.getvalue()

    def lexin(self):
        return self.database(
            ('bokmal', entry('vite', 'verb', 'know', example='jeg vil vite det|det er godt å vite')),
            ('bokmal', entry('kjenne', 'verb', 'know')), ('bokmal', entry('ane', 'verb', 'suspect, know')),
            ('bokmal', entry('tenne', 'verb', 'light')), ('bokmal', entry('lys', 'substantiv intetkjønn', 'light')),
            ('bokmal', entry('lys', 'adjektiv', 'light')), ('bokmal', entry('lampe', 'substantiv hankjønn eller hunkjønn', '(light) bulb')),
            ('bokmal', entry('hjem', 'substantiv hankjønn eller intetkjønn', 'home; house')),
            ('bokmal', entry('kjempe-', 'prefiks', 'big')), ('bokmal', entry('stor', 'adjektiv', 'large, big')))

    def test_words_are_found_by_their_main_meaning_the_likeliest_first(self):
        path = self.lexin()
        self.assertEqual(find_answers(path, 'know', 'en')[:2], ['å vite', 'å kjenne'])
        self.assertEqual(find_answers(path, 'to light', 'en'), ['å tenne'])
        self.assertEqual(find_answers(path, 'a light', 'en'), ['et lys'])
        self.assertEqual(set(find_answers(path, 'light', 'en')), {'å tenne', 'lys'})  # Noun and adjective: no article.
        self.assertEqual(find_answers(path, 'house', 'en'), ['hjem'])  # en or et: neither is claimed.
        self.assertEqual(find_answers(path, 'big', 'en'), ['stor'])
        self.assertEqual(find_answers(path, 'bulb', 'en'), [])
        self.assertEqual(find_answers(path, 'know / big', 'en')[0], 'å vite')
        for odd in ('', ' ; ', '"', 'a"b', 'OR', 'NEAR('):
            self.assertEqual(find_answers(path, odd, 'en'), [])

    def test_a_run_makes_the_cards_and_says_why_one_is_left_out(self):
        self.lexin()
        self.data['input'].pop('mark_last_row', None)  # The settings of whoever runs the tests may have it on.
        self.data['sources']['lexin']['enabled'] = False  # No dictionary to look xyzzy up in as a word.
        self.sheet([['know', 'direct'], ['fast', 'direct', 'A', 'rask'], ['xyzzy', 'direct'], ['fast', 'direct', 'B', 'fort; rask', 'note']])
        output = self.run_main()
        self.assertIn('å vite; å kjenne', output)
        self.assertIn('no saved Lexin word means "xyzzy"', output)
        saved = [json.loads(p.read_text(encoding='utf-8')) for p in self.folder.glob('*.json') if not p.stem.endswith('errors')]
        rows = next(value for data in saved for value in data.values() if isinstance(value, list) and value and 'FrontField' in value[0])
        self.assertEqual([row['Words'] for row in rows], ['know', 'fast'])
        self.assertEqual(rows[1]['Answer'], 'rask; fort')
        self.assertIn('Done up to row 5 (fast)', output)  # Not row 3: its other answer is in row 5.

    def test_a_persian_meaning_among_english_ones(self):
        self.database(('bokmal-persian', entry('bok', 'substantiv hankjønn eller hunkjønn', 'کتاب', 'fa')))
        self.sheet([['کتاب', 'direct']])
        self.assertIn('en bok', self.run_main())

    def words_run(self, rows, contents):
        self.sheet(rows)
        with patch('main.dictionary_content', side_effect=lambda name, word, number, context: contents.get(word, '')) as asked:
            output = self.run_main()
        saved = [json.loads(p.read_text(encoding='utf-8')) for p in self.folder.glob('*.json') if not p.stem.endswith('errors')]
        cards = next((v for data in saved for v in data.values() if isinstance(v, list) and v and 'FrontField' in v[0]), [])
        return output, cards, [call.args[1] for call in asked.call_args_list]

    def test_a_norwegian_word_alone_gets_its_meaning_on_the_front_and_the_whole_card_on_the_back(self):
        self.lexin()
        tiende = entry('tiende', 'adjektiv', 'tenth') + entry('tie', 'verb', 'keep silent')
        output, cards, asked = self.words_run(
            [['tiende', 'direct', 'A'], ['gleder', 'direct'], ['know', 'direct'], ['uten', 'direct'], ['ingen', 'direct'], ['large', 'direct', '', 'stor']],
            {'tiende': tiende, 'gleder': entry('glede', 'substantiv', 'joy') + entry('glede', 'verb', 'please'), 'uten': entry('uten', 'preposisjon', '')})
        self.assertEqual(asked, ['tiende', 'gleder', 'uten', 'ingen'])  # know is a meaning; large has its answer.
        self.assertEqual([card['Words'] for card in cards], ['tenth', 'joy\nplease', 'know', 'large'])
        self.assertEqual([card['Answer'] for card in cards][:2], ['tiende', 'gleder'])
        self.assertIn('tenth', cards[0]['FrontField'])
        self.assertNotIn('tiende', cards[0]['FrontField'])
        self.assertIn('tiende', cards[0]['BackField'])
        self.assertIn('keep silent', cards[0]['BackField'])  # The whole dictionary card.
        self.assertTrue({'A', 'direct'} <= set(cards[0]['Tags']))
        self.assertIn('give no meaning for the front', output)
        self.assertIn('no dictionary has this word', output)

    def test_a_word_alone_stays_the_same_note_when_its_meaning_changes(self):
        card = lambda html: render_exercise({'Kind': 'reverse', 'Words': 'x', 'Answer': 'første', 'Meaning': '', 'FromWord': True, 'lexin': html}, self.config)
        one, two = card(entry('første', 'adjektiv', 'first')), card(entry('første', 'adjektiv', 'نخست', 'fa'))
        self.assertEqual(one['Identity'], two['Identity'])
        self.assertIn('dir="rtl"', two['FrontField'])

    def test_a_word_whose_dictionary_failed_is_left_out_and_said(self):
        self.lexin()
        self.sheet([['tiende', 'direct'], ['know', 'direct']])
        with patch('main.dictionary_content', side_effect=RuntimeError('net::ERR_CONNECTION_CLOSED')):
            output = self.run_main()
        self.assertIn('Left out: tiende', output)
        self.assertIn('Words saved: 1/2', output)

    def test_only_the_direct_card_of_a_failed_word_is_reported_as_left_out(self):
        self.lexin()
        self.data['output']['formats'] = ['json', 'report']
        self.sheet([['first', 'reverse', '', 'første'], ['første', 'direct'], ['qqa', 'direct'], ['qqb', 'direct']])
        with patch('main.dictionary_content', side_effect=RuntimeError('net::ERR_CONNECTION_CLOSED')), \
                patch('app.run_report.write_report', return_value=[]) as written:
            output = self.run_main()
        self.assertEqual([(e['kind'], e['saved']) for e in written.call_args.args[1].words], [('reverse', True)] + [('reverse', False)] * 3)
        self.assertEqual(output.count('Looking in the saved words'), 1)

    def test_rows_with_one_meaning_are_one_card(self):
        self.sheet([['fast', 'direct', 'A', 'rask', 'one'], ['Fast', 'direct', 'B', 'fort؛ rask', 'two'], ['fast', 'reverse', '', 'rask']])
        records, skipped = read_records(self.config)
        self.assertEqual(skipped, [])
        self.assertEqual([(r['Kind'], r['Answer'], r['Meaning']) for r in records], [('direct', 'rask; fort', 'one\ntwo'), ('reverse', 'rask', '')])
        self.assertTrue({'A', 'B', 'direct'} <= set(records[0]['Tags']))

    def test_the_card_has_only_the_words_and_stays_the_same_note(self):
        card = lambda answer, **more: render_exercise({'Kind': 'direct', 'Words': 'know <b>', 'Answer': answer, 'Meaning': '', **more}, self.config)
        two = card('å vite; å <kjenne>', Sounds=['[sound:a.mp3]', ''])
        self.assertIn('know &lt;b&gt;', two['FrontField'])
        self.assertIn('2 words', two['FrontField'])
        self.assertNotIn('vite', two['FrontField'])
        self.assertIn('<span class="direct-article">å</span> vite', two['BackField'])
        self.assertIn('&lt;kjenne&gt;', two['BackField'])
        self.assertEqual(two['BackField'].count('exercise-audio'), 1)
        one = card('å vite')
        self.assertIn('direct-one', one['BackField'])
        self.assertNotIn('words</div>', one['FrontField'])
        self.assertEqual(one['Identity'], two['Identity'])  # Answers can change later.
        self.assertNotIn('direct-article', card('å')['BackField'])

    def test_every_answer_gets_its_own_recording(self):
        self.data['audio']['enabled'] = True
        self.sheet([['know', 'direct', '', 'å vite; å kjenne']])
        with patch('main.select_audio', side_effect=lambda word, number, context, spoken: f'[sound:{word}.mp3]') as audio:
            output = self.run_main()
        self.assertEqual([(c.args[0], c.kwargs['spoken']) for c in audio.call_args_list], [('vite', 'å vite'), ('kjenne', 'å kjenne')])
        self.assertIn('vite.mp3 and 1 more', output)

    def test_an_older_settings_file_shows_the_section(self):
        from app.gui import config_doc
        import tomlkit
        older = re.sub(r'(?s)\[cards\.direct\].*?\n\n', '', (ROOT / 'config.toml').read_text(encoding='utf-8'))
        shown = tomlkit.dumps(config_doc._with_added(tomlkit.parse(older)))
        self.assertEqual(tomllib.loads(shown)['cards']['direct']['tag'], 'direct')

    def test_another_programs_settings_file_gets_nothing_added(self):
        from app.gui import config_doc
        text = '[input]\nfile = "a.xlsx"\nheader = true\n'  # flash-cards' cards.toml.
        self.assertEqual(config_doc.apply_changes(text, [{'path': ['input', 'header'], 'value': False}]), text.replace('true', 'false'))


if __name__ == '__main__':
    unittest.main()
