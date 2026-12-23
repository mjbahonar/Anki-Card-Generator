import copy
import tomllib
import unittest
from pathlib import Path

import tomlkit

from app.anki_exporter import FIELDS, card_footer, info_html, note_guid, note_values, vocabulary_model
from app.app_config import Config, ConfigError, load_config
from app.gui import config_doc

ROOT = Path(__file__).resolve().parents[1]


class ShowTagsTests(unittest.TestCase):
    def setUp(self):
        self.data = copy.deepcopy(tomllib.loads((ROOT / 'config.toml').read_text(encoding='utf-8')))
        self.data['anki'].pop('show_tags', None)
        self.config = Config(ROOT / 'config.toml', self.data)

    def test_off_by_default_and_only_the_info_field_changes(self):
        row = {'Words': 'bok', 'Kind': 'normal', 'Tags': ['normal', '03Y', 'NOW<1>'], 'FrontField': 'bok', 'lexin': '<p>book</p>'}
        off = {**row, 'Info': card_footer(row, self.config)}
        self.assertEqual(off['Info'], info_html(self.config))
        before = (note_values(off, self.config), note_guid(off, self.config), vocabulary_model(self.config))
        self.data['anki']['show_tags'] = True
        on = {**row, 'Info': card_footer(row, self.config)}
        self.assertEqual(on['Info'], '<div class="card-tags" dir="ltr"><span class="card-tag">03Y</span>'
                                     '<span class="card-tag">NOW&lt;1&gt;</span></div>' + info_html(self.config))
        after = (note_values(on, self.config), note_guid(on, self.config), vocabulary_model(self.config))
        self.assertEqual((before[0][:-1], before[1:]), (after[0][:-1], after[1:]))
        self.assertEqual(FIELDS[-1], 'Info')

    def test_other_card_types_and_cards_without_tags(self):
        self.data['anki']['show_tags'] = True
        self.data['info']['enabled'] = False
        self.assertEqual(card_footer({'Kind': 'normal', 'Tags': ['normal']}, self.config), '')
        self.assertEqual(card_footer({'Kind': 'gap', 'Tags': ['gap', 'A2']}, self.config),
                         '<div class="card-tags" dir="ltr"><span class="card-tag">A2</span></div>')

    def test_setting_is_offered_and_checked(self):
        text = '\n'.join(line for line in (ROOT / 'config.toml').read_text(encoding='utf-8').splitlines()
                         if not line.startswith('show_tags'))
        shown = tomlkit.dumps(config_doc._with_added(tomlkit.parse(text)))
        self.assertIs(tomllib.loads(shown)['anki']['show_tags'], False)
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.toml'
            path.write_text(text.replace('\n[anki]\n', '\n[anki]\nshow_tags = "yes"\n'), encoding='utf-8')
            with self.assertRaisesRegex(ConfigError, 'anki.show_tags'):
                load_config(path, check_files=False)


if __name__ == '__main__':
    unittest.main()
