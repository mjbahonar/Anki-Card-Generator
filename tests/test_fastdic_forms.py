"""Fastdic word forms answered from saved results: ran, runs, running -> the saved result of run."""
import copy
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import tomllib
import unittest
from unittest.mock import Mock

import requests

from app.app_config import Config
from app.dictionary_cache import cache_key, fastdic_forms
from app.sources import SourceContext, dictionary_content

ROOT = Path(__file__).resolve().parents[1]


def page(word, title, forms, meaning):
    values = json.dumps({'word': word, 'meaning': meaning, 'url': '/word/' + word})
    extra = ''.join(f'<div class="results__extra-item"><p>{label}:</p><strong>{value}</strong></div>'
                    for label, value in forms)
    return (f'<html><body><section class="results__container"><section id="word">'
            f"<header class=\"results__header js-history\" data-values='{values}'><h1>{title}</h1>"
            f'<div class="results__header--column"><div class="results__extra">{extra}</div></div></header></section>'
            f'<section id="meanings-sentences"><div class="meaning"><div class="pos"><span class="p">verb</span></div>'
            f'<p>{meaning}</p></div></section></section></body></html>')


RUN = page('run', 'Run', [('گذشته‌ی ساده', '<a href="/word/ran">ran</a>'), ('شکل سوم', 'run'),
                          ('سوم‌شخص مفرد', 'runs'), ('وجه وصفی حال', 'running')], 'دویدن')
CHILD = page('child', 'Child', [('شکل جمع', 'children')], 'بچه')


def response(text, url, status=200):
    reply = Mock(text=text, url=url, status_code=status, headers={'Content-Type': 'text/html; charset=utf-8'})
    reply.raise_for_status = Mock()
    if status >= 400:
        reply.raise_for_status.side_effect = requests.HTTPError(f'HTTP {status}', response=reply)
    return reply


