"""The headword button of an inflected form: Lexin's own recording of the form (made for its inflection
table) comes before Google's voice."""
import tempfile
import unittest
from pathlib import Path

from app.lexin_scraper import audio_filename
from app.sources import SourceContext, select_audio

MP3 = b'ID3' + b'x' * 200


class FakeConfig:
    def __init__(self):
        self.data = {'language': {'source': 'no'}, 'sources': {}, 'media': {'copy': False},
                     'audio': {'enabled': True, 'cache': True, 'english_accent': 'us', 'priority': ['google_tts'],
                               'word': {'no': ['lexin', 'google_tts']}}}

    def section(self, name):
        return self.data.get(name, {})


class LexinTableHeadwordTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        ctx = self.ctx = SourceContext.__new__(SourceContext)
        ctx.config, ctx.language, ctx.audio_dir = FakeConfig(), 'no', Path(self.temp.name)
        ctx.dictionary_cache, ctx.cache_capture, ctx.copy_to_anki = None, None, False
        ctx.media, ctx.kept_sounds, ctx.audio_downloads = set(), set(), 0
        ctx.lexin_audio_attempted = {'gleder'}
        ctx.lexin_results = {'gleder': ('<p class="lexin-form-note">form of glede</p>', '')}

    def save(self, provider):
        path = self.ctx.audio_dir / audio_filename('gleder', provider, 'no')
        path.write_bytes(MP3)
        return f'[sound:{path.name}]'

    def test_table_recording_before_google(self):
        self.save('google_tts')
        table = self.save('lexin_table')
        self.assertEqual(select_audio('gleder', 1, self.ctx), table)

    def test_headword_recording_stays_first(self):
        self.save('lexin_table')
        own = self.save('lexin')
        self.assertEqual(select_audio('gleder', 1, self.ctx), own)

    def test_google_when_lexin_has_none(self):
        google = self.save('google_tts')
        self.assertEqual(select_audio('gleder', 1, self.ctx), google)


if __name__ == '__main__':
    unittest.main()
