"""Cambridge pages that are not a word's usual entry: an idiom, a phrase and a phrasal verb."""
import unittest
from unittest.mock import Mock

from bs4 import BeautifulSoup
import requests

from app.cambridge_card import render_cambridge
from app.sources import cambridge_page

URL = 'https://dictionary.cambridge.org/dictionary/english/'
SELECTOR = '.entry-body, .pr.idiom-block'


def _definition(text, example):
    return (f'<div class="def-block ddef_block"><div class="ddef_h"><span class="def-info ddef-info"></span>'
            f'<div class="def ddef_d db">{text}: </div></div>'
            f'<div class="def-body ddef_b"><div class="examp dexamp"><span class="eg deg">{example}</span></div></div></div>')


IDIOM = ('<div class="pr idiom-block"><div class="cid" id="cald4-1"></div><div class="idiom-block">'
         '<div class="di-title"><h2 class="headword"><b>be on <span class="obj">your</span> uppers</b></h2></div>'
         '<span class="di-info"><span class="pos dpos">idiom</span><span class="lab dlab"><span class="usage">informal</span></span></span>'
         '<span class="idiom-body didiom-body"><div class="pr dsense dsense-noh"><div class="sense-body dsense_b">'
         + _definition('to be very poor', 'They are on their uppers.') + '</div></div></span></div></div>')
PHRASE = ('<div class="pr idiom-block"><div class="cid" id="cald4-1"></div><div class="idiom-block">'
          '<div class="di-title"><h2 class="headword"><b>Yours faithfully</b></h2></div>'
          '<span class="di-info"><span class="pos dpos">phrase</span></span>'
          '<span class="phrase-di-body dphrase-di-body">' + _definition('used at the end of a formal letter', 'Yours faithfully, Ann')
          + '</span></div></div>')
PHRASAL = ('<div class="entry-body"><div class="entry-body__el"><div class="pr relativDiv"><div class="cid" id="cald4-1"></div>'
           '<div class="pv-block"><div class="di-title"><h2 class="headword"><b>shrug <span class="obj">something</span> off</b></h2></div>'
           '<span class="di-info"><div class="pos-header dpos-h"><span class="pos dpos">phrasal verb</span> with '
           '<span class="hw dhw">shrug</span></div></span><span class="pv-body dpv-body"><div class="pr dsense">'
           '<div class="sense-body dsense_b">' + _definition('to not let something upset you', 'She shrugged off the criticism.')
           + '</div></div></span></div></div></div></div>')


class CambridgePageTests(unittest.TestCase):
    def check(self, page, headword, definition, example):
        card = render_cambridge(BeautifulSoup(page, 'html.parser'), 3)
        self.assertIn(f'<span class="dict-hw" dir="ltr">{headword}</span>', card)
        self.assertIn(definition, card)
        self.assertIn(example, card)
        return card

    def test_an_idiom_page_is_a_card(self):
        card = self.check(IDIOM, 'be on your uppers', 'to be very poor', 'They are on their uppers.')
        self.assertIn('informal', card)

    def test_a_phrase_page_is_a_card(self):
        self.check(PHRASE, 'Yours faithfully', 'used at the end of a formal letter', 'Yours faithfully, Ann')

    def test_a_phrasal_verb_page_shows_the_phrasal_verb_not_its_verb(self):
        self.check(PHRASAL, 'shrug something off', 'to not let something upset you', 'She shrugged off the criticism.')

    def test_a_page_without_meanings_is_still_refused(self):
        with self.assertRaises(ValueError):
            render_cambridge(BeautifulSoup('<div class="entry-body"></div>', 'html.parser'), 3)


