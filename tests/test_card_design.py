"""Fastdic and Oxford card design: coloured part-of-speech groups, forms, examples, and results saved
with the older design rebuilt from their saved pages (no lookup)."""
import copy
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import tomllib
import unittest
from unittest.mock import Mock

from bs4 import BeautifulSoup

from app.app_config import Config
from app.card_parts import CARD_MARK, pos_class
from app.dictionary_cache import cache_key
from app.oxford_scraper import render_entry
from app.sources import SourceContext, dictionary_content, render_fastdic

ROOT = Path(__file__).resolve().parents[1]

FASTDIC = ('<section class="results__container"><header class="results__header" data-values=\'{"word": "run"}\'>'
           '<h1>Run</h1><div class="results__header--audios"><span class="audio js-audio" data-type="us" data-src="RUN">rʌn</span></div>'
           '<div class="results__extra"><div class="results__extra-item"><p>گذشته‌ی ساده:</p><strong>ran</strong></div></div></header>'
           '<section id="meanings-sentences">'
           '<div class="meaning"><div class="pos"><span class="p" data-tooltip="فعل لازم">verb - intransitive</span>'
           '<span class="cefr">A1</span></div><p>دویدن</p><div class="sentences"><div class="result__sentences">'
           '<div class="sentence"><p>The children ran.</p></div><div class="sentence"><p>بچه‌ها دویدند.</p></div></div>'
           '<div class="result__sentences is-hide"><div class="sentence"><p>Second.</p></div></div></div></div>'
           '<div class="meaning"><div class="pos"><span class="p" data-tooltip="اسم">noun</span>'
           '<span class="countable-uncountable">countable</span></div><p><span class="british-american">ورزش</span> دو</p></div>'
           '<div class="meaning"><div class="pos"><span class="p">verb - transitive</span></div><p>اداره کردن</p></div>'
           '</section></section>')

OXFORD = ('<div class="entry"><div class="top-container"><div class="webtop"><h1 class="headword">run</h1>'
          '<span class="pos">verb</span><div class="symbols"><span class="ox3ksym_a1"></span></div>'
          '<span class="phonetics"><div class="phons_br"><span class="phon">/rʌn/</span></div></span>'
          '<table class="verb_forms_table"><tr class="verb_form" form="past"><td class="verb_form">'
          '<span class="vf_prefix">past simple</span> ran</td></tr></table></div></div>'
          '<ol class="senses_multiple"><span class="shcut-g"><h2 class="shcut">move fast</h2>'
          '<li class="sense" cefr="a1"><span class="grammar">[intransitive]</span><span class="def">to move using your legs</span>'
          '<ul class="examples"><li><span class="cf">+ adv.</span><span class="x">They ran <span class="cl">off</span> .</span></li>'
          '<li><span class="x">Second example</span></li></ul></li></span></ol>'
          '<div class="idioms"><li class="sense"><span class="def">an idiom</span></li></div></div>')


