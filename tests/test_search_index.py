"""Full-text search on the Dictionary page: inside entries, phrases with other word forms, Persian -> headword."""
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from app import search_index
from app.dictionary_cache import DictionaryCache
from app.search_index import MARK_END, MARK_START

ROOT = Path(__file__).resolve().parents[1]
HUS = (ROOT / 'tests' / 'fixtures' / 'lexin_hus_entry.html').read_text(encoding='utf-8')


def lexin(head, meaning, forms=(), rows=()):
    """A saved Lexin entry: the headword with its translation, its inflection table and labelled rows."""
    def pair(label, nb, en):
        return (f'<li><dl><dt><span class="reg-text nor-text-new">{label}</span></dt><dd lang="nb">{nb}</dd></dl></li>'
                f'<li><dl><dt>Engelsk</dt><dd lang="en">{en}</dd></dl></li>')
    cells = ''.join(f'<td><div><span>{f}</span></div></td>' for f in forms)
    return (f'<div class="gt-container lexin-container"><ul class="search-table">'
            f'<li><dl><dt><span class="nor-text-new">oppslagsord</span></dt><dd lang="nb"><span class="grunnform">'
            f'<span class="highlight">{head}</span></span></dd></dl></li>'
            f'<li><dl><dt>Engelsk</dt><dd lang="en">{meaning}</dd></dl></li>'
            f'<li><div class="ordbank-table desktop"><table><tr>{cells}</tr></table></div></li>'
            + ''.join(pair(*row) for row in rows) + '</ul></div>')


def card(head, groups, phrases=()):
    """A saved card in the dictionary card design (Fastdic, Oxford): groups of [(meaning, [(en, fa)])]."""
    body = ''.join('<div class="dict-group">' + ''.join(
        f'<div class="dict-sense"><div class="dict-def">{meaning}</div>' + ''.join(
            f'<div class="dict-ex"><div class="dict-ex-en">{en}</div><div class="dict-ex-fa">{fa}</div></div>'
            for en, fa in examples) + '</div>' for meaning, examples in group) + '</div>' for group in groups)
    body += ''.join(f'<div class="dict-phrase"><div class="dict-phrase-en">{en}</div>'
                    f'<div class="dict-phrase-fa">{fa}</div></div>' for en, fa in phrases)
    return (f'<div class="gt-container source-container" dir="rtl"><div class="dict-v2">'
            f'<div class="dict-hw">{head}</div>{body}</div></div>')


BOOK = card('book', [[('کتاب', [('a book of poetry', 'كتاب شعر')]), ('دفتر', [])], [('رزرو کردن', [])]],
            [('by the book', 'طبق قانون')])
KOMME = lexin('komme', 'come', ['å komme', 'kommer', 'kom', 'har kommet'],
              [('uttrykk', 'kom igjen!', 'come on!'), ('eksempel', 'han kom hjem sent', 'he came home late')])


def docs(raw='<ul>raw</ul>'):
    return [{'url': 'https://lexin', 'html': raw, 'assets': {}}]


def plain(text):
    return text.replace(MARK_START, '').replace(MARK_END, '')


