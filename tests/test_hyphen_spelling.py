"""A word written with a hyphen that a dictionary does not have is tried again with a space and without it."""
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from app.app_config import Config
from app.oxford_scraper import _same
from app.sources import SourceContext, dictionary_content, hyphen_variants

ROOT = Path(__file__).resolve().parents[1]


class HyphenTests(unittest.TestCase):
    def test_variants(self):
        self.assertEqual(hyphen_variants('address-bar'), ['address bar', 'addressbar'])
        self.assertEqual(hyphen_variants('e-mail'), ['e mail', 'email'])
        self.assertEqual(hyphen_variants('-ish'), [])
        self.assertEqual(hyphen_variants('book'), [])

    def test_oxford_headword_with_a_space_matches(self):
        self.assertTrue(_same('address bar', 'address-bar'))
        self.assertFalse(_same('address', 'address-bar'))

    def test_oxford_word_list_spellings(self):
        for headword, word in (('bird\u2019s nest soup', 'bird-s-nest-soup'), ('blasé', 'blase'), ('AS (level)', 'as-level'),
                               ('bid 1', 'bid1'), ('Assn.', 'assn'), ('BlackBerry\u2122', 'blackberrytm')):
            self.assertTrue(_same(headword, word), word)
        self.assertFalse(_same('child', 'children'))

    def test_old_not_in_oxford_is_checked_again(self):
        from app.oxford_scraper import MATCH_RULES
        from app.sources import oxford_absence_current
        self.assertFalse(oxford_absence_current([{'not_found': True}]))
        self.assertTrue(oxford_absence_current([{'not_found': True, 'match_rules': MATCH_RULES}]))

    def test_oxford_page_with_only_an_idiom_is_a_card(self):
        from bs4 import BeautifulSoup
        from app.oxford_scraper import render_entry
        page = ('<div class="entry"><h1 class="headword">aback</h1><div class="webtop"><span class="pos">adverb</span></div>'
                '<div class="idioms"><span class="idm-g"><div class="top-container"><span class="idm">be taken aback</span></div>'
                '<ol><li class="sense"><span class="def">to be shocked</span></li></ol></span></div></div>')
        card = render_entry('aback', BeautifulSoup(page, 'html.parser'), 3)
        self.assertIn('be taken aback', card)
        self.assertIn('to be shocked', card)
        with self.assertRaises(ValueError):  # Nothing at all: still an error.
            render_entry('aback', BeautifulSoup('<div class="entry"><h1 class="headword">aback</h1></div>', 'html.parser'), 3)

    def context(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        data = tomllib.loads((ROOT / 'config.toml').read_text(encoding='utf-8'))
        data['dictionary_cache'] = {'enabled': True, 'path': str(folder / 'c.sqlite3')}
        data['media'] = {'anki_directory': ''}
        data['audio'].update(enabled=False, directory=str(folder / 'Audio'))
        data['language']['source'] = 'en'
        ctx = SourceContext(Config(folder / 'config.toml', data))
        self.addCleanup(ctx.close)
        return ctx

    def test_not_found_is_tried_with_a_space_then_joined(self):
        asked = []

        def lookup(name, word, number, ctx):
            asked.append(word)
            return '<div>found</div>' if word == 'addressbar' else ''
        with patch('app.sources._dictionary_content', side_effect=lookup):
            content = dictionary_content('fastdic', 'address-bar', 1, self.context())
        self.assertIn('found', content)
        self.assertEqual(asked, ['address-bar', 'address bar', 'addressbar'])

    def test_found_as_written_and_failures_are_not_tried_again(self):
        ctx = self.context()
        with patch('app.sources._dictionary_content', return_value='<div>x</div>') as lookup:
            dictionary_content('fastdic', 'well-known', 1, ctx)
        self.assertEqual(lookup.call_count, 1)
        with patch('app.sources._dictionary_content', side_effect=TimeoutError('down')) as lookup, \
                self.assertRaises(TimeoutError):
            dictionary_content('cambridge', 'well-known', 1, ctx)
        self.assertEqual(lookup.call_count, 1)


if __name__ == '__main__':
    unittest.main()
