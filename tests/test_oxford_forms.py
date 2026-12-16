"""Oxford word forms: went ("past tense of go"), children (no page; found by Oxford's search)."""
import copy
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import Mock

import requests

from app.app_config import Config, ConfigError
from app.oxford_scraper import NotInOxford, entry_forms, oxford_content, oxford_forms
from app.sources import SourceContext, dictionary_content
from bs4 import BeautifulSoup

ROOT = 'https://www.oxfordlearnersdictionaries.com'
REPO = Path(__file__).resolve().parents[1]


def entry(headword, pos, senses, forms='', idioms=''):
    return (f'<html><body><div class="entry"><div class="top-container"><div class="webtop">'
            f'<h1 class="headword">{headword}</h1> <span class="pos">{pos}</span>{forms}</div></div>'
            f'<ol class="senses_multiple">{senses}</ol>{idioms}</div></body></html>')


def sense(definition, example='An example.'):
    return f'<li class="sense"><span class="def">{definition}</span><ul class="examples"><li><span class="x">{example}</span></li></ul></li>'


VERB_FORMS = ('<table class="verb_forms_table"><tr class="verb_form" form="past"><td class="verb_form">'
              '<span class="vf_prefix">past simple</span> went</td></tr><tr class="verb_form" form="thirdps">'
              '<td class="verb_form"><span class="vf_prefix">he / she / it</span> goes</td></tr></table>')
GO = entry('go', 'verb', sense('to move from one place to another'), VERB_FORMS)
GO_NOUN = entry('go', 'noun', sense('a turn in a game'))
WENT = entry('went', 'verb', '<li class="sense"><span class="sensetop"><span class="xrefs" xt="ptof">'
             f'<span class="prefix">past tense of</span> <a class="Ref" href="{ROOT}/definition/english/go_1">'
             '<span class="xh">go</span></a></span></span></li>')
CHILD = entry('child', 'noun', sense('a young human'),
              '<div class="inflections">(plural <span class="inflected_form">children</span>)</div>')
IDIOM_ONLY = entry('go', 'adverb', '', idioms='<div class="idioms"><li class="sense"><span class="def">idiom</span></li></div>')


def reply(text, url, status=200):
    response = Mock(text=text, url=url, status_code=status)
    response.raise_for_status = Mock()
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(f'HTTP {status}', response=response)
    return response


class Context:
    def __init__(self, pages):
        self.pages, self.asked, self.documents, self.issues = pages, [], [], []
        self.config = Mock()
        self.config.section.return_value = {'oxford': {'examples_per_definition': 2}}

    def fetch(self, url):
        self.asked.append(url)
        page = self.pages.get(url)
        if page is None:
            page = reply('missing', url, 404)
        page.raise_for_status()
        return page

    def capture_entry(self, markup, url):
        self.documents.append({'html': markup, 'url': url})

    def issue(self, word, source, message):
        self.issues.append((word, source, str(message)))


def link(text, path):
    return text.replace('</body>', f'<a href="{ROOT}/definition/english/{path}">x</a></body>')


class OxfordFormTests(unittest.TestCase):
    def test_entry_forms_reads_verb_forms_and_plurals(self):
        self.assertEqual(entry_forms(BeautifulSoup(GO, 'html.parser').select_one('.entry')),
                         ('go', {'go', 'went', 'goes'}))
        self.assertEqual(oxford_forms([{'html': CHILD}, {'html': GO}]), ('child', {'child', 'children'}))
        self.assertEqual(oxford_forms([{'html': '<p>none</p>'}]), ('', set()))

    def test_went_shows_go_under_a_form_note(self):
        ctx = Context({f'{ROOT}/definition/english/went': reply(WENT, f'{ROOT}/definition/english/went'),
                       f'{ROOT}/definition/english/go_1': reply(link(GO, 'go_2'), f'{ROOT}/definition/english/go_1'),
                       f'{ROOT}/definition/english/go_2': reply(GO_NOUN, f'{ROOT}/definition/english/go_2')})
        content = oxford_content('went', ctx)
        self.assertTrue(content.startswith('<div class="lexin-form-note">went → <b>go</b></div>'))
        self.assertIn('to move from one place to another', content)
        self.assertNotIn('a turn in a game', content)  # The noun go does not list "went".
        self.assertEqual(ctx.issues, [])

    def test_children_is_found_through_oxford_search(self):
        search = f'{ROOT}/search/english/direct/?q=children'
        ctx = Context({search: reply(CHILD, f'{ROOT}/definition/english/child?q=children')})
        content = oxford_content('children', ctx)
        self.assertIn('children → <b>child</b>', content)
        self.assertIn('a young human', content)
        self.assertEqual(ctx.asked, [f'{ROOT}/definition/english/children', search])

    def test_unknown_word_still_reports_not_found(self):
        search = f'{ROOT}/search/english/direct/?q=qzxwvk'
        ctx = Context({search: reply('<h1>No exact match</h1>', f'{ROOT}/spellcheck/english/?q=qzxwvk')})
        with self.assertRaises(NotInOxford):  # Not found, not an error: the word is left out of the deck.
            oxford_content('qzxwvk', ctx)

    def test_search_hit_that_does_not_list_the_word_is_refused(self):
        search = f'{ROOT}/search/english/direct/?q=goed'
        ctx = Context({search: reply(GO, f'{ROOT}/definition/english/go_1?q=goed')})
        with self.assertRaisesRegex(ValueError, 'No exact Oxford headword'):
            oxford_content('goed', ctx)

    def test_numbered_entry_with_only_idioms_is_skipped_without_an_error(self):
        ctx = Context({f'{ROOT}/definition/english/go': reply(link(GO, 'go_4'), f'{ROOT}/definition/english/go_1'),
                       f'{ROOT}/definition/english/go_4': reply(IDIOM_ONLY, f'{ROOT}/definition/english/go_4')})
        content = oxford_content('go', ctx)
        self.assertNotIn('lexin-form-note', content)
        self.assertEqual(ctx.issues, [])


