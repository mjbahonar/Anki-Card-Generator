"""Recordings kept inside the dictionary database (sound_files), so the database file alone holds them."""
from pathlib import Path
import sqlite3
import tempfile
import tomllib
import unittest

from app.dictionary_cache import DictionaryCache

MP3 = b'ID3' + bytes(300)
OTHER = b'ID3' + b'\x01' * 300


class SoundStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.store = DictionaryCache(self.folder / 'Cache' / 'd.sqlite3')
        self.store.connect().close()

    def test_a_recording_is_kept_and_read_back_by_name(self):
        self.assertFalse(self.store.has_sound('a.mp3'))
        self.store.store_sound('a.mp3', MP3)
        self.assertTrue(self.store.has_sound('a.mp3'))
        self.assertEqual(self.store.stored_sound('a.mp3'), MP3)
        self.assertIsNone(self.store.stored_sound('b.mp3'))
        self.assertIsNone(self.store.stored_sound('../a.mp3'))
        with self.assertRaises(ValueError):
            self.store.store_sound('x/a.mp3', MP3)

    def test_the_same_bytes_are_stored_once_and_kept_by_cleaning(self):
        self.store.store_sound('cambridge_us_en_book_1.mp3', MP3)
        self.store.store_sound('copy.mp3', MP3)
        db = self.store.connect()
        try:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM assets').fetchone()[0], 1)
            with db:
                self.store._clean(db)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM assets').fetchone()[0], 1)
        finally:
            db.close()

    def test_packing_a_folder_keeps_its_recordings_once(self):
        folder = self.folder / 'Audio' / 'd'
        folder.mkdir(parents=True)
        (folder / 'a.mp3').write_bytes(MP3)
        (folder / 'b.mp3').write_bytes(OTHER)
        (folder / 'broken.mp3').write_bytes(b'not audio')
        (folder / 'notes.txt').write_text('x')
        self.assertEqual(self.store.pack_sounds(folder, log=lambda _: None), (2, 0, 2))
        self.assertEqual(self.store.pack_sounds(folder, log=lambda _: None), (0, 2, 2))
        self.assertEqual(self.store.stored_sound('b.mp3'), OTHER)
        self.assertTrue((folder / 'a.mp3').is_file())  # The folder is left as it is.


class ContextTests(unittest.TestCase):
    def context(self, media=None):
        from app.app_config import Config
        from app.sources import SourceContext
        folder = Path(tempfile.mkdtemp())
        data = tomllib.loads(Path('config.toml').read_text(encoding='utf-8'))
        data['media'] = media or {'anki_directory': ''}
        data['dictionary_cache'] = {'enabled': True, 'path': str(folder / 'Cache' / 'd.sqlite3')}
        data['audio'].update(directory=str(folder / 'Audio'), enabled=True, cache=True)
        ctx = SourceContext(Config(folder / 'config.toml', data))
        self.addCleanup(ctx.close)
        return ctx

    def test_a_recording_used_by_a_run_is_kept_and_comes_back_when_the_file_is_gone(self):
        ctx = self.context()
        sound = ctx.save_audio('book', 'google_tts', MP3)
        name = sound[7:-1]
        self.assertTrue(ctx.dictionary_cache.has_sound(name))
        (ctx.audio_dir / name).unlink()
        other = self.context.__func__(self)  # A fresh context on another folder must not see it.
        self.assertEqual(other.cached_audio('book', 'google_tts'), '')
        again = type(ctx)(ctx.config)
        self.addCleanup(again.close)
        self.assertEqual(again.cached_audio('book', 'google_tts'), sound)
        self.assertEqual((ctx.audio_dir / name).read_bytes(), MP3)

    def test_a_card_recording_kept_only_in_the_database_is_found_by_name(self):
        from app.search_index import find_sound
        from app.lexin_scraper import audio_filename
        ctx = self.context()
        name = audio_filename('book', 'cambridge_us', 'en')
        ctx.dictionary_cache.store_sound(name, MP3)
        self.assertEqual(find_sound(ctx.audio_dir, 'book', 'us'), '')
        self.assertEqual(find_sound(ctx.audio_dir, 'book', 'us', ctx.dictionary_cache.has_sound), name)
        self.assertEqual(ctx.archived(name), MP3)  # Play buttons take it back from the database too.


    def test_a_deck_gets_a_recording_kept_only_in_the_database(self):
        ctx = self.context()
        sound = ctx.save_audio('book', 'google_tts', MP3)
        path = ctx.audio_dir / sound[7:-1]
        path.unlink()
        ctx.media.clear()
        ctx.register_media(path)  # A cache hit names it; the deck needs the file.
        self.assertEqual(path.read_bytes(), MP3)
        self.assertIn(path.resolve(), ctx.media)

    def test_copies_to_anki_follow_the_switch(self):
        anki = Path(tempfile.mkdtemp()) / 'collection.media'
        on = self.context({'copy': True, 'anki_directory': str(anki)})
        name = on.save_audio('book', 'google_tts', MP3)[7:-1]
        self.assertTrue((anki / name).is_file())
        (anki / name).unlink()
        off = self.context({'copy': False, 'anki_directory': str(anki)})
        off.save_audio('book', 'google_tts', MP3)
        self.assertFalse((anki / name).exists())

    def test_the_switch_must_be_true_or_false(self):
        from app.app_config import ConfigError, load_config
        text = Path('config.toml').read_text(encoding='utf-8').replace('[media]\n', '[media]\ncopy = "no"\n', 1)
        path = Path(tempfile.mkdtemp()) / 'config.toml'
        path.write_text(text, encoding='utf-8')
        with self.assertRaises(ConfigError):
            load_config(path, check_files=False)


class SettingsFormTests(unittest.TestCase):
    def test_the_anki_copy_switch_is_shown_and_saved_for_an_older_settings_file(self):
        from app.gui import config_doc
        text = Path('config.toml').read_text(encoding='utf-8')
        lines = [line for line in text.splitlines(keepends=True) if not line.startswith('copy = ')]
        path = Path(tempfile.mkdtemp()) / 'config.toml'
        path.write_text(''.join(lines), encoding='utf-8')
        form = config_doc.describe(path)
        fields = [f['key'] for tab in form['tabs'] for group in tab['groups'] for f in group['fields']
                  if group['path'] == ['media']]
        self.assertIn('copy', fields)
        updated = config_doc.apply_changes(path.read_text(encoding='utf-8'), [{'path': ['media', 'copy'], 'value': False}])
        self.assertIs(tomllib.loads(updated)['media']['copy'], False)


if __name__ == '__main__':
    unittest.main()
