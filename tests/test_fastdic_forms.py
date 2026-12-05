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
        self.assertIn('ran → <b>run</b>', content)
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
        self.assertIn('running → <b>run</b>', content)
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
        ctx = self.context(offline_forms=True)
        self.assertIn('ran → <b>run</b>', dictionary_content('fastdic', 'ran', 2, ctx))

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


if __name__ == '__main__':
    unittest.main()