class FastdicFormTests(unittest.TestCase):
    def setUp(self):
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.root = Path(self.temp.name)
        self.data = tomllib.loads((ROOT / 'config.toml').read_text(encoding='utf-8'))
        self.data['media'] = {'anki_directory': ''}
        self.data['language']['source'] = 'en'
        self.data['dictionary_cache'] = {'enabled': True, 'path': str(self.root / 'cache' / 'dict.sqlite3')}
        self.data['audio']['directory'] = str(self.root / 'Audio')
        self.data['output']['directory'] = str(self.root / 'Output')
        self.data['sources']['fastdic'] = {'enabled': True, 'examples_per_definition': 3}
        self.contexts = []

    def tearDown(self):
        for ctx in self.contexts:
            ctx.close()
        self.temp.cleanup()

    def context(self, offline_forms=None, pages=None):
        data = copy.deepcopy(self.data)
        if offline_forms is not None:
            data['sources']['fastdic']['offline_forms'] = offline_forms
        ctx = SourceContext(Config(self.root / 'config.toml', data))
        self.contexts.append(ctx)
        ctx.session.get = Mock(side_effect=pages or AssertionError('Unexpected network'))
        return ctx

    def save(self, word, markup, url):
        ctx = self.context(pages=[response(markup, url)])
        content = dictionary_content('fastdic', word, 1, ctx)
        self.assertIn('fastdic', content.lower())
        return content

    def rows(self):
        with closing(sqlite3.connect(self.root / 'cache' / 'dict.sqlite3')) as db:
            return dict(db.execute('SELECT word, documents FROM results').fetchall())

    def test_forms_are_read_from_the_page_header(self):
        self.assertEqual(fastdic_forms([{'html': RUN}]), ('run', {'run', 'ran', 'runs', 'running'}))
        self.assertEqual(fastdic_forms([{'html': '<p>no header</p>'}]), ('', set()))

    def test_offline_forms_answers_a_form_without_fastdic_and_saves_it(self):
        run = self.save('run', RUN, 'https://fastdic.com/word/run')
        ctx = self.context(offline_forms=True)
        content = dictionary_content('fastdic', 'ran', 2, ctx)
        self.assertIn('lexin-form-note', content)
        self.assertIn('<strong>ran</strong> is the <strong>past simple</strong> form of <b>run</b>', content)
        self.assertTrue(content.endswith(run))
        self.assertTrue(ctx.last_offline)
        self.assertIn('"offline_forms": true', self.rows()['ran'])
        again = self.context(offline_forms=True)
        self.assertEqual(dictionary_content('fastdic', 'ran', 3, again), content)
        self.assertTrue(again.last_cache_hit)

    def test_by_default_fastdic_is_asked_and_saved_words_only_help_without_internet(self):
        self.save('run', RUN, 'https://fastdic.com/word/run')
        ran = page('ran', 'Ran', [('مصدر', 'run')], 'زمان گذشته ساده فعل Run')
        online = self.context(pages=[response(ran, 'https://fastdic.com/word/ran')])
        self.assertIn('زمان گذشته', dictionary_content('fastdic', 'ran', 2, online))
        self.assertFalse(online.last_offline)
        offline = self.context(pages=requests.ConnectionError('no internet'))
        content = dictionary_content('fastdic', 'running', 3, offline)
        self.assertIn('<strong>running</strong> is the <strong>present participle</strong> form of <b>run</b>', content)
        self.assertTrue(offline.last_offline and offline.store_skipped)
        self.assertNotIn('running', self.rows())  # The next run with internet asks Fastdic again.

    def test_not_found_and_unknown_forms_are_not_answered_from_saved_words(self):
        self.save('run', RUN, 'https://fastdic.com/word/run')
        missing = self.context(pages=[response('gone', 'https://fastdic.com/word/runs', 410)])
        self.assertEqual(dictionary_content('fastdic', 'runs', 2, missing), '')  # 410: not in Fastdic.
        self.assertTrue(missing.definitely_absent)
        self.assertFalse(missing.last_offline)
        offline = self.context(pages=requests.ConnectionError('no internet'))
        with self.assertRaises(requests.ConnectionError):
            dictionary_content('fastdic', 'walked', 3, offline)

    def test_redirected_plural_answers_its_base_word_without_a_note(self):
        self.save('children', CHILD, 'https://fastdic.com/word/child')
        ctx = self.context(offline_forms=True)
        content = dictionary_content('fastdic', 'child', 2, ctx)
        self.assertNotIn('lexin-form-note', content)
        self.assertIn('بچه', content)

    def test_results_saved_before_the_index_are_indexed_on_first_use(self):
        self.save('run', RUN, 'https://fastdic.com/word/run')
        with closing(sqlite3.connect(self.root / 'cache' / 'dict.sqlite3')) as db, db:
            db.execute('DELETE FROM source_forms')
        from app import dictionary_cache
        dictionary_cache.FORMS_INDEXED.clear()  # A new program run: the database is checked for unindexed results.
        ctx = self.context(offline_forms=True)
        self.assertIn('<strong>ran</strong> is the <strong>past simple</strong> form of <b>run</b>', dictionary_content('fastdic', 'ran', 2, ctx))

    def test_unindexed_results_are_looked_for_once_per_program_run(self):
        from unittest.mock import patch
        from app import dictionary_cache
        self.save('run', RUN, 'https://fastdic.com/word/run')
        dictionary_cache.FORMS_INDEXED.clear()
        store = dictionary_cache.DictionaryCache(self.root / 'cache' / 'dict.sqlite3')
        real = store._index_missing_forms
        with patch.object(store, '_index_missing_forms', side_effect=real) as scan:
            for _ in range(3):
                self.assertEqual([row['headword'] for row in store.form_results('fastdic', 'ran')], ['run'])
        self.assertEqual(scan.call_count, 1)  # It read every saved result for each word (0.6 s a word).

    def test_option_does_not_change_saved_result_keys(self):
        base = self.context().config
        data = copy.deepcopy(base.data)
        data['sources']['fastdic']['offline_forms'] = True
        self.assertEqual(cache_key('fastdic', 'run', base), cache_key('fastdic', 'run', Config(base.path, data)))
        data['sources']['fastdic']['examples_per_definition'] = 1
        other = self.context()
        other.config.data['sources']['fastdic']['examples_per_definition'] = 1
        self.save('run', RUN, 'https://fastdic.com/word/run')
        other.config.data['sources']['fastdic']['offline_forms'] = True
        self.assertEqual(other.saved_forms('fastdic', 'ran'), '')  # Saved with other settings: not used.


ABSORB = page('absorb', 'Absorb', [('گذشته‌ی ساده', 'absorbed'), ('سوم‌شخص مفرد', 'absorbs'),
                                ('وجه وصفی حال', 'absorbing')], 'جذب کردن')
# Fastdic's adjective page also lists the verb's forms absorbs and absorbing.
ABSORBED = page('absorbed', 'Absorbed', [('سوم‌شخص مفرد', 'absorbs'), ('وجه وصفی حال', 'absorbing'),
                                        ('صفت تفضیلی', 'more absorbed')], 'مجذوب')
