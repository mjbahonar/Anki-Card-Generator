import copy
import tempfile
import tomllib
import unittest
from pathlib import Path

from app.app_config import Config, ConfigError, load_config
from app.exercises import read_records
from app.gui import config_doc
from app.run_summary import summary_rows, summary_text

ROOT = Path(__file__).resolve().parents[1]


class RunSummaryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / 'words.txt').write_text('hus\nbok\n', encoding='utf-8')
        data = copy.deepcopy(tomllib.loads((ROOT / 'config.toml').read_text(encoding='utf-8')))
        data['input'].update(file='words.txt', first_row=0, last_row=0, max_words=0, order='excel')
        data['language'].update(source='no', translation_target='en')
        for name, options in data['sources'].items():
            options['enabled'] = name in ('lexin', 'oxford')
        data['audio'].update(enabled=True, word={'no': ['lexin', 'fastdic', 'google_tts'], 'en': ['oxford', 'google_tts']})
        data['anki'].update(deck_name='Norsk', deck_id=7, tags='Norsk::Kapittel 3، A2, A2')
        data['dictionary_cache'] = {'enabled': True, 'path': 'mine.sqlite3'}
        self.data, self.config = data, Config(self.folder / 'config.toml', data)

    def rows(self, **options):
        return dict(summary_rows(self.config, read_records(self.config)[0], **options))

    def test_deck_tags_go_on_every_card(self):
        self.assertEqual([r['Tags'] for r in read_records(self.config)[0]], [['normal', 'Norsk::Kapittel_3', 'A2']] * 2)
        del self.data['anki']['tags']
        self.assertEqual([r['Tags'] for r in read_records(self.config)[0]], [['normal']] * 2)

    def test_summary(self):
        rows = self.rows()
        self.assertEqual((rows['Words'], rows['Input'], rows['Language']), ('2 words', 'words.txt', 'Norwegian (no) → English (en)'))
        self.assertTrue(rows['Dictionaries'].startswith('Lexin ('))
        self.assertIn('Oxford', rows['Not used'])
        self.assertEqual(rows['Word audio'], 'Norwegian: Lexin → Google text-to-speech')  # Fastdic has no Norwegian.
        self.assertEqual((rows['Deck tags'], rows['Card tags']), ('Norsk::Kapittel_3, A2', 'normal'))
        self.assertIn('Norsk · ID 7', rows['Deck'])
        self.assertEqual(rows['Database'], 'mine.sqlite3 · new, will be made')
        self.assertFalse((self.folder / 'mine.sqlite3').exists())
        self.assertEqual({line.index(text) for line, text in zip(summary_text(rows.items()).splitlines(), rows.values())}, {18})

    def test_other_settings(self):
        self.data['language']['source'] = 'en'
        self.assertRegex(self.rows()['Word audio'], r'^English: Oxford → Google text-to-speech \(U[SK] accent\)$')
        self.data['audio']['enabled'] = False
        self.data['dictionary_cache']['enabled'] = False
        rows = self.rows(database_only=True)
        self.assertEqual((rows['Word audio'], rows['Deck']), ('off', 'none (database only)'))
        self.assertNotIn('Deck tags', rows)
        self.assertTrue(rows['Database'].startswith('off'))

    def test_speed_and_telegram(self):
        self.data['runtime'].update(parallel_lookups=3, worker_proxies=['', 'http://me:secret@10.0.0.1:80', '', 'http://b:1'])
        self.data['monitor'] = {'telegram_chat_id': '-1009', 'report_every_minutes': 15}
        self.data['meaning'] = {'enabled': True, 'html': False}
        rows = self.rows()
        self.assertEqual((rows['Speed'], rows['Telegram'], rows['My meanings']),
                         ('3 words at a time · 1 through a proxy', 'a report every 15 minutes', 'on'))
        self.assertNotRegex(summary_text(rows.items()), 'secret|1009')
        self.data['monitor'] = {}
        self.data['runtime'].update(parallel_lookups=1, worker_proxies=[])
        self.assertEqual((self.rows()['Speed'], self.rows()['Telegram']), ('one word at a time', 'off'))

    def test_every_line_has_a_setting_to_go_to(self):
        import re
        script = (ROOT / 'app/gui/static/app.js').read_text(encoding='utf-8')
        table = script[script.index('const FACT_SETTINGS'):script.index('function factLine')]
        labels = {a or b for a, b in re.findall(r"(?m)^  (?:'([^']+)'|(\w+)): \[", table)}
        source = (ROOT / 'app/run_summary.py').read_text(encoding='utf-8')
        self.assertEqual(set(re.findall(r"\('([A-Z][a-z ]+)', ", source)), labels)
        fields = {'.'.join(field['path']) for tab in config_doc.describe(ROOT / 'config.toml')['tabs']
                  for group in tab['groups'] for field in group['fields']}
        for key in re.findall(r"'([a-z_]+\.[a-z_.]+)'", table):
            self.assertIn(key, fields)

    def test_form_offers_the_tags_of_an_older_settings_file(self):
        import re
        import tomlkit
        text = re.sub(r'(?m)^tags *=.*\n', '', (ROOT / 'config.toml').read_text(encoding='utf-8'))
        self.assertNotIn('tags', tomllib.loads(text)['anki'])
        doc = tomlkit.dumps(config_doc._with_added(tomlkit.parse(text)))
        anki = tomllib.loads(doc)['anki']
        self.assertEqual((anki['tags'], anki['saved_decks']), ('', tomllib.loads(text)['anki']['saved_decks']))

    def test_tags_must_be_text(self):
        path = self.folder / 'bad.toml'
        import re
        text = re.sub(r'(?m)^tags *=.*\n', '', (ROOT / 'config.toml').read_text(encoding='utf-8'))
        path.write_text(text.replace('\n[anki]\n', '\n[anki]\ntags = 5\n'), encoding='utf-8')
        with self.assertRaisesRegex(ConfigError, 'anki.tags'):
            load_config(path, check_files=False)