class TextTests(unittest.TestCase):
    def test_persian_spellings_are_one(self):
        self.assertEqual(search_index.normalize('كتابي'), 'کتابی')
        self.assertEqual(search_index.normalize('می‌روم'), 'می روم')  # Half-space as a space.
        self.assertEqual(search_index.normalize('کِتابُ'), 'کتاب')  # Short vowels dropped.
        self.assertEqual(search_index.normalize('خانهٔ'), 'خانه')
        self.assertTrue(search_index.has_persian('کتاب'))
        self.assertFalse(search_index.has_persian('bok'))

    def test_lexin_rows(self):
        rows = search_index.lexin_rows(HUS)
        self.assertEqual(rows[0], ('main', 'hus', 'house, building'))
        self.assertIn(('phrase', 'sykehus', 'hospital'), rows)
        self.assertIn(('meaning', 'en bygning hvor mennesker bor, oppholder seg eller oppbevarer ting',
                       'a building in which people live or store things'), rows)
        self.assertFalse([row for row in rows if 'substantiv' in row[1]])  # Word class is not indexed.

    def test_card_rows(self):
        rows = search_index.card_rows(BOOK)
        self.assertEqual(rows[0], ('main', 'book', 'کتاب'))
        self.assertIn(('meaning', '', 'دفتر'), rows)
        self.assertIn(('main', 'book', 'رزرو کردن'), rows)  # First meaning of another part of speech.
        self.assertIn(('example', 'a book of poetry', 'کتاب شعر'), rows)
        self.assertIn(('phrase', 'by the book', 'طبق قانون'), rows)

    def test_cambridge_and_oxford_idioms_lists_and_other_dictionaries(self):
        cambridge = ('<div class="dict-v2 dict-cam2"><div class="dict-hw">book</div><div class="dict-group pos-noun">'
                     '<div class="dict-sense"><div class="dict-def"><b class="dict-cam-phrase">books</b> financial records</div></div>'
                     '<div class="dict-sense"><div class="dict-def">a written text</div></div></div>'
                     '<div class="dict-extra dict-part-idioms"><div class="dict-chips"><span class="dict-chip dict-syn">by the book</span></div></div>'
                     '<div class="dict-extra dict-part-cacd"><div class="dict-sense"><div class="dict-def">pages bound together</div></div></div></div>')
        rows = search_index.card_rows(cambridge)
        self.assertEqual(rows[0], ('phrase', 'books', 'financial records'))
        self.assertIn(('main', 'book', 'a written text'), rows)  # The first meaning that is not a phrase.
        self.assertIn(('phrase', 'by the book', ''), rows)
        self.assertIn(('meaning', '', 'pages bound together'), rows)
        oxford = ('<div class="dict-v2 dict-ox2 dict-oxford dict-group"><div class="dict-head"><span class="dict-hw">run</span></div>'
                  '<div class="dict-sense"><div class="dict-def">to move fast</div></div>'
                  '<div class="dict-extra dict-part-idioms"><div class="dict-sense"><b class="dict-cam-phrase">run wild</b>'
                  '<div class="dict-def">to grow freely</div></div></div></div>')
        self.assertEqual(search_index.card_rows(oxford), [('main', 'run', 'to move fast'), ('phrase', 'run wild', 'to grow freely')])

    def test_older_card_design_pairs_examples_with_their_translation(self):
        old = ('<div class="source-content"><div class="definition-group"><div class="part-of-speech">noun A1</div>'
               '<p>کتاب</p><div class="example">a book of poetry</div><div class="example translation">کتاب شعر</div></div>'
               '<div class="definition-group"><div class="part-of-speech">noun</div><p>دفتر</p></div>'
               '<div class="definition-group"><div class="part-of-speech">verb</div><p>رزرو کردن</p></div></div>')
        self.assertEqual(search_index.card_rows(old, 'book'), [
            ('main', 'book', 'کتاب'), ('example', 'a book of poetry', 'کتاب شعر'),
            ('meaning', '', 'دفتر'), ('main', 'book', 'رزرو کردن')])