EXTRAS = ('<section id="synonyms-antonyms"><ol><li class="result__synonyms_antonyms"><div class="definition">'
          '<span class="pos"><span class="p">noun</span></span> master</div>'
          '<div class="synonyms_antonyms synonyms_antonyms--synonyms"><div class="synonyms_antonyms--title"><strong>Synonyms:</strong></div>'
          '<div class="synonyms_antonyms--content"><span class="synonyms"><a href="/word/leader">leader</a></span>'
          '<span class="synonyms"><a href="/word/ruler">ruler</a></span></div></div>'
          '<div class="synonyms_antonyms synonyms_antonyms--antonyms"><div class="synonyms_antonyms--title"><strong>Antonyms:</strong></div>'
          '<div class="synonyms_antonyms--content"><span class="antonyms"><a href="/word/servant">servant</a></span></div></div>'
          '</li></ol></section>'
          '<section id="collocations"><div class="results__english-idioms"><p class="english"><a>the lords</a></p>'
          '<p class="persian">مجلس لردان</p></div></section>'
          '<section id="idioms"><div class="results__english-idioms"><p class="english"><a>lord it (over)</a></p>'
          '<p class="persian">آقابالا سری کردن</p></div></section>')


class BaseWordTests(FastdicFormTests):
    """absorbed has its own page (adjective) and is also absorb's past."""

    def test_a_word_with_its_own_page_also_gets_its_base_word(self):
        absorb = self.save('absorb', ABSORB, 'https://fastdic.com/word/absorb')
        content = self.save('absorbed', ABSORBED, 'https://fastdic.com/word/absorbed')
        self.assertIn('مجذوب', content)  # Its own page first,
        self.assertIn('form of <b>absorb</b>', content)  # then absorb's card.
        self.assertTrue(content.endswith(absorb))
        self.assertNotIn('lexin-form-note', self.stored('absorbed'))  # Added when shown, not saved twice.
        self.assertNotIn('absorb →', dictionary_content('fastdic', 'absorb', 3, self.context()))

    def test_a_form_listed_by_a_page_of_another_form_goes_to_the_base_word_only(self):
        self.save('absorb', ABSORB, 'https://fastdic.com/word/absorb')
        self.save('absorbed', ABSORBED, 'https://fastdic.com/word/absorbed')
        content = dictionary_content('fastdic', 'absorbs', 3, self.context(offline_forms=True))
        self.assertIn('<strong>absorbs</strong> is the <strong>third-person singular</strong> form of <b>absorb</b>', content)
        self.assertNotIn('form of <b>absorbed</b>', content)  # absorbed is itself a form of absorb.
        self.assertNotIn('مجذوب', content)

    def test_word_forms_on_the_database_page_count_fastdic_too(self):
        self.save('absorb', ABSORB, 'https://fastdic.com/word/absorb')
        self.context(offline_forms=True).dictionary_cache.form_results('fastdic', 'absorbs')  # Builds the index.
        self.assertEqual(self.context().dictionary_cache.stats()['forms'], 4)  # absorb, absorbed, absorbs, absorbing

    def test_card_has_english_synonyms_collocations_and_idioms(self):
        lord = page('lord', 'Lord', [('شکل جمع', 'lords')], 'ارباب').replace('</section></section>',
                                                                          '</section>' + EXTRAS + '</section>')
        content = self.save('lord', lord, 'https://fastdic.com/word/lord')
        for text in ('dict-fd4', 'English meanings', 'dict-syn-def">master<', 'dict-chip dict-syn">leader',
                     'dict-chip dict-ant">servant', 'Collocations', 'the lords', 'مجلس لردان', 'Idioms', 'lord it (over)'):
            self.assertIn(text, content)

    def test_word_family_phrasal_verbs_register_and_notes(self):
        extras = ('<section id="word-family"><div class="result__word-family"><div class="pos"><span class="p">noun</span></div>'
                  '<a href="/word/adaptation">adaptation</a>, <strong>adapter</strong></div>'
                  '<div class="result__word-family"><div class="pos"><span class="p">verb - transitive</span></div>'
                  '<a href="/word/adapt">adapt</a></div></section>'
                  '<section id="phrasal-verbs"><div class="results__english-idioms"><p class="english"><a>climb down</a></p>'
                  '<p class="persian">کوتاه آمدن</p><p class="persian">پایین آمدن</p></div></section>')
        markup = page('adapter', 'Adapter', [], 'مبدل').replace(
            '<span class="p">verb</span></div><p>مبدل</p>',
            '<span class="p">verb</span><span class="formal-informal">informal</span></div><p>مبدل</p>'
            '<div class="meaning-description"><p>British spelling: adaptor</p></div>').replace(
            '</section></section>', '</section>' + extras + '</section>')
        content = self.save('adapter', markup, 'https://fastdic.com/word/adapter')
        for text in ('dict-part-word_family', 'dict-tag dict-sub">noun</span>', 'dict-fam dict-fam-self">adapter',
                     'dict-tag dict-sub">verb</span><span class="dict-chip dict-fam">adapt',
                     '<div>کوتاه آمدن</div><div>پایین آمدن</div>', 'dict-label">informal', 'dict-note dict-fa" dir="rtl">British spelling: adaptor', 'dict-part-phrasal_verbs'):
            self.assertIn(text, content)
        self.assertLess(content.index('dict-part-word_family'), content.index('dict-part-phrasal_verbs'))

    def test_parts_turned_off_leave_the_card_but_stay_saved(self):
        lord = page('lord', 'Lord', [('شکل جمع', 'lords')], 'ارباب').replace('</section></section>',
                                                                          '</section>' + EXTRAS + '</section>')
        full = self.save('lord', lord, 'https://fastdic.com/word/lord')
        key = cache_key('fastdic', 'lord', self.context().config)
        self.data['sources']['fastdic'].update(idioms=False, english=False)
        ctx = self.context()
        self.assertEqual(cache_key('fastdic', 'lord', ctx.config), key)  # Same saved result, no lookup.
        shown = dictionary_content('fastdic', 'lord', 2, ctx)
        self.assertTrue(ctx.last_cache_hit)
        self.assertIn('Collocations', shown)
        self.assertNotIn('lord it (over)', shown)
        self.assertNotIn('English meanings', shown)
        self.assertIn('lord it (over)', self.stored('lord'))  # The saved result keeps every part.
        self.assertIn('lord it (over)', full)

    def test_english_meanings_after_the_persian_ones_and_first_when_english_only(self):
        from app.card_parts import english_only
        lord = page('lord', 'Lord', [('شکل جمع', 'lords')], 'ارباب').replace('</section></section>',
                                                                          '</section>' + EXTRAS + '</section>')
        content = self.save('lord', lord, 'https://fastdic.com/word/lord')
        self.assertLess(content.index('dict-group'), content.index('dict-part-english'))
        self.assertLess(content.index('dict-part-english'), content.index('dict-part-collocations'))
        shown = english_only(content)
        self.assertLess(shown.index('dict-head'), shown.index('dict-part-english'))
        self.assertLess(shown.index('dict-part-english'), shown.index('dict-part-collocations'))

    def test_english_only_leaves_the_persian_out_of_cards_only(self):
        lord = page('lord', 'Lord', [('شکل جمع', 'lords')], 'ارباب').replace('</section></section>',
                                                                          '</section>' + EXTRAS + '</section>')
        self.save('lord', lord, 'https://fastdic.com/word/lord')
        key = cache_key('fastdic', 'lord', self.context().config)
        self.data['sources']['fastdic']['english_only'] = True
        ctx = self.context()
        self.assertEqual(cache_key('fastdic', 'lord', ctx.config), key)  # Same saved result, no lookup.
        shown = dictionary_content('fastdic', 'lord', 2, ctx)
        self.assertTrue(ctx.last_cache_hit)
        import re
        self.assertFalse(re.search('[؀-ۿ]', shown.replace('dir="rtl"', '')), shown)  # No Persian.
        for text in ('dict-en-only', 'dict-form-label" dir="ltr">plural', 'master', 'the lords', 'lord it (over)'):
            self.assertIn(text, shown)
        self.assertIn('ارباب', self.stored('lord'))  # The saved result keeps the Persian.

    def stored(self, word):
        with closing(sqlite3.connect(self.root / 'cache' / 'dict.sqlite3')) as db:
            return db.execute('SELECT content FROM results WHERE word = ?', (word,)).fetchone()[0]


