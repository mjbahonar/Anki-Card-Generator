"""Lexin's own recordings for saved inflection tables (--fetch-lexin-audio)."""
from contextlib import redirect_stdout
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main
from app import api
from app.app_config import Config
from app.dictionary_cache import DictionaryCache, cache_key
from app.lexin_scraper import audio_filename, fetch_form_audio, render_lexin_entry, table_forms, with_form_sounds

MP3 = b'ID3' + b'x' * 200


def entry(word='lese', forms=('<em>å</em> lese', 'leser', 'les<em>!</em>')):
    cells = ''.join(f'<td><div><span><!-- -->{form}</span><a class="tts-btn">x</a></div></td>' for form in forms)
    return (f'<li><dl><dt>Bokmål</dt><dd data-type="LEM" lang="nb"><span class="grunnform">{word}</span></dd></dl>'
            f'<div class="ordbank-table desktop"><table><tr>{cells}<td><div><span>-</span></div></td></tr></table></div></li>')


def config(**lexin):
    return Config(Path('config.toml'), {'language': {'source': 'no'}, 'audio': {'enabled': True},
                                        'sources': {'lexin': {'enabled': True, **lexin}}})


class TableTests(unittest.TestCase):
    def test_every_form_gets_its_recording_the_imperative_too(self):
        html = render_lexin_entry(entry(), table_sounds={'å lese': 'a.mp3', 'leser': 'b.mp3', 'les!': 'c.mp3'})
        self.assertEqual(list(table_forms(html)), [('å lese', 'a.mp3'), ('leser', 'b.mp3'), ('les!', 'c.mp3')])

    def test_only_the_changed_cells_are_rewritten(self):
        html = render_lexin_entry(entry(), table_sounds={'å lese': 'google_a.mp3', 'leser': 'google_b.mp3'})
        new, added, replaced, cells = with_form_sounds(html, {'leser': 'lexin_b.mp3', 'les!': 'lexin_c.mp3'})
        self.assertEqual(list(table_forms(new)),
                         [('å lese', 'google_a.mp3'), ('leser', 'lexin_b.mp3'), ('les!', 'lexin_c.mp3')])
        self.assertEqual((added, replaced, cells), ({'lexin_b.mp3', 'lexin_c.mp3'}, {'google_b.mp3'}, 2))
        self.assertEqual(new.count('<button'), 3)
        self.assertEqual(with_form_sounds(new, {'leser': 'lexin_b.mp3'}), (new, set(), set(), 0))
        self.assertEqual(with_form_sounds(html, {})[0], html)


class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = DictionaryCache(self.folder / 'c.sqlite3')
        google = self.folder / 'google_leser.mp3'
        google.write_bytes(MP3 + b'google')
        for translation in ('english', 'persian'):
            html = render_lexin_entry(entry(), translation=translation, table_sounds={'leser': google.name})
            self.store.put(cache_key('lexin', 'lese', config(translation=translation)), 'lexin', 'lese', html,
                           '', [], [(google, 'audio')])
        (self.folder / 'new.mp3').write_bytes(MP3)

    def result(self, translation='english'):
        ctx = mock.Mock(audio_dir=self.folder, images_dir=self.folder)
        found = self.store.get(cache_key('lexin', 'lese', config(translation=translation)), ctx)
        return found[0], {call.args[0].name for call in ctx.register_media.call_args_list}

    def test_lists_missing_or_all_forms_of_the_wanted_words(self):
        self.assertEqual(self.store.lexin_forms(), {'lese': {'word': 'lese', 'forms': {'bokmal': {'å lese', 'les!'}}}})
        self.assertEqual(self.store.lexin_forms(only_missing=False)['lese']['forms']['bokmal'],
                         {'å lese', 'leser', 'les!'})
        self.assertIn('lese', self.store.lexin_forms(words={'leser'}))  # An inflected form finds its base word.
        self.assertEqual(self.store.lexin_forms(words={'hus'}), {})
        self.assertEqual(self.store.lexin_forms(('nynorsk',)), {})

    def test_a_recording_reaches_every_translation_and_googles_is_kept(self):
        self.assertEqual(self.store.set_form_sounds('lese', 'bokmal', {'leser': 'new.mp3'}, self.folder), 2)
        for translation in ('english', 'persian'):
            content, media = self.result(translation)
            self.assertIn(('leser', 'new.mp3'), list(table_forms(content)))
            self.assertEqual(media, {'new.mp3'})  # The card carries the new recording only.
        self.assertEqual(self.store.stored_sound('google_leser.mp3'), MP3 + b'google')
        self.assertEqual(self.store.set_form_sounds('lese', 'nynorsk', {'leser': 'other.mp3'}, self.folder), 0)

    def test_the_overview_reads_in_parts_and_counts_the_same(self):
        whole = self.store.stats()
        self.assertEqual(whole['media'], [{'kind': 'audio', 'files': 1, 'bytes': len(MP3 + b'google')}])
        self.assertEqual(whole['media_bytes'], len(MP3 + b'google'))
        with mock.patch.object(DictionaryCache, 'READ_ROWS', 1):
            self.assertEqual(self.store.stats(), whole)

    def test_a_replaced_recording_the_word_itself_uses_stays(self):
        db = self.store.connect()
        with db:
            db.execute("UPDATE results SET sound = '[sound:google_leser.mp3]'")
        db.close()
        self.store.set_form_sounds('lese', 'bokmal', {'leser': 'new.mp3'}, self.folder)
        self.assertEqual(self.result()[1], {'new.mp3', 'google_leser.mp3'})