class IndexTests(unittest.TestCase):
    def setUp(self):
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.path = Path(self.temp.name) / 'dictionaries.sqlite3'
        self.cache = DictionaryCache(self.path)
        self.cache.put('k-hus', 'lexin', 'hus', '<div class="gt-container lexin-container">' + HUS + '</div>', '',
                       docs(), [])
        self.cache.put('k-book', 'fastdic', 'book', BOOK, '', [], [])

    def tearDown(self):
        self.temp.cleanup()

    def build(self, path=None):
        return search_index.build(path or self.path, log=lambda text: None, backup=False)

    def find(self, query, paths=None):
        found = search_index.search(paths or [self.path], query)
        return {section['id']: section['rows'] for section in found['sections']}

    def test_saved_data_is_untouched_and_drop_removes_everything(self):
        with closing(sqlite3.connect(self.path)) as db:
            before = [db.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in ('results', 'entries', 'entry_forms')]
        self.assertEqual(self.build(), 2)  # The Fastdic result and the hus entry; the Lexin result is a list.
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual([db.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall()
                              for t in ('results', 'entries', 'entry_forms')], before)
            search_index.drop(db)
            names = {n for n, in db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'search%'")}
        self.assertEqual(names, set())

    def test_search_inside_entries(self):
        self.build()
        hit = self.find('sykehus')['phrase'][0]
        self.assertEqual((hit['head'], plain(hit['text']), hit['meaning'], hit['source'], hit['language']),
                         ('hus', 'sykehus', 'hospital', 'lexin', 'en'))
        self.assertIn(MARK_START + 'sykehus' + MARK_END, hit['text'])
        self.assertEqual(self.find('hus')['head'][0]['head'], 'hus')
        self.assertEqual(plain(self.find('gikk meg hus')['phrase'][0]['text']),
                         'det gikk meg hus forbi (det la jeg ikke merke til)')
        self.assertEqual(self.find('hospital')['phrase'][0]['head'], 'hus')

    def test_persian_finds_the_headword_main_meaning_first(self):
        self.build()
        found = self.find('كتاب')  # Arabic kaf: the same word.
        self.assertEqual(found['main'][0]['head'], 'book')
        self.assertEqual(plain(found['main'][0]['meaning']), 'کتاب')
        self.assertEqual(plain(found['example'][0]['meaning']), 'کتاب شعر')
        self.assertEqual(self.find('طبق قانون')['phrase'][0]['text'], 'by the book')

    def test_exact_meanings_first_and_only_the_chosen_dictionaries(self):
        self.cache.put('k-volume', 'fastdic', 'volume', card('volume', [[('جلد کتاب، کتاب قطور', [])]]), '', [], [])
        self.cache.put('k-novel', 'fastdic', 'novel', card('novel', [[('رمان، کتاب', [])]]), '', [], [])
        self.cache.put('k-bok', 'lexin', 'bok', lexin('bok', 'book'), '', docs(), [])
        self.build()
        self.assertEqual([r['head'] for r in self.find('کتاب')['main']], ['book', 'novel', 'volume'])
        self.assertEqual([(r['head'], r['closeness']) for r in self.find('book')['main']], [('bok', 0)])
        only = search_index.search([self.path], 'book', sources=[('lexin', 'en')])['sections']
        self.assertEqual({r['source'] for s in only for r in s['rows']}, {'lexin'})
        self.assertEqual(search_index.search([self.path], 'book', sources=[('lexin', 'fa')])['sections'], [])
        self.assertEqual({r['source'] for s in search_index.search([self.path], 'کتاب', sources=[('fastdic', None)])['sections']
                          for r in s['rows']}, {'fastdic'})

    def test_a_phrase_with_other_forms_of_its_words(self):
        self.cache.put('k-komme', 'lexin', 'komme', KOMME, '', docs(), [])
        self.build()
        hit = self.find('komme igjen')['phrase'][0]
        self.assertEqual((hit['head'], plain(hit['text']), hit['match']), ('komme', 'kom igjen!', 'form'))
        self.assertEqual(self.find('kom igjen')['phrase'][0]['match'], 'exact')
        self.assertEqual(plain(self.find('kom sent')['example'][0]['text']), 'han kom hjem sent')  # Words apart.

    def test_new_and_changed_results_are_indexed_when_saved(self):
        self.build()
        self.cache.put('k-komme', 'lexin', 'komme', KOMME, '', docs(), [])
        self.cache.put('k-book', 'fastdic', 'book', card('book', [[('کتابچه', [])]]), '', [], [])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(search_index.queued(db), 0)
        self.assertEqual(self.find('kom igjen')['phrase'][0]['head'], 'komme')
        self.assertNotIn('example', self.find('شعر'))  # The old card's rows are gone.
        self.cache.delete_keys(['k-komme'])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertGreater(search_index.queued(db), 0)  # Deleting is left to the indexer ...
            search_index.update(db)
        self.assertEqual(self.find('kom igjen'), {})  # ... and then it is gone.

    def test_every_database_once_and_cards_from_each(self):
        self.build()
        copy = Path(self.temp.name) / 'Template.sqlite3'
        shutil.copy(self.path, copy)
        paths = search_index.databases(self.path)
        self.assertEqual(paths, [self.path.resolve(), copy.resolve()])
        rows = self.find('sykehus', paths)['phrase']
        self.assertEqual([r['db'] for r in rows], ['dictionaries'])  # The same row in the copy is shown once.
        shown = search_index.card(copy, rows[0]['ref'])
        self.assertEqual((shown['word'], shown['source'], shown['translation']), ('hus', 'lexin', 'english'))
        self.assertIn('hospital', shown['html'])
        self.assertEqual(search_index.card(copy, self.find('book')['head'][0]['ref'])['word'], 'book')

    def test_backup_is_made_once_and_left_out_of_the_search(self):
        self.assertEqual(search_index.build(self.path, log=lambda text: None), 2)
        backup = search_index.backup_path(self.path)
        self.assertTrue(backup.is_file())
        with closing(sqlite3.connect(backup)) as db:
            self.assertFalse(search_index.has_index(db))  # A copy as it was before.
        self.assertEqual(search_index.databases(self.path), [self.path.resolve()])
        self.assertIsNone(search_index.back_up(self.path))

    def test_an_index_from_version_1_indexes_only_cambridge_and_oxford_again(self):
        self.cache.put('k-ox', 'oxford', 'run', '<div class="dict-v2"><div class="dict-hw">run</div></div>', '', [], [])
        self.build()
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("UPDATE search_info SET value = '1' WHERE name = 'version'")
            docs_before = db.execute('SELECT COUNT(*) FROM search_docs').fetchone()[0]
            self.assertTrue(search_index.upgrade(db))
            self.assertEqual([r for r, in db.execute('SELECT ref FROM search_queue')], ['r:k-ox'])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM search_docs').fetchone()[0], docs_before)  # Nothing wiped.
            self.assertFalse(search_index.upgrade(db))  # Current now: nothing more.
            with db:
                db.execute("UPDATE search_info SET value = '0' WHERE name = 'version'")
            search_index.upgrade(db)  # An unknown version: everything again.
            self.assertEqual(search_index.queued(db), 3)

    def test_status_and_a_database_without_index(self):
        self.assertEqual(self.find('hus'), {})
        self.assertEqual(search_index.status([self.path]), [{'db': 'dictionaries', 'ready': False, 'queued': 0}])
        with closing(sqlite3.connect(self.path)) as db:
            search_index.create(db)
        self.assertEqual(search_index.status([self.path]), [{'db': 'dictionaries', 'ready': True, 'queued': 2}])


if __name__ == '__main__':
    unittest.main()
