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


OXFORD_IDIOMS = OXFORD.replace('<div class="idioms"><li class="sense"><span class="def">an idiom</span></li></div>',
    '<div class="idioms"><span class="idm-g"><div class="webtop"><span class="idm">run wild</span></div><ol>'
    '<li class="sense"><span class="sensetop"><span class="labels">(informal)</span></span><span class="def">to grow freely</span>'
    '<ul class="examples"><li><span class="x">The garden ran wild.</span></li></ul></li></ol></span></div>'
    '<aside class="phrasal_verb_links"><ul><li><span class="xh">run into</span></li><li><span class="xh">run out</span></li></ul></aside>')

CAMBRIDGE = ('<div class="pr entry-body__el"><div class="cid" id="cald4-1"></div><div class="pos-header dpos-h">'
             '<span class="headword"><span class="hw dhw">book</span></span><div class="posgram"><span class="pos dpos">noun</span>'
             '<span class="gram dgram">[ C ]</span></div><span class="uk dpron-i"><span class="pron">/<span class="ipa">bʊk</span>/</span></span>'
             '<span class="us dpron-i"><span class="pron">/<span class="ipa">bʊk</span>/</span></span></div><div class="pos-body">'
             '<div class="pr dsense"><h3 class="dsense_h"><span class="guideword dsense_gw">(<span>TEXT</span>)</span></h3>'
             '<div class="def-block"><div class="ddef_h"><span class="def-info"><span class="epp-xref">A1</span></span>'
             '<div class="def ddef_d">a written text :</div></div><div class="def-body">'
             '<div class="examp dexamp"><span class="lu dlu">read a book</span> <span class="eg deg">Have you read any <a>books</a> ?</span></div>'
             '<div class="examp dexamp"><span class="eg deg">Second example</span></div></div></div>'
             '<div class="pr phrase-block"><div class="phrase-head"><span class="phrase-title"><b>books</b></span></div>'
             '<div class="def-block"><div class="def ddef_d">financial records:</div></div></div></div></div>'
             '<div class="xref idioms"><div class="item"><span class="x-h">by the book</span></div></div>'
             '<div class="daccord"><li class="eg">More example</li></div></div>'
             '<div class="pr entry-body__el"><div class="cid" id="cacd-1"></div><div class="pos-header"><span class="pos dpos">noun</span></div>'
             '<div class="pos-body"><div class="pr dsense"><div class="def-block"><div class="def">a written text:</div></div>'
             '<div class="def-block"><div class="def">pages bound together:</div><div class="def-body">'
             '<div class="examp"><span class="eg">a book of stamps</span></div></div></div></div></div></div>')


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
        self.assertIn(f'{CARD_MARK} dict-ox2 dict-oxford dict-group pos-verb', card)
        self.assertIn('dict-form-label" dir="ltr">past simple</span><b dir="ltr">ran</b>', card)
        self.assertIn('<b>UK</b> /rʌn/', card)
        self.assertIn('<div class="dict-shcut">move fast</div>', card)
        self.assertIn('<span class="dict-num">1</span>', card)
        self.assertIn('<b class="dict-ex-cf">+ adv.</b> They ran off.', card)
        self.assertNotIn('Second example', card)
        self.assertNotIn('an idiom', card)  # Only Oxford's idiom groups (.idm-g) are shown.
        self.assertNotRegex(card, '[؀-ۿ]')  # Oxford cards hold no Persian, not even the verb label.
        self.assertIn('<span class="dict-pos-en" dir="ltr">verb</span>', card)

    def test_oxford_card_shows_idioms_and_phrasal_verbs(self):
        card = render_entry('run', BeautifulSoup(OXFORD_IDIOMS, 'html.parser'), 1)
        self.assertIn('dict-part-idioms', card)
        self.assertIn('<b class="dict-cam-phrase">run wild</b>', card)
        self.assertIn('dict-label">(informal)</span>', card)
        self.assertIn('to grow freely', card)
        self.assertIn('The garden ran wild.', card)
        self.assertIn('dict-part-phrasal_verbs', card)
        self.assertIn('>run into</span><span class="dict-chip dict-syn">run out<', card)

    def test_cambridge_card_in_the_shared_design(self):
        from app.cambridge_card import render_cambridge, render_saved
        card = render_cambridge(BeautifulSoup(CAMBRIDGE, 'html.parser'), 1)
        self.assertIn(f'{CARD_MARK} dict-cam2 dict-cambridge', card)
        self.assertIn('<span class="dict-hw" dir="ltr">book</span>', card)
        self.assertIn('<b>UK</b> /bʊk/', card)
        self.assertIn('class="dict-group pos-noun"', card)
        self.assertIn('dict-sub">[C]</span>', card)
        self.assertIn('<div class="dict-shcut">TEXT</div>', card)
        self.assertIn('dict-cefr">A1</span>', card)
        self.assertIn('<div class="dict-def">a written text</div>', card)  # Without Cambridge's final colon.
        self.assertIn('<b class="dict-ex-cf">read a book</b> Have you read any books?', card)
        self.assertNotIn('Second example', card)  # examples_per_definition = 1
        self.assertNotIn('More example', card)
        self.assertIn('<b class="dict-cam-phrase">books</b> financial records', card)
        self.assertIn('dict-part-idioms', card)
        self.assertIn('by the book', card)
        self.assertIn('American English', card)  # The other dictionary: only what the main one lacks.
        self.assertEqual(card.count('a written text'), 1)
        self.assertIn('pages bound together', card)
        old = render_saved('<div class="definition-group"><p><strong>a building:</strong></p><div class="example">an example</div></div>')
        self.assertIn('dict-cam2', old)
        self.assertIn('<div class="dict-def">a building</div>', old)
        self.assertIsNone(render_saved('<p>nothing</p>'))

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
        cambridge = self.save_old('cambridge', 'book', '<div class="gt-container"><div class="source-content"><p>old</p></div></div>',
                                  [{'url': 'https://dictionary.cambridge.org/dictionary/english/book',
                                    'html': '<div class="entry-body">' + CAMBRIDGE + '</div>'}])
        from app.sources import restyle_card
        rebuilt = restyle_card('cambridge', cambridge, '<p>old</p>', json.loads(json.dumps(
            [{'html': '<div class="entry-body">' + CAMBRIDGE + '</div>'}])))
        self.assertIn('dict-cam2', rebuilt)
        self.assertEqual(restyle_card('cambridge', cambridge, rebuilt, []), rebuilt)  # Rebuilt once.

    def test_results_without_pages_keep_their_card_and_offline_answers_are_built_again(self):
        old = '<div class="gt-container source-container" dir="rtl"><div class="source-content"><p>old</p></div></div>'
        self.save_old('fastdic', 'house', old, [])
        self.assertEqual(dictionary_content('fastdic', 'house', 1, self.ctx), old)
        offline = self.save_old('fastdic', 'ran', old, [{'offline_forms': True, 'results': []}])
        self.assertIsNone(self.ctx.dictionary_cache.get(offline, self.ctx))


if __name__ == '__main__':
    unittest.main()