class OxfordSavedFormTests(unittest.TestCase):
    """went and children answered from the saved Oxford results of go and child."""

    def setUp(self):
        (REPO / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=REPO / 'Output')
        self.root = Path(self.temp.name)
        self.data = tomllib.loads((REPO / 'config.toml').read_text(encoding='utf-8'))
        self.data['media'] = {'anki_directory': ''}
        self.data['language']['source'] = 'en'
        self.data['dictionary_cache'] = {'enabled': True, 'path': str(self.root / 'cache' / 'dict.sqlite3')}
        self.data['audio']['directory'] = str(self.root / 'Audio')
        self.data['output']['directory'] = str(self.root / 'Output')
        self.data['sources']['oxford'] = {'enabled': True, 'examples_per_definition': 3}
        self.contexts = []

    def tearDown(self):
        for ctx in self.contexts:
            ctx.close()
        self.temp.cleanup()

    def context(self, pages=None, offline_forms=None):
        data = copy.deepcopy(self.data)
        if offline_forms is not None:
            data['sources']['oxford']['offline_forms'] = offline_forms
        ctx = SourceContext(Config(self.root / 'config.toml', data))
        self.contexts.append(ctx)
        ctx.session.get = Mock(side_effect=AssertionError('Unexpected network'))
        if isinstance(pages, Exception):
            ctx.fetch = Mock(side_effect=pages)
        elif pages is not None:
            fake = Context(pages)
            ctx.fetch = fake.fetch
        return ctx

    def save_go(self):
        url = f'{ROOT}/definition/english/go'
        content = dictionary_content('oxford', 'go', 1, self.context({url: reply(GO, f'{ROOT}/definition/english/go_1')}))
        self.assertIn('to move from one place to another', content)
        return content

    def test_without_internet_went_is_answered_from_saved_go_and_not_saved(self):
        go = self.save_go()
        ctx = self.context(requests.ConnectionError('no internet'))
        content = dictionary_content('oxford', 'went', 2, ctx)
        self.assertIn('<strong>went</strong> is the <strong>past simple</strong> form of <b>go</b>', content)
        self.assertTrue(content.endswith(go))
        self.assertTrue(ctx.last_offline and ctx.store_skipped)

    def test_offline_forms_answers_without_asking_oxford(self):
        self.save_go()
        ctx = self.context(offline_forms=True)  # Any request fails the test.
        self.assertIn('<strong>goes</strong> is the <strong>third-person singular</strong> form of <b>go</b>', dictionary_content('oxford', 'goes', 2, ctx))
        self.assertTrue(ctx.last_offline)

    def test_not_found_is_not_answered_from_saved_words(self):
        self.save_go()
        ctx = self.context({})  # Every page and the search answer 404.
        self.assertEqual(dictionary_content('oxford', 'goes', 2, ctx), '')  # Not in Oxford, not from saved go.
        self.assertTrue(ctx.definitely_absent)
        self.assertFalse(ctx.last_offline)

    def test_offline_forms_must_be_boolean(self):
        import tomlkit
        from app.app_config import load_config
        doc = tomlkit.parse((REPO / 'config.toml').read_text(encoding='utf-8'))
        doc['sources']['oxford']['offline_forms'] = 'yes'
        path = self.root / 'config.toml'
        path.write_text(tomlkit.dumps(doc), encoding='utf-8')
        with self.assertRaisesRegex(ConfigError, 'sources.oxford.offline_forms'):
            load_config(path, check_files=False)
        doc['sources']['oxford']['offline_forms'] = True
        path.write_text(tomlkit.dumps(doc), encoding='utf-8')
        load_config(path, check_files=False)  # Accepted for Oxford.


class SensePluralTests(unittest.TestCase):
    MOUSE = ('<div class="entry"><div class="top-container"><div class="webtop"><h1 class="headword">mouse</h1>'
             '<span class="pos">noun</span></div></div><ol><li class="sense"><div class="inflections">(plural '
             '<span class="inflected_form">mice</span>)</div><span class="def">a small animal</span></li>'
             '<li class="sense"><div class="inflections">(plural <span class="inflected_form">mice</span> or '
             '<span class="inflected_form">mouses</span>)</div><span class="def">a computer device</span></li></ol>'
             '<div class="idioms"><li class="sense"><div class="inflections">(<span class="inflected_form">mousy</span>)'
             '</div><span class="def">an idiom</span></li></div></div>')

    def test_plurals_given_in_senses_are_forms_but_not_those_of_idioms(self):
        headword, forms = entry_forms(BeautifulSoup(self.MOUSE, 'html.parser').select_one('.entry'))
        self.assertEqual((headword, forms), ('mouse', {'mouse', 'mice', 'mouses'}))

    def test_an_index_built_by_an_older_rule_is_rebuilt(self):
        import sqlite3
        from app.dictionary_cache import DictionaryCache
        with tempfile.TemporaryDirectory() as folder:
            store = DictionaryCache(Path(folder) / 'c.sqlite3')
            store.put('k1', 'oxford', 'mouse', '<p>mouse</p>', '', [{'html': self.MOUSE}], [])
            db = sqlite3.connect(Path(folder) / 'c.sqlite3')
            with db:  # As 5.18.0 left it: no mice, no version.
                db.execute("DELETE FROM source_forms WHERE form = 'mice'")
            db.close()
            self.assertEqual([r['headword'] for r in store.form_results('oxford', 'mice')], ['mouse'])


if __name__ == '__main__':
    unittest.main()