class SlimPageTests(unittest.TestCase):
    PAGE = ('<section class="results__container"><section class="search"><form class="js-search-box">'
            '<input value="run"/></form></section><svg viewBox="0 0 9 9"><path d="M0 0L9 9"/></svg>'
            '<script>track()</script><!-- ad -->\n\n   <header class="results__header"><h1>run</h1>'
            '<span class="audio" data-src="https://fastdic.com/a.mp3">/rʌn/</span></header>'
            '<p class="meaning">دویدن</p><div class="results__faqs">FAQ</div><div class="results__cite">cite</div>'
            '</section>')

    def test_icons_scripts_and_site_boxes_go_text_and_media_links_stay(self):
        from app.dictionary_cache import slim_page
        slim = slim_page(self.PAGE)
        for gone in ('<svg', 'track()', '<!--', 'js-search-box', 'FAQ', 'cite', '\n\n'):
            self.assertNotIn(gone, slim)
        for kept in ('<h1>run</h1>', 'data-src="https://fastdic.com/a.mp3"', '/rʌn/', 'دویدن', 'results__header'):
            self.assertIn(kept, slim)
        self.assertEqual(slim_page(slim), slim)

    def test_compact_slims_saved_pages_and_keeps_the_card(self):
        from app.dictionary_cache import DictionaryCache
        with tempfile.TemporaryDirectory() as folder:
            store = DictionaryCache(Path(folder) / 'c.sqlite3')
            store.put('k1', 'fastdic', 'run', '<p>card</p>', '', [{'url': 'u', 'html': self.PAGE}], [])
            store.put('k2', 'lexin', 'hus', '', '', [{'html': '<svg></svg>'}], [])  # Lexin pages are left alone.
            self.assertEqual(store.slim_pages(), 1)
            with closing(sqlite3.connect(Path(folder) / 'c.sqlite3')) as db:
                documents, content = db.execute("SELECT documents, content FROM results WHERE key='k1'").fetchone()
            self.assertNotIn('<svg', documents)
            self.assertEqual(content, '<p>card</p>')
            self.assertEqual(store.slim_pages(), 0)


    def test_ads_and_their_pictures_are_removed(self):
        from app.dictionary_cache import DictionaryCache, slim_page
        ad = ('<section class="tab-wrapper tab-big"><p class="persian">تبلیغات</p><a class="tab" href="https://fastdic.com/go/1/14">'
              '<picture><img src="https://cdn.fastdic.com/tab-images/1.jpg"/></picture></a></section>'
              '<div class="vt-word-banner">AI tool</div><section id="near-words">near</section><section id="cite">cite</section>'
              '<div class="js-gallery"><img class="noun-image" src="https://cdn.fastdic.com/meaning-images/x.png"/></div>')
        markup = self.PAGE.replace('<p class="meaning">', ad + '<img src="https://fastdic.com/kept.png"/><p class="meaning">')
        slim = slim_page(markup)
        for gone in ('تبلیغات', '/go/', 'tab-images', 'AI tool', 'near', 'meaning-images'):
            self.assertNotIn(gone, slim)
        self.assertIn('kept.png', slim)
        with tempfile.TemporaryDirectory() as folder:
            pictures = []
            for name in ('ad.webp', 'kept.png'):
                (Path(folder) / name).write_bytes(name.encode() * 20)
                pictures.append((Path(folder) / name, 'archive'))
            store = DictionaryCache(Path(folder) / 'c.sqlite3')
            assets = {'https://cdn.fastdic.com/tab-images/1.jpg': 'ad.webp', 'https://fastdic.com/kept.png': 'kept.png'}
            store.put('k1', 'fastdic', 'run', '<p>card</p>', '', [{'url': 'u', 'html': markup, 'assets': assets}], pictures)
            self.assertEqual(store.slim_pages(), 1)
            with closing(sqlite3.connect(Path(folder) / 'c.sqlite3')) as db:
                self.assertEqual(db.execute('SELECT filename FROM result_media').fetchall(), [('kept.png',)])
                self.assertEqual(db.execute('SELECT COUNT(*) FROM assets').fetchone()[0], 1)
                documents = json.loads(db.execute('SELECT documents FROM results').fetchone()[0])
            self.assertEqual(documents[0]['assets'], {'https://fastdic.com/kept.png': 'kept.png'})


class AudioFolderTests(unittest.TestCase):
    def test_recordings_in_the_audio_folder_are_counted_by_provider(self):
        from app.gui.tools import audio_folder
        with tempfile.TemporaryDirectory() as folder:
            for name in ('fastdic_us_en_run.mp3', 'fastdic_uk_en_run.mp3', 'google_tts_no_hus.mp3', 'lexin_no_hus.mp3',
                         'abc.mp3', 'notes.txt'):
                (Path(folder) / name).write_bytes(b'x' * 10)
            info = audio_folder(folder)
            self.assertEqual((info['files'], info['bytes']), (5, 50))
            self.assertEqual(info['providers'], {'fastdic': 2, 'google_tts': 1, 'lexin': 1, 'other': 1})
            self.assertEqual(audio_folder(Path(folder) / 'missing')['files'], 0)

if __name__ == '__main__':
    unittest.main()
