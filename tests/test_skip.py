"""Skip leaves the current word out; words no dictionary has are left out of the deck."""
from contextlib import nullcontext, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import main
from app.app_config import load_config
from app.dictionary_cache import DictionaryCache, fold_letters

ROOT = Path(__file__).resolve().parents[1]


class Context:
    def __init__(self):
        self.errors, self.media, self.last_cache_hit, self.last_not_found = [], set(), False, False

    def issue(self, word, source, message):
        self.errors.append({'word': word, 'source': source, 'message': str(message)})

    def source_budget(self):
        return nullcontext()

    def close(self):
        pass


class RunTests(unittest.TestCase):
    def setUp(self):
        import openpyxl
        import tomlkit
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.folder = Path(self.temp.name)
        book = openpyxl.Workbook()
        book.active.append(['Word'])
        for word in ['hus', 'bil', 'båt', 'tog']:
            book.active.append([word])
        book.save(self.folder / 'words.xlsx')
        self.doc = tomlkit.parse((ROOT / 'config.toml').read_text(encoding='utf-8'))
        self.doc['input'].update(file='words.xlsx', sheet=0, header=True, word_column=0, max_words=0, order='excel')
        for key in ('first_row', 'last_row'):
            self.doc['input'][key] = 0
        self.doc['output'].update(formats=['json'], directory='out')
        self.doc['audio']['enabled'] = False
        self.doc['dictionary_cache']['enabled'] = False
        self.doc['media']['anki_directory'] = ''
        self.doc['meaning']['enabled'] = False
        self.doc['runtime'].update(word_delay_seconds=0, keep_awake=False)
        self.doc['style']['file'] = str(ROOT / 'Styles' / 'cards.css')

    def tearDown(self):
        self.temp.cleanup()

    def run_words(self, lookup, env=None):
        import tomlkit
        (self.folder / 'config.toml').write_text(tomlkit.dumps(self.doc), encoding='utf-8')
        config = load_config(self.folder / 'config.toml')
        context = Context()
        with patch.dict('os.environ', env or {}), patch('main.dictionary_content', side_effect=lookup), \
                redirect_stdout(io.StringIO()) as out:
            code = main.run(config, context_factory=lambda cfg: context)
        saved = json.loads(next((self.folder / 'out').glob('*[0-9].json')).read_text(encoding='utf-8'))
        return code, [row['Words'] for row in saved['words']], context, out.getvalue()

    def test_skip_leaves_only_the_current_word_out(self):
        flag = self.folder / 'skip'

        def lookup(name, word, number, ctx):
            if word == 'bil':
                flag.write_text('skip')  # The GUI's Skip while "bil" is being looked up.
            return f'<p>{word}</p>'
        code, words, context, log = self.run_words(lookup, {main.SKIP_FILE_ENV: str(flag)})
        self.assertEqual(code, 0)
        self.assertEqual(words, ['hus', 'båt', 'tog'])
        self.assertIn('» Skipped       by you; this word is not saved', log)
        self.assertEqual([e for e in context.errors if e['word'] == 'bil'],
                         [{'word': 'bil', 'source': 'skipped', 'message': 'Skipped by the user'}])
        self.assertFalse(flag.exists())  # One press skips one word.

    def test_a_skip_after_a_word_finished_does_not_skip_the_next_or_end_the_run(self):
        flag = self.folder / 'skip'

        def lookup(name, word, number, ctx):
            return f'<p>{word}</p>'

        def audio(word, *args, **kwargs):  # Pressed after "bil" finished its last step.
            if word == 'bil':
                flag.write_text('skip')
            return ''
        self.doc['audio']['enabled'] = True
        with patch('main.select_audio', side_effect=audio):
            code, words, context, log = self.run_words(lookup, {main.SKIP_FILE_ENV: str(flag)})
        self.assertEqual(code, 0)
        self.assertEqual(words, ['hus', 'bil', 'båt', 'tog'])
        self.assertNotIn('» Skipped', log)

    def test_skip_reaches_a_lookup_through_its_time_budget(self):
        flag = self.folder / 'skip'
        flag.write_text('skip')
        stop = main.StopRequest.__new__(main.StopRequest)
        stop.skip_file = flag
        from app.sources import SourceContext
        ctx = SourceContext.__new__(SourceContext)
        ctx.source_deadline = None
        ctx.skip_check = stop.check_skip
        with self.assertRaises(main.SkipWord):
            ctx.check_budget()

    def test_words_no_dictionary_has_are_left_out_unless_turned_off(self):
        def lookup(name, word, number, ctx):
            return '' if word == 'båt' else f'<p>{word}</p>'
        code, words, context, log = self.run_words(lookup)
        self.assertEqual(words, ['hus', 'bil', 'tog'])
        self.assertIn('✗ Left out      no dictionary has this word, so no card is made', log)
        self.assertTrue(any(e['source'] == 'not_found' and e['word'] == 'båt' for e in context.errors))
        self.doc['output']['skip_not_found'] = False
        for old in (self.folder / 'out').glob('*'):
            old.unlink()
        _, words, _, _ = self.run_words(lookup)
        self.assertEqual(words, ['hus', 'bil', 'båt', 'tog'])

    def test_words_whose_dictionaries_failed_are_kept(self):
        def lookup(name, word, number, ctx):
            if word == 'båt':
                raise TimeoutError('offline')
            return f'<p>{word}</p>'
        _, words, _, log = self.run_words(lookup)
        self.assertEqual(words, ['hus', 'bil', 'båt', 'tog'])
        self.assertNotIn('left out', log)

    def test_words_left_out_get_no_recording(self):
        self.doc['audio']['enabled'] = True
        with patch('main.select_audio', return_value='[sound:x.mp3]') as audio:
            _, words, _, log = self.run_words(lambda name, word, number, ctx: '' if word == 'båt' else f'<p>{word}</p>')
        self.assertEqual(words, ['hus', 'bil', 'tog'])
        self.assertEqual([c.args[0] for c in audio.call_args_list], ['hus', 'bil', 'tog'])

    def test_no_pause_after_saved_results(self):
        self.doc['runtime']['word_delay_seconds'] = 0.5
        for saved, pauses in ((True, 0), (False, 3)):
            with self.subTest(saved=saved):
                def lookup(name, word, number, ctx):
                    ctx.last_cache_hit = saved
                    return f'<p>{word}</p>'
                for old in (self.folder / 'out').glob('*') if (self.folder / 'out').exists() else ():
                    old.unlink()
                with patch('main.time.sleep') as sleep:
                    _, _, _, log = self.run_words(lookup)
                self.assertEqual(sum(1 for c in sleep.call_args_list if c.args == (0.5,)), pauses)
                self.assertIn('saved before this run' if saved else 'looked up now', log)

    def test_skip_not_found_must_be_boolean(self):
        import tomlkit
        from app.app_config import ConfigError
        self.doc['output']['skip_not_found'] = 'yes'
        (self.folder / 'config.toml').write_text(tomlkit.dumps(self.doc), encoding='utf-8')
        with self.assertRaises(ConfigError):
            load_config(self.folder / 'config.toml')


