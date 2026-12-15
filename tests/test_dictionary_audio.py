"""Headword audio from the Oxford Learner's and Cambridge pages (audio providers oxford and cambridge)."""
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import Mock

import requests

from app.app_config import Config, ConfigError, load_config
from app.dictionary_audio import add_play_buttons, find_recording
from app.sources import SourceContext, select_audio

ROOT = Path(__file__).resolve().parents[1]
MP3 = b'ID3' + b'0' * 200

OXFORD = ('<div class="entry"><h1 class="headword">aria</h1><span class="phonetics">'
          '<div class="phons_br" wd="aria"><div class="sound pron-uk" data-src-mp3="https://ox/uk/aria.mp3"></div></div>'
          '<div class="phons_n_am" wd="aria"><div class="sound pron-us" data-src-mp3="https://ox/us/aria.mp3"></div></div>'
          '</span><table class="verb_forms_table"><tr><td>'
          '<div class="phons_n_am" wd="arias"><div class="sound" data-src-mp3="https://ox/us/arias.mp3"></div></div>'
          '</td></tr></table></div>')
CAMBRIDGE = ('<div class="pos-header"><span class="hw dhw">happy</span>'
             '<span class="uk dpron-i"><audio><source src="/media/uk/happy.mp3" type="audio/mpeg"/>'
             '<source src="/media/uk/happy.ogg" type="audio/ogg"/></audio></span></div>')


class FindRecording(unittest.TestCase):
    def test_oxford_accents_and_forms(self):
        docs = [{'url': 'https://ox/definition/english/aria', 'html': OXFORD, 'assets': {'https://ox/us/aria.mp3': 'a.mp3'}}]
        self.assertEqual(find_recording('oxford', docs, 'aria', 'us'), ('https://ox/us/aria.mp3', 'a.mp3', 'us'))
        self.assertEqual(find_recording('oxford', docs, 'aria', 'uk')[0], 'https://ox/uk/aria.mp3')
        self.assertEqual(find_recording('oxford', docs, 'arias', 'us')[0], 'https://ox/us/arias.mp3')
        self.assertIsNone(find_recording('oxford', docs, 'opera', 'us'))  # Another word's page.

    def test_word_list_spellings_match_oxford_headwords(self):
        page = ('<div class="entry"><h1 class="headword">a cappella</h1><div class="webtop">'
                '<div class="phons_n_am" wd="a cappella"><div data-src-mp3="https://ox/us/ac.mp3"></div></div></div></div>')
        self.assertEqual(find_recording('oxford', [{'url': 'u', 'html': page}], 'a-cappella', 'us')[0], 'https://ox/us/ac.mp3')
        named = ('<div class="entry"><h1 class="headword">10,000-foot view</h1><div class="webtop">'
                 '<div class="phons_n_am" wd="ten-thousand-foot view"><div data-src-mp3="https://ox/us/10k.mp3"></div>'
                 '</div></div></div>')  # Its recording is named in words: the page's own top one.
        self.assertEqual(find_recording('oxford', [{'url': 'u', 'html': named}], '10-000-foot-view', 'us')[0],
                         'https://ox/us/10k.mp3')

    def test_cambridge_falls_back_to_the_other_accent(self):
        docs = [{'url': 'https://dictionary.cambridge.org/dictionary/english/happy', 'html': CAMBRIDGE}]
        self.assertEqual(find_recording('cambridge', docs, 'happy', 'us'),
                         ('https://dictionary.cambridge.org/media/uk/happy.mp3', '', 'uk'))



CARD = ('<div class="dict-head"><span class="dict-hw">Aria</span><div class="dict-phons">'
        '<span class="dict-phon"><b>UK</b> /ˈɑːriə/</span><span class="dict-phon"><b>US</b> /ˈɑːriə/</span></div></div>')


class PlayButtons(unittest.TestCase):
    def test_buttons_use_the_archived_recordings_and_the_headword_names(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / 'archive').mkdir()
            (folder / 'archive' / 'uk.mp3').write_bytes(MP3)
            docs = [{'url': 'https://ox/definition/english/aria', 'html': OXFORD,
                     'assets': {'https://ox/uk/aria.mp3': 'uk.mp3'}}]
            used = []
            html = add_play_buttons('oxford', CARD, docs, folder / 'Audio', folder / 'archive', register=used.append,
                                    word='aria')
            self.assertEqual(html.count('class="lexin-form-play"'), 1)  # US is not archived and nothing is fetched.
            name = used[0].name
            self.assertTrue(name.startswith('oxford_uk_en_aria_'))
            self.assertIn(f'<audio class="lexin-form-audio" preload="none" src="{name}">', html)
            self.assertEqual((folder / 'Audio' / name).read_bytes(), MP3)
            fetched = add_play_buttons('oxford', CARD, docs, folder / 'Audio', folder / 'archive',
                                       fetch=lambda url: MP3, word='aria')
            self.assertEqual(fetched.count('class="lexin-form-play"'), 2)
            self.assertEqual(add_play_buttons('oxford', CARD, None, folder / 'Audio'), CARD)  # No pages: unchanged.

    def test_fastdic_card_uses_the_cdn_recording(self):
        page = [{'url': 'https://fastdic.com/', 'html': '<span class="audio js-audio" data-src="7" data-type="uk"></span>'
                 '<span class="audio js-audio" data-sentence="true" data-src="x" data-type="us"></span>'}]
        asked = []
        with tempfile.TemporaryDirectory() as folder:
            html = add_play_buttons('fastdic', CARD, page, folder, fetch=lambda url: asked.append(url) or MP3)
        self.assertEqual(asked, ['https://cdn.fastdic.com/c-en-audios/uk/mp3/7.mp3'])  # Never a sentence's.
        self.assertEqual(html.count('class="lexin-form-play"'), 1)