class FetchTests(unittest.TestCase):
    def page(self, texts, click):
        page = mock.MagicMock()
        buttons = mock.Mock()
        buttons.evaluate_all.return_value = texts
        buttons.nth.side_effect = lambda index: index
        page.locator.side_effect = lambda selector, **kw: buttons if '.tts-btn' in selector else mock.MagicMock()
        patched = mock.patch('app.lexin_scraper.click_for_recording', side_effect=click)
        self.addCleanup(patched.stop)
        patched.start()
        return page

    def test_retries_a_click_and_skips_what_is_not_wanted(self):
        clicks = []

        def click(index, page, wait):
            clicks.append(index)
            if clicks == [1] or index == 3:
                raise TimeoutError
            return mock.Mock(ok=True, body=lambda: MP3)
        with tempfile.TemporaryDirectory() as folder:
            page = self.page(['å lese', 'leser', 'leser', 'leste', 'les!'], click)
            sounds, failed = fetch_form_audio('lese', {'leser', 'leste', 'les!', 'absent'}, page, folder)
            self.assertEqual(sounds, {f: audio_filename(f, 'lexin_table', 'no') for f in ('leser', 'les!')})
            self.assertTrue((Path(folder) / sounds['les!']).is_file())
        self.assertEqual((failed, clicks), (['leste'], [1, 1, 3, 3, 4]))

    def test_gives_up_a_word_when_lexin_gives_nothing(self):
        page = self.page(['a', 'b', 'c', 'd'], TimeoutError)
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(RuntimeError):
            fetch_form_audio('a', {'a', 'b', 'c', 'd'}, page, folder)

    def test_the_command_saves_and_goes_on_where_it_stopped(self):
        import tomlkit
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            doc = tomlkit.parse((root / 'config.toml').read_text(encoding='utf-8'))
            doc['dictionary_cache']['path'] = str(folder / 'c.sqlite3')
            doc['runtime']['word_delay_seconds'] = 0
            doc['sources']['lexin']['enabled'] = True
            path = folder / 'config.toml'
            path.write_text(tomlkit.dumps(doc), encoding='utf-8')
            store = DictionaryCache(folder / 'c.sqlite3')
            for word in ('lese', 'skrive'):
                store.put(cache_key('lexin', word, config()), 'lexin', word,
                          render_lexin_entry(entry(word, (word, word + 'r'))), '', [], [])
            asked = []

            class Fake:
                def __init__(self, config, **options):
                    self._context = mock.MagicMock(audio_dir=folder, timeout=1, proxy='')

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    pass

            def fetch(word, forms, page, directory, variant, timeout, on_media):
                asked.append((word, variant, sorted(forms)))
                (folder / f'{word}.mp3').write_bytes(MP3 + word.encode())
                return {word: f'{word}.mp3'}, []

            def run(*args):
                out = io.StringIO()
                with mock.patch.object(api, 'Lookup', Fake), mock.patch('app.lexin_scraper.fetch_form_audio', fetch), \
                        redirect_stdout(out):
                    return main.fetch_lexin_audio(path, *args), out.getvalue()
            code, text = run('missing', 1)
            self.assertEqual((code, len(asked)), (0, 1), text)
            self.assertIn('1 recordings saved, 0 not given, 1 without a play button', text)
            self.assertEqual(asked[0][0], 'lese')  # Alphabetical order.
            self.assertTrue((folder / 'c.before-lexin-audio.sqlite3').is_file())
            self.assertIn('Backing up', text)
            asked.clear()
            code, text = run('missing')
            self.assertEqual(code, 0)
            self.assertNotIn('Backing up', text)  # Once.
            self.assertCountEqual(asked, [('lese', 'bokmal', ['leser']), ('skrive', 'bokmal', ['skrive', 'skriver'])])

    def test_limit_belongs_to_the_command(self):
        with mock.patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
            main.main(['--limit', '5'])


if __name__ == '__main__':
    unittest.main()