class CardDesignTests(unittest.TestCase):
    def setUp(self):
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.root = Path(self.temp.name)
        data = tomllib.loads((ROOT / 'config.toml').read_text(encoding='utf-8'))
        data['media'] = {'anki_directory': ''}
        data['language']['source'] = 'en'
        data['dictionary_cache'] = {'enabled': True, 'path': str(self.root / 'cache' / 'dict.sqlite3')}
        data['audio']['directory'] = str(self.root / 'Audio')
        data['output']['directory'] = str(self.root / 'Output')
        data['sources']['fastdic'] = {'enabled': True, 'examples_per_definition': 1}
        data['sources']['oxford'] = {'enabled': True, 'examples_per_definition': 1}
        self.data = data
        self.ctx = SourceContext(Config(self.root / 'config.toml', copy.deepcopy(data)))
        self.ctx.session.get = Mock(side_effect=AssertionError('Unexpected network'))

    def tearDown(self):
        self.ctx.close()
        self.temp.cleanup()

    def test_pos_colour_classes(self):
        self.assertEqual([pos_class(p) for p in ['verb - transitive', 'phrasal verb', 'adverb', 'noun', 'adjective', 'preposition', '']],
                         ['pos-verb', 'pos-verb', 'pos-adverb', 'pos-noun', 'pos-adjective', 'pos-other', 'pos-other'])

    def test_fastdic_card_groups_meanings_by_part_of_speech(self):
        card = render_fastdic(BeautifulSoup(FASTDIC, 'html.parser'), 1)
        self.assertIn(CARD_MARK, card)
        self.assertEqual(card.count('class="dict-group pos-verb"'), 1)  # Both verb meanings in one group.
        self.assertLess(card.index('pos-verb'), card.index('pos-noun'))  # Fastdic's order of first appearance.
        self.assertIn('<b class="dict-pos-fa dict-fa" dir="rtl">فعل</b>', card)
        self.assertIn('<b dir="ltr">ran</b>', card)
        self.assertIn('/rʌn/', card)
        self.assertIn('<div class="dict-ex-fa dict-fa" dir="rtl">بچه‌ها دویدند.</div>', card)
        self.assertNotIn('Second.', card)  # examples_per_definition = 1
        self.assertIn('dict-label dict-fa">ورزش', card)
        self.assertIn('<div class="dict-def dict-fa">دو</div>', card)  # The subject label is a tag, not in the meaning.
        for tag in ('A1', 'intransitive', 'transitive', 'countable'):
            self.assertIn(f'>{tag}</span>', card)

    def test_oxford_card_has_forms_numbered_senses_and_patterns(self):
        card = render_entry('run', BeautifulSoup(OXFORD, 'html.parser'), 1)
        self.assertIn(f'{CARD_MARK} dict-oxford dict-group pos-verb', card)
        self.assertIn('dict-form-label" dir="ltr">past simple</span><b dir="ltr">ran</b>', card)
        self.assertIn('<b>UK</b> /rʌn/', card)
        self.assertIn('<div class="dict-shcut">move fast</div>', card)
        self.assertIn('<span class="dict-num">1</span>', card)
        self.assertIn('<b class="dict-ex-cf">+ adv.</b> They ran off.', card)
        self.assertNotIn('Second example', card)
        self.assertNotIn('an idiom', card)
        self.assertNotRegex(card, '[؀-ۿ]')  # Oxford cards hold no Persian, not even the verb label.
        self.assertIn('<span class="dict-pos-en" dir="ltr">verb</span>', card)

    def save_old(self, source, word, content, documents):
        key = cache_key(source, word, self.ctx.config)
        self.ctx.dictionary_cache.put(key, source, word, content, '', documents, [])
        return key

    def stored(self, key):
        with closing(sqlite3.connect(self.ctx.dictionary_cache.path)) as db:
            return db.execute('SELECT content FROM results WHERE key=?', (key,)).fetchone()[0]

    def test_old_saved_results_are_rebuilt_from_their_pages_without_a_lookup(self):
        old = '<div class="gt-container source-container" dir="rtl"><div class="source-content"><p>old</p></div></div>'
        fastdic = self.save_old('fastdic', 'run', old, [{'url': 'https://fastdic.com/word/run', 'html': FASTDIC}])
        oxford = self.save_old('oxford', 'run', '<div class="gt-container"><div class="source-content">'
                               '<div class="lexin-form-note">runs → <b>run</b></div><p>old</p></div></div>',
                               [{'url': 'x', 'html': OXFORD}])
        card = dictionary_content('fastdic', 'run', 1, self.ctx)
        self.assertTrue(self.ctx.last_cache_hit)
        self.assertIn(CARD_MARK, card)
        self.assertEqual(self.stored(fastdic), card)  # Stored rebuilt: done once.
        card = dictionary_content('oxford', 'run', 1, self.ctx)
        self.assertIn(CARD_MARK, card)
        self.assertIn('runs → <b>run</b>', card)  # The form line is kept.
        self.assertIn(CARD_MARK, self.stored(oxford))

    def test_results_without_pages_keep_their_card_and_offline_answers_are_built_again(self):
        old = '<div class="gt-container source-container" dir="rtl"><div class="source-content"><p>old</p></div></div>'
        self.save_old('fastdic', 'house', old, [])
        self.assertEqual(dictionary_content('fastdic', 'house', 1, self.ctx), old)
        offline = self.save_old('fastdic', 'ran', old, [{'offline_forms': True, 'results': []}])
        self.assertIsNone(self.ctx.dictionary_cache.get(offline, self.ctx))


if __name__ == '__main__':
    unittest.main()
