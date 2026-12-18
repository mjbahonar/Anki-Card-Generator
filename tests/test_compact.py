"""Decks with the four fields Word, Front, Back, Info (anki.compact_decks)."""
import contextlib
import io
import json
import re
import sqlite3
import tempfile
import tomllib
import zipfile
from pathlib import Path
from unittest.mock import patch

import main
from app.anki_exporter import COMPACT_FIELDS, COMPACT_MODEL_ID, FIELDS, note_guid, note_values, row_back, write_import_csv
from app.app_config import ConfigError, load_config
from app.exercises import read_records
from app.gui import config_doc, tools
from app.run_summary import summary_rows
from tests import test_text_and_reverse
from tests.test_text_and_reverse import ROOT, InputCase

ROW = {'Words': 'hus', 'Kind': 'normal', 'FrontField': 'hus [sound:a.mp3]', 'Meaning': 'a house', 'lexin': '<p>L</p>',
       'dict_com': '<p>D</p>', 'Info': '<p>About</p>'}


class CompactTests(InputCase):
    sheet = test_text_and_reverse.ReverseTests.sheet

    def setUp(self):
        super().setUp()
        self.data['anki'].update(deck_name='Shared', deck_id=7, compact_decks=[7], tags='', subdecks=False)
        self.data['sources'] = {'lexin': {'enabled': True}, 'dict_com': {'enabled': True}, 'cambridge': {'enabled': False}}

    def test_everything_but_info_is_in_back(self):
        word, front, back, info = note_values(ROW, self.config)
        self.assertEqual((word, front, info), ('hus', 'hus [sound:a.mp3]', '<p>About</p>'))
        order = [back.index(text) for text in ('a house', '<p>L</p>', '<p>D</p>')]
        self.assertEqual(order, sorted(order))
        self.assertEqual(back + info, row_back(ROW, self.config))  # The same card as the preview and the full structure.
        self.data['meaning'] = {'enabled': False}
        self.assertEqual(note_values(ROW, self.config)[2], '<p>L</p><p>D</p>')

    def test_other_decks_keep_their_fields_and_every_note_its_identity(self):
        compact = note_guid(ROW, self.config)
        self.data['anki']['compact_decks'] = [8]
        self.assertEqual(len(note_values(ROW, self.config)), len(FIELDS))
        self.assertEqual(note_guid(ROW, self.config), compact)

    def test_package(self):
        self.sheet([['hus'], ['fast', 'reverse', '', 'rask; fort'], ['to read', 'type', '', 'lese']])
        with patch('main.dictionary_content', lambda name, word, *_: f'<p>{name} {word}</p>'), \
                contextlib.redirect_stdout(io.StringIO()):
            main.run(self.config)
        package, = self.folder.glob('*.apkg')
        with zipfile.ZipFile(package) as archive, tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'c.db'
            path.write_bytes(archive.read('collection.anki2'))
            with contextlib.closing(sqlite3.connect(path)) as db:
                models = json.loads(db.execute('select models from col').fetchone()[0])
                notes = dict(db.execute('select mid, flds from notes'))
        self.assertEqual([f['name'] for f in models[str(COMPACT_MODEL_ID)]['flds']], COMPACT_FIELDS)
        self.assertNotIn(str(self.data['anki']['model_id']), models)
        self.assertEqual(len(notes), 3)
        self.assertIn('<p>lexin hus</p><p>dict_com hus</p>', notes[COMPACT_MODEL_ID].split('\x1f')[2])

    def test_import_csv(self):
        path = self.folder / 'import.csv'
        write_import_csv([ROW], path, self.config)
        self.assertIn('\nVocabulary Compact,', path.read_text(encoding='utf-8-sig'))

    def test_check_says_it(self):
        self.sheet([['hus']])
        row = lambda: dict(summary_rows(self.config, read_records(self.config)[0]))['Card fields']
        self.assertEqual(row(), 'compact: Word, Front, Back, Info')
        del self.data['anki']['compact_decks']
        self.assertEqual(row(), 'full: one for each dictionary')


class CompactSettingsTests(InputCase):
    def text(self, **lines):
        text = re.sub(r'(?m)^compact_decks *=.*\n', '', (ROOT / 'config.toml').read_text(encoding='utf-8'))
        return text.replace('\n[anki]\n', '\n[anki]\n' + ''.join(f'{key} = {value}\n' for key, value in lines.items()))

    def test_must_be_deck_ids(self):
        path = self.folder / 'bad.toml'
        for value in ('"7"', '["7"]', '[0]', 'true'):
            path.write_text(self.text(compact_decks=value), encoding='utf-8')
            with self.subTest(value), self.assertRaisesRegex(ConfigError, 'anki.compact_decks'):
                load_config(path, check_files=False)

    def test_the_window_saves_numbers_also_into_an_empty_list(self):
        for text in (self.text(), self.text(compact_decks='[]'), self.text(compact_decks='[5]')):
            saved = config_doc.apply_changes(text, [{'path': ['anki', 'compact_decks'], 'value': '[5, 7]'}])
            self.assertEqual(tomllib.loads(saved)['anki']['compact_decks'], [5, 7])
            for bad in ('["a"]', '[', '5'):
                with self.assertRaises(config_doc.EditError):
                    config_doc.apply_changes(text, [{'path': ['anki', 'compact_decks'], 'value': bad}])

    def test_an_imported_file_does_not_change_the_fields_of_decks_here(self):
        decks = lambda *ids: [{'path': ['anki', 'saved_decks'], 'decks': [[f'Deck {i}', i] for i in ids]}]
        here = config_doc.apply_changes(self.text(compact_decks='[11]'), decks(11, 12))
        there = config_doc.apply_changes(self.text(compact_decks='[12, 13]'), decks(11, 12, 13))
        merged, _ = tools.merge_imported_settings(here, there, self.folder)
        self.assertEqual(sorted(tomllib.loads(merged)['anki']['compact_decks']), [11, 13])
