"""A subdeck for each tag (anki.subdecks)."""
import contextlib
import io
import json
import re
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

import main
from app.anki_exporter import deck_names, note_guid, subdeck_id, write_import_csv
from app.app_config import ConfigError, load_config
from app.exercises import read_records, render_exercise
from app.run_report import build_html
from app.run_summary import summary_rows
from tests import test_text_and_reverse
from tests.test_text_and_reverse import ROOT, InputCase


class SubdeckTests(InputCase):
    sheet = test_text_and_reverse.ReverseTests.sheet

    def setUp(self):
        super().setUp()
        self.data['anki'].update(deck_name='Norsk', deck_id=7, tags='', subdecks=True)
        self.sheet([['hus', '', 'A1, home'], ['bok', '', 'a1'], ['bil', '', 'Norsk 2::Kapittel 3'], ['katt'],
                    ['to read', 'reverse', 'A1', 'lese; lære']])

    def names(self):
        return deck_names(read_records(self.config)[0], self.config)

    def test_the_first_tag_of_the_row_names_the_subdeck(self):
        self.assertEqual(self.names(), ['Norsk::A1', 'Norsk::A1', 'Norsk::Norsk_2::Kapittel_3', 'Norsk', 'Norsk::A1'])

    def test_the_deck_tag_is_for_rows_without_one(self):
        self.data['anki']['tags'] = 'Uke1, B2'
        self.assertEqual(self.names()[2:4], ['Norsk::Norsk_2::Kapittel_3', 'Norsk::Uke1'])

    def test_only_the_listed_tags_make_a_subdeck(self):
        for wanted, names in (('home', ['Norsk::home', *['Norsk'] * 4]),
                              ('A1', ['Norsk::A1', 'Norsk::A1', 'Norsk', 'Norsk', 'Norsk::A1']),
                              ('norsk 2, HOME', ['Norsk::home', 'Norsk', 'Norsk::Norsk_2::Kapittel_3', 'Norsk', 'Norsk']),
                              ('*kapittel*', ['Norsk', 'Norsk', 'Norsk::Norsk_2::Kapittel_3', 'Norsk', 'Norsk']),
                              ('A', ['Norsk'] * 5)):
            with self.subTest(wanted):
                self.data['anki']['subdeck_tags'] = wanted
                self.assertEqual(self.names(), names)
        self.assertEqual(dict(summary_rows(self.config, read_records(self.config)[0]))['Subdecks'],
                         'only for A: none, no card has one of these tags')

    def test_off_is_one_deck_and_the_same_notes(self):
        on = [note_guid(render_exercise(r, self.config) if r['Kind'] != 'normal' else r, self.config)
              for r in read_records(self.config)[0]]
        self.data['anki']['subdecks'] = False
        records = read_records(self.config)[0]
        self.assertEqual(set(self.names()), {'Norsk'})
        self.assertEqual(on, [note_guid(render_exercise(r, self.config) if r['Kind'] != 'normal' else r, self.config) for r in records])

    def test_check_says_it(self):
        row = lambda: dict(summary_rows(self.config, read_records(self.config)[0]))['Subdecks']
        self.assertEqual(row(), 'by tag: A1 (3), Norsk_2::Kapittel_3 (1) · without a tag, in the deck itself: 1')
        del self.data['anki']['subdecks']
        self.assertEqual(row(), 'off')

    def test_package_holds_the_subdecks(self):
        with patch('main.dictionary_content', lambda word, *_: 'card'), contextlib.redirect_stdout(io.StringIO()):
            main.run(self.config)
        package, = self.folder.glob('*.apkg')
        with zipfile.ZipFile(package) as archive, tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'c.db'
            path.write_bytes(archive.read('collection.anki2'))
            with contextlib.closing(sqlite3.connect(path)) as db:
                decks = {int(key): deck['name'] for key, deck in json.loads(db.execute('select decks from col').fetchone()[0]).items()}
                found = [decks[did] for did, in db.execute('select did from cards order by id')]
        self.assertEqual(sorted(found), ['Norsk', 'Norsk::A1', 'Norsk::A1', 'Norsk::A1', 'Norsk::Norsk_2::Kapittel_3'])
        self.assertEqual(decks[7], 'Norsk')
        self.assertEqual(decks[subdeck_id('Norsk::a1', self.config)], 'Norsk::A1')

    def test_the_run_report_is_made_and_names_them(self):
        self.data['output']['formats'] = ['report']
        pages = []
        def stop(config, *args, **options):
            pages.append(build_html(config, *args, **options))
            raise RuntimeError('no browser in this test')
        with patch('main.dictionary_content', lambda word, *_: 'card'), patch('app.run_report.build_html', stop), \
                contextlib.redirect_stdout(io.StringIO()):
            main.run(self.config)
        self.assertIn('A1 (3), Norsk_2::Kapittel_3 (1)', pages[0])

    def test_import_csv_has_a_deck_column_only_when_on(self):
        rows = [r for r in read_records(self.config)[0] if r['Kind'] == 'normal']
        for row in rows:
            row['FrontField'] = row['Words']
        path = self.folder / 'import.csv'
        write_import_csv(rows, path, self.config)
        text = path.read_text(encoding='utf-8-sig')
        self.assertIn('#deck column:4', text)
        self.assertIn(',Norsk::A1,hus,', text)
        self.data['anki']['subdecks'] = False
        write_import_csv(rows, path, self.config)
        self.assertNotIn('Norsk', path.read_text(encoding='utf-8-sig').replace('Norsk_2', ''))

    def test_must_be_true_or_false(self):
        text = re.sub(r'(?m)^subdecks *=.*\n', '', (ROOT / 'config.toml').read_text(encoding='utf-8'))
        path = self.folder / 'bad.toml'
        path.write_text(text.replace('\n[anki]\n', '\n[anki]\nsubdecks = "yes"\n'), encoding='utf-8')
        with self.assertRaisesRegex(ConfigError, 'anki.subdecks'):
            load_config(path, check_files=False)
