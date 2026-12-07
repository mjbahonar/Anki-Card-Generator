import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app.app_config import Config, database_audio_dir
from app.audio_split import split_audio


def make_database(path, sources, sounds=(), entry_media=()):
    with closing(sqlite3.connect(path)) as db:
        db.executescript('CREATE TABLE results (key TEXT, source TEXT, word TEXT, content TEXT, sound TEXT, documents TEXT);'
                         'CREATE TABLE result_media (key TEXT, filename TEXT, kind TEXT, digest TEXT);'
                         'CREATE TABLE entry_media (entry_id TEXT, filename TEXT, kind TEXT, digest TEXT);'
                         'CREATE TABLE entries (id TEXT, html BLOB);')
        for index, source in enumerate(sources):
            sound = f'[sound:{sounds[index]}]' if index < len(sounds) else ''
            db.execute('INSERT INTO results VALUES(?,?,?,?,?,?)', (str(index), source, 'w', '', sound, ''))
        for name in entry_media:
            db.execute("INSERT INTO entry_media VALUES('e', ?, 'audio', 'd')", (name,))
        db.commit()


class AudioSplitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'Cache').mkdir()
        self.audio = self.root / 'Audio'
        self.audio.mkdir()
        make_database(self.root / 'Cache' / 'nor.sqlite3', ['lexin', 'lexin'], sounds=['shared.mp3'],
                      entry_media=['table.mp3'])
        make_database(self.root / 'Cache' / 'eng.sqlite3', ['fastdic'], sounds=['shared.mp3'])
        make_database(self.root / 'Cache' / 'nor.before-5.0.sqlite3', ['fastdic'])  # A backup: ignored.
        self.config = Config(self.root / 'config.toml', {
            'audio': {'directory': 'Audio'}, 'dictionary_cache': {'path': 'Cache/nor.sqlite3'}})

    def tearDown(self):
        self.temp.cleanup()

    def test_each_database_uses_its_own_folder(self):
        self.assertEqual(self.config.audio_dir(), (self.audio / 'nor').resolve())
        self.assertEqual(database_audio_dir('Audio', 'Cache/dictionaries-English.sqlite3'),
                         Path('Audio/dictionaries-English'))

    def test_recordings_move_to_their_database_by_reference_then_language(self):
        names = ['shared.mp3', 'table.mp3', 'google_tts_no_hus_1.mp3', 'google_tts_en_house_2.mp3',
                 'fastdic_us_en_house_3.mp3', 'fastdic_House_uk.mp3', 'mystery.mp3']
        for name in names:
            (self.audio / name).write_bytes(name.encode())
        dry = split_audio(self.config, dry_run=True, log=lambda *_: None)
        self.assertTrue(all((self.audio / name).exists() for name in names))
        result = split_audio(self.config, log=lambda *_: None)
        self.assertEqual(dry['per_database'], result['per_database'])
        nor, eng = self.audio / 'nor', self.audio / 'eng'
        self.assertEqual(sorted(p.name for p in nor.iterdir()),
                         ['google_tts_no_hus_1.mp3', 'shared.mp3', 'table.mp3'])
        self.assertEqual(sorted(p.name for p in eng.iterdir()),
                         ['fastdic_House_uk.mp3', 'fastdic_us_en_house_3.mp3', 'google_tts_en_house_2.mp3',
                          'shared.mp3'])
        self.assertEqual((eng / 'shared.mp3').read_bytes(), b'shared.mp3')
        self.assertEqual([p.name for p in self.audio.glob('*.mp3')], ['mystery.mp3'])
        self.assertEqual(result['kept'], {'unknown': 1})
        self.assertFalse((self.audio / 'nor.before-5.0').exists())

    def test_existing_file_is_never_overwritten(self):
        (self.audio / 'nor').mkdir()
        (self.audio / 'nor' / 'table.mp3').write_bytes(b'new')
        (self.audio / 'table.mp3').write_bytes(b'old')
        result = split_audio(self.config, log=lambda *_: None)
        self.assertEqual(result['skipped'], 1)
        self.assertEqual((self.audio / 'nor' / 'table.mp3').read_bytes(), b'new')
        self.assertEqual((self.audio / 'table.mp3').read_bytes(), b'old')


if __name__ == '__main__':
    unittest.main()