class SelectAudio(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def context(self, providers):
        data = tomllib.loads((ROOT / 'config.toml').read_text(encoding='utf-8'))
        data['dictionary_cache'] = {'enabled': False}
        data['media'] = {'anki_directory': ''}
        data['audio'].update(enabled=True, cache=True, english_accent='us', directory=str(self.folder / 'Audio'))
        data['audio']['word'] = {'en': providers}
        data['language']['source'] = 'en'
        ctx = SourceContext(Config(self.folder / 'config.toml', data))
        self.addCleanup(ctx.close)
        mp3 = requests.Response()
        mp3.status_code, mp3.url, mp3._content = 200, 'https://ox/us/aria.mp3', MP3
        ctx.session.get = Mock(return_value=mp3)
        return ctx

    def test_oxford_recording_comes_from_the_saved_page(self):
        ctx = self.context(['oxford', 'google_tts'])
        ctx.remember_page('oxford', 'aria', [{'url': 'https://ox/definition/english/aria', 'html': OXFORD}])
        sound = select_audio('aria', 1, ctx)
        self.assertTrue(sound.startswith('[sound:oxford_us_en_aria_'))
        self.assertEqual([c.args[0] for c in ctx.session.get.call_args_list], ['https://ox/us/aria.mp3'])
        ctx.session.get.reset_mock()
        self.assertEqual(select_audio('aria', 1, ctx), sound)  # Reused from the Audio folder.
        ctx.session.get.assert_not_called()

    def test_other_word_page_falls_through(self):
        ctx = self.context(['cambridge'])
        ctx.remember_page('cambridge', 'children', [{'url': 'https://c/x', 'html': CAMBRIDGE}])
        self.assertEqual(select_audio('children', 1, ctx), '')
        ctx.session.get.assert_not_called()
        self.assertEqual(ctx.errors[-1]['source'], 'cambridge_audio')

    def test_config_accepts_the_new_providers(self):
        text = (ROOT / 'config.toml').read_text(encoding='utf-8')
        line = next(l for l in text.splitlines() if l.startswith('en = ['))
        path = self.folder / 'config.toml'
        path.write_text(text.replace(line, 'en = ["oxford", "cambridge", "google_tts"]'), encoding='utf-8')
        self.assertEqual(load_config(path, check_files=False).data['audio']['word']['en'], ['oxford', 'cambridge', 'google_tts'])
        path.write_text(text.replace(line, 'en = ["merriam"]'), encoding='utf-8')
        with self.assertRaises(ConfigError):
            load_config(path, check_files=False)


class ArchiveReadingTests(unittest.TestCase):
    def test_an_archive_is_read_from_the_database_or_a_folder_never_outside(self):
        import tempfile
        from app.dictionary_audio import read_archive
        store = {'a.mp3': b'ID3data'}
        self.assertEqual(read_archive(store.get, 'a.mp3'), b'ID3data')
        self.assertEqual(read_archive(store.get, 'b.mp3'), b'')
        self.assertEqual(read_archive(store.get, '../a.mp3'), b'')
        self.assertEqual(read_archive(None, 'a.mp3'), b'')
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'a.mp3').write_bytes(b'ID3file')
            self.assertEqual(read_archive(folder, 'a.mp3'), b'ID3file')



class AnkiCopyTests(unittest.TestCase):
    def test_media_is_copied_to_anki_only_when_the_context_may(self):
        import tomllib as toml
        from app.app_config import Config
        from app.sources import SourceContext
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            data = toml.loads(Path('config.toml').read_text(encoding='utf-8'))
            data['media'] = {'anki_directory': str(folder / 'anki')}
            data['dictionary_cache'] = {'enabled': False, 'path': str(folder / 'c.sqlite3')}
            ctx = SourceContext(Config(folder / 'config.toml', data))
            self.addCleanup(ctx.close)
            sound = folder / 'a.mp3'
            sound.write_bytes(b'ID3' + bytes(200))
            ctx.copy_to_anki = False
            ctx.register_media(sound)
            self.assertFalse((folder / 'anki' / 'a.mp3').exists())
            self.assertIn(sound.resolve(), ctx.media)  # Still packed with a deck.
            ctx.copy_to_anki = True
            ctx.register_media(sound)
            self.assertTrue((folder / 'anki' / 'a.mp3').exists())


if __name__ == '__main__':
    unittest.main()