class CambridgeDownloadTests(unittest.TestCase):
    def context(self, text='', url=URL + 'shrug-off', redirected=False, error=None):
        ctx = Mock()
        if error is not None:
            ctx.fetch.side_effect = error
        else:
            ctx.fetch.return_value = Mock(text=text, url=url, history=[Mock()] if redirected else [])
        ctx.browse.return_value = BeautifulSoup(PHRASAL, 'html.parser')
        return ctx

    @staticmethod
    def refused(status):
        return requests.HTTPError(response=Mock(status_code=status))

    def test_a_page_is_downloaded_without_the_browser_and_saved(self):
        ctx = self.context(PHRASAL)
        soup = cambridge_page(URL + 'shrug-off', SELECTOR, ctx)
        self.assertIn('shrug something off', render_cambridge(soup, 3))
        ctx.browse.assert_not_called()
        ctx.capture_entry.assert_called_once()

    def test_an_unknown_word_sent_to_the_start_page_is_not_in_cambridge(self):
        ctx = self.context('<html><title>Cambridge Dictionary</title></html>', URL, redirected=True)
        self.assertIsNone(cambridge_page(URL + 'xqzvbrtk', SELECTOR, ctx))
        ctx.browse.assert_not_called()

    def test_a_collocation_page_is_a_card_with_its_phrase_and_examples(self):
        page = ('<html><head><title>abscisic acid collocation | meaning and examples of use</title></head><body>'
                '<div class="pr di superentry"><h2 class="c_hh">meanings of acid</h2>'
                '<div class="dpos-g dpos-h"><div class="dhw-l">acid</div><span class="pos dpos">noun</span>'
                '<div class="dsense"> chemistry <div class="ddef_d"> a liquid substance that can react ... </div></div></div>'
                '<div><span class="deg"> Abscisic acid closes the stomata. </span></div></div></body></html>')
        ctx = self.context(page, URL + 'abscisic-acid')
        soup = cambridge_page(URL + 'abscisic-acid', SELECTOR, ctx)
        ctx.browse.assert_not_called()
        saved = ctx.capture_entry.call_args.args[0]  # The saved page alone makes the same card.
        for card in (render_cambridge(soup, 3), render_cambridge(BeautifulSoup(saved, 'html.parser'), 3)):
            self.assertIn('<span class="dict-hw" dir="ltr">abscisic acid</span>', card)
            self.assertIn('a liquid substance that can react', card)
            self.assertIn('chemistry', card)
            self.assertIn('Abscisic acid closes the stomata.', card)

    def test_an_examples_only_page_is_a_card_with_its_examples(self):
        page = ('<html><head><title>abaxial</title></head><body><div class="cpexamps sandbox-examps">'
                '<h1 class="fs">Examples of <span class="tb">abaxial</span></h1>'
                '<div><span class="dexamp">Stomata were found only on the <em>abaxial</em> side.</span></div></div></body></html>')
        ctx = self.context(page, URL + 'abaxial')
        soup = cambridge_page(URL + 'abaxial', SELECTOR, ctx)
        ctx.browse.assert_not_called()
        saved = ctx.capture_entry.call_args.args[0]
        for card in (render_cambridge(soup, 3), render_cambridge(BeautifulSoup(saved, 'html.parser'), 3)):
            self.assertIn('<span class="dict-hw" dir="ltr">abaxial</span>', card)
            self.assertIn('Stomata were found only on the abaxial side.', card)
            self.assertIn('Not in the Cambridge Dictionary yet', card)

    def test_an_unknown_layout_of_a_cambridge_page_fails_at_once(self):
        page = ('<html><head><title>Something new</title><link rel="canonical" '
                'href="https://dictionary.cambridge.org/dictionary/english/odd"/></head><body></body></html>')
        ctx = self.context(page, URL + 'odd')
        with self.assertRaises(ValueError) as caught:
            cambridge_page(URL + 'odd', SELECTOR, ctx)
        ctx.browse.assert_not_called()
        self.assertIn('layout the program does not know ("Something new")', str(caught.exception))

    def test_a_refused_download_or_an_unusual_page_uses_the_browser(self):
        for ctx in (self.context(error=self.refused(403)), self.context(error=requests.ConnectionError()),
                    self.context('<html><body>Checking your browser</body></html>')):
            self.assertIsNotNone(cambridge_page(URL + 'shrug-off', SELECTOR, ctx))
            ctx.browse.assert_called_once_with(URL + 'shrug-off', SELECTOR)

    def test_too_many_requests_is_not_retried_in_the_browser(self):
        ctx = self.context(error=self.refused(429))
        with self.assertRaises(requests.HTTPError):
            cambridge_page(URL + 'shrug-off', SELECTOR, ctx)
        ctx.browse.assert_not_called()



class TimeoutMessageTests(unittest.TestCase):
    def test_the_log_says_which_kind_of_wait_failed(self):
        from app.console_report import concise
        self.assertIn('no meaning appeared', concise('Locator.wait_for: Timeout 40000ms exceeded.\nCall log: waiting for locator(".entry-body")'))
        self.assertIn('did not load', concise('Page.goto: Timeout 40000ms exceeded.'))
        self.assertIn('did not answer', concise("HTTPSConnectionPool(host='x'): Read timed out. (read timeout=40)"))
        self.assertEqual(concise('Source time limit exceeded; moving on'), 'Source time limit exceeded; skipped')

    def test_a_cambridge_page_the_browser_cannot_read_says_why(self):
        ctx = Mock(timeout=40)
        ctx.fetch.return_value = Mock(text='<html><title>Odd page</title><body></body></html>', url=URL + 'odd', history=[])
        ctx.browse.side_effect = Exception('Locator.wait_for: Timeout 40000ms exceeded.')
        with self.assertRaises(ValueError) as caught:
            cambridge_page(URL + 'odd', SELECTOR, ctx)
        self.assertIn('layout the program does not know ("Odd page")', str(caught.exception))
        self.assertIn('waited 40 s', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
