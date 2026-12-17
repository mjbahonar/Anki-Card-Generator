import json
import re
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from app.anki_exporter import generate_anki_package
from app.card_style import export_styles, read_style, style_name
from app.exercises import KINDS, card_tags, render_exercise
from app.run_summary import summary_rows
from main import html_preview
from tests.test_text_and_reverse import InputCase

STYLES = Path(__file__).resolve().parents[1] / 'Styles'


class CardStyleTests(InputCase):
    def rows(self):
        return [render_exercise(dict(Words='Jeg […] hjem.' if kind == 'gap' else 'hus', Kind=kind, Answer='gikk', Meaning='',
                                     Tags=card_tags(self.config, kind), InputRow=1, Sound=''), self.config)
                for kind in KINDS if kind != 'normal']

    def test_styles_have_names_and_hold_the_classic_one(self):
        self.assertEqual({p.name: style_name(p) for p in STYLES.glob('*.css')},
                         {'cards.css': 'Classic', 'colours.css': 'Colours', 'calm.css': 'Calm', 'pink.css': 'Pink',
                          'ios.css': 'iOS', 'ubuntu.css': 'Ubuntu', 'blue.css': 'Blue'})
        classic = (STYLES / 'cards.css').read_text(encoding='utf-8')
        self.assertEqual(read_style(STYLES / 'cards.css'), classic)
        for name in ('colours.css', 'calm.css', 'pink.css', 'ios.css', 'ubuntu.css', 'blue.css'):
            css = read_style(STYLES / name)
            self.assertIn(classic, css)
            self.assertNotRegex(re.sub(r'/\*.*?\*/', '', css, flags=re.S), '@import')
            self.assertEqual(css.count('{'), css.count('}'))
            for kind in KINDS:
                if kind != 'normal':
                    self.assertIn(f'.kind-{kind}', css)

    def test_the_files_to_paste_into_anki_are_up_to_date(self):
        # After a change in Styles/: python main.py --export-styles
        ready = {p.name: p.read_text(encoding='utf-8') for p in (STYLES / 'For Anki').glob('*.css')}
        self.assertEqual(ready, {style_name(p) + '.css': read_style(p) for p in STYLES.glob('*.css')})

    def test_own_styles(self):
        with tempfile.TemporaryDirectory() as folder:
            mine = Path(folder) / 'mine.css'
            mine.write_text('@import "mine.css";\n@import url("base.css");\n.b {}', encoding='utf-8')  # Itself: left out.
            (Path(folder) / 'base.css').write_text('.a {}', encoding='utf-8')
            self.assertEqual(read_style(mine).split(), ['.a', '{}', '.b', '{}'])
            self.assertEqual(style_name(mine), 'mine.css')
            self.assertEqual([p.name for p in export_styles(folder)], ['base.css', 'mine.css'])
            self.assertIn('.a {}', (Path(folder) / 'For Anki' / 'mine.css').read_text(encoding='utf-8'))

    def test_every_card_type_can_be_told_apart_in_the_deck_and_the_preview(self):
        self.data['style']['file'] = str(STYLES / 'colours.css')
        rows, path = self.rows(), self.folder / 'deck.apkg'
        generate_anki_package(rows, path, self.config, [])
        with zipfile.ZipFile(path) as package:
            package.extract('collection.anki2', self.folder)
        database = sqlite3.connect(self.folder / 'collection.anki2')
        models = json.loads(database.execute('select models from col').fetchone()[0])
        database.close()
        preview = html_preview(rows, self.config)
        templates = {m['tmpls'][0]['name']: (m['tmpls'][0], m['css']) for m in models.values()}
        for kind in KINDS[1:]:
            template, css = templates[kind]
            self.assertTrue(template['qfmt'].startswith(f'<div class="kind kind-{kind}">{{{{Front}}}}'))
            self.assertIn(f'<hr id="answer"><div class="kind kind-{kind}">{{{{Back}}}}</div>', template['afmt'])
            self.assertIn('--k-violet', css)
            self.assertEqual(preview.count(f'<div class="kind kind-{kind}">'), 2)
        self.assertEqual(dict(summary_rows(self.config, rows))['Card style'], 'Colours · colours.css')


if __name__ == '__main__':
    unittest.main()