class SuggestionTests(unittest.TestCase):
    def test_typed_without_norwegian_letters_suggests_the_saved_word(self):
        self.assertEqual(fold_letters('kjott'), fold_letters('kjøtt'))
        self.assertEqual(fold_letters('gaa'), fold_letters('gå'))
        with tempfile.TemporaryDirectory() as folder:
            store = DictionaryCache(Path(folder) / 'c.sqlite3')
            store.put('k1', 'lexin', 'kjøtt', '<p>meat</p>', '', [], [])
            store.put('k2', 'lexin', 'kjott', '', '', [{'not_found': True}], [])
            self.assertEqual(store.suggest('kjott'), ['kjøtt'])
            self.assertEqual(store.suggest('unde'), [])
            self.assertEqual(main.did_you_mean(Mock(dictionary_cache=store, language='no'), 'kjott'),
                             ' (did you mean kjøtt?)')


class GuiSkipTests(unittest.TestCase):
    def test_skip_writes_the_skip_file_only_during_a_run(self):
        from app.gui.server import GuiApp, Job
        with tempfile.TemporaryDirectory() as folder:
            app = GuiApp(ROOT / 'config.toml', ROOT / 'main.py')
            self.assertFalse(app.skip())
            job = Job('run', Mock())
            job.skip_file = Path(folder) / 'skip'
            app.job = job
            self.assertTrue(app.skip())
            self.assertTrue(job.skip_file.exists())
            job.skip_file.unlink()
            job.kind = 'check'
            self.assertFalse(app.skip())


if __name__ == '__main__':
    unittest.main()
