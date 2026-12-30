"""Settings GUI: config.toml round trips and the local server's safety checks."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import tomllib
import unittest
from unittest.mock import patch
from urllib.parse import quote

from app.app_config import ConfigError
from app.gui import config_doc, i18n
from app.gui.server import LOOK, create_server

ROOT = Path(__file__).resolve().parents[1]


class ConfigDocTests(unittest.TestCase):
    def setUp(self):
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.path = Path(self.temp.name) / 'config.toml'
        self.text = (ROOT / 'config.toml').read_bytes().decode('utf-8')
        self.path.write_bytes(self.text.encode('utf-8'))

    def tearDown(self):
        self.temp.cleanup()

    def test_describe_covers_every_setting_with_types_choices_and_comments(self):
        schema = config_doc.describe(self.path)
        fields = {'.'.join(f['path']): f for tab in schema['tabs'] for g in tab['groups'] for f in g['fields']}
        data = tomllib.loads(self.text)

        def leaves(node, prefix=()):
            for key, value in node.items():
                if isinstance(value, dict):
                    yield from leaves(value, prefix + (key,))
                else:
                    yield '.'.join(prefix + (key,))
        self.assertEqual(set(fields), {k for k in leaves(data) if not k.startswith('anki.saved_decks.')})
        self.assertEqual(fields['sources.lexin.enabled']['type'], 'bool')
        self.assertEqual(fields['sources.lexin.variant']['mode'], 'select')
        self.assertEqual(fields['output.formats']['mode'], 'ordered')
        self.assertEqual(fields['input.file']['mode'], 'file')
        self.assertIn('bokmal, nynorsk or both', fields['sources.lexin.variant']['help'])
        self.assertEqual(schema['sources_order'][0], 'lexin')
        self.assertEqual(schema['version'], config_doc.version(self.text))

    def test_edits_keep_comments_and_untouched_lines(self):
        changed = config_doc.apply_changes(self.text, [
            {'path': ['sources', 'lexin', 'entries'], 'value': 3},
            {'path': ['output', 'formats'], 'value': ['html', 'apkg']},
            {'path': ['runtime', 'word_delay_seconds'], 'value': 2},
        ])
        old, new = self.text.splitlines(), changed.splitlines()
        self.assertEqual(len(old), len(new))
        differing = [(a, b) for a, b in zip(old, new) if a != b]
        self.assertEqual(len(differing), 3)
        for before, after in differing:
            self.assertEqual(before.partition('#')[2], after.partition('#')[2])  # Same comment.
        data = tomllib.loads(changed)
        self.assertEqual(data['sources']['lexin']['entries'], 3)
        self.assertEqual(data['output']['formats'], ['html', 'apkg'])
        self.assertEqual(data['runtime']['word_delay_seconds'], 2.0)

    def test_reordering_dictionaries_keeps_section_comments_in_place(self):
        order = config_doc.describe(self.path)['sources_order']
        new_order = [order[-1]] + order[:-1]
        changed = config_doc.apply_changes(self.text, [], new_order)
        self.assertEqual(list(tomllib.loads(changed)['sources']), new_order)
        # The comment block introducing card types still follows the dictionaries.
        cards_header = changed.index('# 04. CARD TYPES')
        self.assertGreater(cards_header, changed.index('[sources.' + order[-2] + ']'))
        self.assertLess(cards_header, changed.index('[cards.normal]'))
        self.assertEqual(self.text.count('#'), changed.count('#'))
        self.assertNotIn('\n\n\n', changed.replace('\r', ''))

    def test_sheet_and_column_accept_a_name_or_a_number(self):
        fields = {'.'.join(f['path']): f for tab in config_doc.describe(self.path)['tabs']
                  for g in tab['groups'] for f in g['fields']}
        self.assertEqual(fields['input.sheet']['type'], 'name_or_index')
        self.assertEqual(fields['input.word_column']['type'], 'name_or_index')
        named = config_doc.apply_changes(self.text, [{'path': ['input', 'sheet'], 'value': 'FINAL'},
                                                     {'path': ['input', 'word_column'], 'value': 'Word'}])
        self.assertEqual(tomllib.loads(named)['input']['sheet'], 'FINAL')
        self.assertEqual(tomllib.loads(named)['input']['word_column'], 'Word')
        back = config_doc.apply_changes(named, [{'path': ['input', 'sheet'], 'value': '2'}])
        self.assertEqual(tomllib.loads(back)['input']['sheet'], 2)  # Digits are a position, not a sheet named "2".
        self.assertIn('# First worksheet, or its name', named)
        with self.assertRaises(config_doc.EditError):
            config_doc.apply_changes(self.text, [{'path': ['input', 'sheet'], 'value': '  '}])

    def test_wrong_types_unknown_keys_and_bad_order_are_refused(self):
        bad = [
            [{'path': ['sources', 'lexin', 'enabled'], 'value': 'yes'}],
            [{'path': ['anki', 'deck_id'], 'value': 1.5}],
            [{'path': ['output', 'formats'], 'value': 'html'}],
            [{'path': ['nothing', 'here'], 'value': 1}],
            [{'path': ['sources', 'lexin'], 'value': 1}],
        ]
        for changes in bad:
            with self.subTest(changes=changes), self.assertRaises(config_doc.EditError):
                config_doc.apply_changes(self.text, changes)
        with self.assertRaises(config_doc.EditError):
            config_doc.apply_changes(self.text, [], ['lexin'])

    def test_saved_decks_are_created_replaced_and_validated(self):
        decks = [['My Vocabulary', 2059400451], ['Grammar: verbs', 2059400452]]
        base = config_doc.apply_changes(self.text, [{'path': ['anki', 'saved_decks'], 'decks': []}])
        changed = config_doc.apply_changes(base, [{'path': ['anki', 'saved_decks'], 'decks': decks}])
        self.assertEqual(tomllib.loads(changed)['anki']['saved_decks'],
                         {'My Vocabulary': 2059400451, 'Grammar: verbs': 2059400452})
        # The next section's heading comments stay after the list.
        self.assertLess(changed.index('Grammar: verbs'), changed.index('# 07. APPEARANCE'))
        self.path.write_bytes(changed.encode('utf-8'))
        self.assertEqual(config_doc.describe(self.path)['decks'], decks)
        replaced = config_doc.apply_changes(changed, [{'path': ['anki', 'saved_decks'], 'decks': [['Only', 5]]}])
        self.assertEqual(tomllib.loads(replaced)['anki']['saved_decks'], {'Only': 5})
        self.assertEqual(replaced.count('# 07. APPEARANCE'), 1)
        for bad in ([['A', 1], ['B', 1]], [['A', 1], ['A', 2]], [['', 1]], [['A', 0]], [['A', '1']], 'A'):
            with self.subTest(decks=bad), self.assertRaises(config_doc.EditError):
                config_doc.apply_changes(self.text, [{'path': ['anki', 'saved_decks'], 'decks': bad}])

    def test_main_accepts_saved_decks_and_rejects_shared_ids(self):
        from app.app_config import load_config
        text = config_doc.apply_changes(self.text, [{'path': ['anki', 'saved_decks'], 'decks': [['A', 7], ['B', 8]]}])
        self.path.write_bytes(text.encode('utf-8'))
        self.assertEqual(load_config(self.path, check_files=False).data['anki']['saved_decks'], {'A': 7, 'B': 8})
        self.path.write_bytes(text.replace('"B" = 8', '"B" = 7').encode('utf-8'))
        with self.assertRaises(ConfigError):
            load_config(self.path, check_files=False)

    def test_save_validates_with_main_rules_and_detects_outside_edits(self):
        version = config_doc.version(self.text)
        with self.assertRaises(ConfigError):
            config_doc.save(self.path, [{'path': ['input', 'order'], 'value': 'sideways'}], None, version)
        self.assertEqual(self.path.read_bytes().decode('utf-8'), self.text)
        other = 'excel' if tomllib.loads(self.text)['input'].get('order', 'excel') == 'random' else 'random'
        new_version, warning = config_doc.save(
            self.path, [{'path': ['input', 'order'], 'value': other}], None, version)
        self.assertIn('Input file not found', warning)  # Saved; the workbook is not in the temp folder.
        self.assertEqual(tomllib.loads(self.path.read_text(encoding='utf-8'))['input']['order'], other)
        with self.assertRaises(config_doc.ConflictError):
            config_doc.save(self.path, [{'path': ['input', 'max_words'], 'value': 7}], None, version)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), ['config.toml'])
        self.assertNotEqual(new_version, version)


class ServerTests(unittest.TestCase):
    def setUp(self):
        (ROOT / 'Output').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'Output')
        self.path = Path(self.temp.name) / 'config.toml'
        self.path.write_bytes((ROOT / 'config.toml').read_bytes())
        self.server, self.app = create_server(self.path, ROOT / 'main.py')
        self.app.look_file = Path(self.temp.name) / 'Cache' / 'gui.json'
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def request(self, method, url, body=None, token=True, host=None, origin=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'Host': host or f'127.0.0.1:{self.port}', 'Content-Type': 'application/json'}
        if token:
            headers['X-GUI-Token'] = self.app.token
        if origin:
            headers['Origin'] = origin
        connection.request(method, url, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, data

    def test_the_look_is_kept_for_the_next_start(self):
        self.assertNotIn(b'data-saved', self.request('GET', '/')[1])
        self.assertEqual(self.request('POST', '/api/look', {'theme': 'classic'})[0], 200)
        self.assertEqual(self.request('POST', '/api/look', {'mode': 'dark', 'lang': 'fa'})[0], 200)
        server, app = create_server(self.path, ROOT / 'main.py')  # A new start: another port, another token.
        server.server_close()
        app.look_file = self.app.look_file
        self.assertEqual(app.look(), {'theme': 'classic', 'mode': 'dark', 'lang': 'fa'})
        self.assertIn(b'<html data-saved-theme="classic" data-saved-mode="dark" data-saved-lang="fa" ',
                      self.request('GET', '/')[1])

    def test_every_theme_has_a_name_a_style_and_an_icon(self):
        script = (ROOT / 'app/gui/static/theme.js').read_text(encoding='utf-8')
        page = self.request('GET', '/')[1].decode('utf-8')
        self.assertLess(page.index('app.css'), page.index('rail.css'))  # The layout, before the themes that use it.
        self.assertLess(page.index('rail.css'), page.index('calm.css'))
        self.assertEqual(self.request('GET', '/static/rail.css', token=False)[0], 200)
        for theme in LOOK['theme'].split('|'):
            self.assertIn(f"'{theme}'", script.split('const THEMES = ')[1].split(';')[0])
            self.assertRegex(script, rf'(?m)^    {theme}: ')
            for language in ('en', 'fa'):
                self.assertIn('look.theme.' + theme, i18n.strings(language))
            if theme != 'classic':  # app.css, the base, is the classic theme.
                self.assertIn(f'/static/{theme}.css', page)
                status, css = self.request('GET', f'/static/{theme}.css', token=False)
                self.assertEqual(status, 200)
                self.assertIn(f'data-theme="{theme}"'.encode(), css)

    def test_quick_look_changes_are_all_kept(self):
        wanted = {'theme': 'classic', 'mode': 'light', 'log': 'open', 'lang': 'fa'}
        for _ in range(10):
            self.app.save_look({'theme': 'calm', 'mode': 'dark', 'log': 'closed', 'lang': 'en'})
            threads = [threading.Thread(target=self.app.save_look, args=({key: value},)) for key, value in wanted.items()]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(self.app.look(), wanted)

    def test_the_look_takes_known_values_only(self):
        for body in ({'theme': '"><script>'}, {'other': 'x'}, {'mode': 'dark\n'}):
            self.assertEqual(self.request('POST', '/api/look', body)[0], 400)
        self.assertEqual(self.request('POST', '/api/look', {'theme': 'calm'}, token=False)[0], 403)
        self.app.look_file.parent.mkdir(exist_ok=True)
        self.app.look_file.write_text('{"theme": "<b>", "mode": "light"}', encoding='utf-8')
        self.assertEqual(self.app.look(), {'mode': 'light'})

    def test_persian_font_is_served_from_the_fonts_folder_only(self):
        status, data = self.request('GET', '/fonts/Vazirmatn.ttf', token=False)
        self.assertEqual(status, 200)
        self.assertEqual(data[:4], (ROOT / 'fonts' / '_Vazirmatn.ttf').read_bytes()[:4])
        self.assertEqual(self.request('GET', '/fonts/../config.toml', token=False)[0], 404)
        self.assertEqual(self.request('GET', '/fonts/Vazir%20Bold.ttf', token=False)[0], 404)

    def test_page_is_public_but_api_needs_token_local_host_and_same_origin(self):
        status, page = self.request('GET', '/', token=False)
        self.assertEqual(status, 200)
        self.assertIn(b'app.js', page)
        self.assertEqual(self.request('GET', '/api/state', token=False)[0], 403)
        self.assertEqual(self.request('GET', '/', host='evil.example:80')[0], 403)
        self.assertEqual(self.request('POST', '/api/run', {'kind': 'check'}, origin='http://evil.example')[0], 403)
        self.assertEqual(self.request('GET', '/static/../config_doc.py')[0], 404)
        self.assertIsNone(self.app.job)

    def test_state_and_save_round_trip(self):
        status, data = self.request('GET', '/api/state')
        self.assertEqual(status, 200)
        state = json.loads(data)
        self.assertEqual(state['strings']['action.run'], 'Run')
        self.assertIn('lexin', state['cache_sources'])
        body = {'changes': [{'path': ['runtime', 'headless'], 'value': False}],
                'sources_order': None, 'version': state['schema']['version']}
        status, data = self.request('POST', '/api/save', body)
        self.assertEqual(status, 200, data)
        self.assertFalse(tomllib.loads(self.path.read_text(encoding='utf-8'))['runtime']['headless'])
        self.assertEqual(self.request('POST', '/api/save', body)[0], 409)  # Old version: conflict.
        status, data = self.request('GET', '/api/files?check=' + 'config.toml')
        self.assertEqual((status, json.loads(data)['exists']), (200, True))
        status, data = self.request('GET', '/api/files?check=' + 'missing%20book.xlsx')
        self.assertFalse(json.loads(data)['exists'])
        self.assertEqual(self.request('POST', '/api/browse', {'kind': 'anything'})[0], 400)
        self.assertEqual(self.request('POST', '/api/run', {'kind': 'format_disk'})[0], 400)
        self.assertEqual(self.request('POST', '/api/run', {'kind': 'clear_cache', 'source': '../x'})[0], 400)


class DatabaseEndpointTests(ServerTests):
    def test_database_tab_reads_the_configured_cache_and_waits_for_runs(self):
        from unittest.mock import Mock
        from app.dictionary_cache import DictionaryCache
        self.assertFalse(json.loads(self.request('GET', '/api/db/stats')[1])['exists'])
        store = DictionaryCache(self.path.parent / 'Cache' / 'dictionaries.sqlite3')
        store.put('k1', 'lexin', 'hus', '<p>house</p>', '', [], [])
        store.put('k2', 'lexin', 'xqz', '', '', [], [])
        stats = json.loads(self.request('GET', '/api/db/stats')[1])
        self.assertEqual((stats['results'], stats['not_found']), (2, 1))
        found = json.loads(self.request('GET', '/api/db/search?q=hu&status=found')[1])
        self.assertEqual([r['word'] for r in found['rows']], ['hus'])
        self.assertEqual(self.request('GET', '/api/db/search?status=bogus')[0], 400)
        self.assertEqual(json.loads(self.request('GET', '/api/db/entry?key=k1')[1])['content'], '<p>house</p>')
        self.assertEqual(json.loads(self.request('GET', '/api/db/forms?q=hus')[1])['key'], 'hus')
        self.assertEqual(self.request('GET', '/api/db/entry?key=nope')[0], 404)
        self.app.job = Mock(running=True)
        self.assertEqual(self.request('POST', '/api/db/delete', {'keys': ['k1']})[0], 409)
        self.app.job = None
        self.assertEqual(json.loads(self.request('POST', '/api/db/delete', {'keys': ['k1']})[1])['removed'], 1)
        store.put('k3', 'oxford', 'bil', '<p>car</p>', '', [], [])
        self.assertEqual(self.request('POST', '/api/db/delete_matching', {'status': 'bogus'})[0], 400)
        self.assertEqual(json.loads(self.request('POST', '/api/db/delete_matching',
                                                 {'q': 'bi', 'source': 'oxford'})[1])['removed'], 1)
        self.assertEqual(json.loads(self.request('POST', '/api/db/forget_not_found', {})[1])['removed'], 1)
        self.assertEqual(self.request('POST', '/api/db/compact', {})[0], 200)
        self.assertEqual(self.request('POST', '/api/run', {'kind': 'refresh_word', 'word': ' '})[0], 400)


class DownloadEndpointTests(ServerTests):
    def test_downloads_need_the_token_and_name_their_file(self):
        from unittest.mock import Mock
        from app.dictionary_cache import DictionaryCache
        self.assertEqual(self.request('POST', '/api/settings/export', {}, token=False)[0], 403)
        status, data = self.request('POST', '/api/settings/export', {})
        self.assertEqual((status, data), (200, self.path.read_bytes()))
        status, data = self.request('POST', '/api/template', {})
        self.assertEqual((status, data[:2]), (200, b'PK'))  # An .xlsx file.
        DictionaryCache(self.path.parent / 'Cache' / 'dictionaries.sqlite3').put('k1', 'lexin', 'hus', '<p>house</p>', '', [], [])
        status, data = self.request('POST', '/api/db/export', {'scope': 'all', 'format': 'csv'})
        self.assertEqual(status, 200)
        self.assertIn('hus', data.decode('utf-8-sig'))
        self.assertEqual(self.request('POST', '/api/db/export', {'scope': 'all', 'format': 'exe'})[0], 400)
        self.app.job = Mock(running=True)
        self.assertEqual(self.request('POST', '/api/settings/import', {'text': self.path.read_text(encoding='utf-8')})[0], 409)
        self.assertEqual(self.request('POST', '/api/db/choose', {'create': True})[0], 409)
        self.app.job = None
        self.assertEqual(self.request('POST', '/api/settings/import', {'text': 'broken = ['})[0], 400)


class MediaEndpointTests(ServerTests):
    def test_media_serves_only_sound_and_image_files_from_their_folders(self):
        import tomllib as toml
        settings = toml.loads(self.path.read_text(encoding='utf-8'))
        from app.app_config import database_audio_dir
        audio = database_audio_dir(self.path.parent / settings['audio']['directory'],
                                   settings['dictionary_cache']['path'])
        audio.mkdir(parents=True, exist_ok=True)
        (audio / 'lexin_no_gå_1.mp3').write_bytes(b'ID3 sound')
        (audio / 'notes.svg').write_bytes(b'<svg/>')
        status, data = self.request('GET', '/media/lexin_no_g%C3%A5_1.mp3', token=False)
        self.assertEqual((status, data), (200, b'ID3 sound'))
        for bad in ('/media/notes.svg', '/media/..%2Fconfig.toml', '/media/missing.mp3', '/media/%2E%2E%5Cx.mp3'):
            with self.subTest(bad=bad):
                self.assertEqual(self.request('GET', bad, token=False)[0], 404)
        self.assertEqual(self.request('GET', '/media/lexin_no_g%C3%A5_1.mp3', host='evil.example:80')[0], 403)


class SearchEndpointTests(ServerTests):
    def test_search_every_database_open_cards_and_their_audio(self):
        import shutil
        from unittest.mock import Mock
        from app import search_index
        from app.app_config import database_audio_dir
        from app.dictionary_cache import DictionaryCache
        settings = tomllib.loads(self.path.read_text(encoding='utf-8'))
        database = self.path.parent / settings['dictionary_cache']['path']
        DictionaryCache(database).put('k1', 'fastdic', 'book', '<div class="dict-v2"><div class="dict-hw">book</div>'
                                      '<div class="dict-group"><div class="dict-sense"><div class="dict-def">کتاب</div>'
                                      '</div></div></div>', '[sound:book.mp3]', [], [])
        template = database.with_name('Template.sqlite3')
        shutil.copy(database, template)
        DictionaryCache(template).put('k2', 'oxford', 'bil', '<div class="source-content"><p>car</p></div>', '', [], [])
        audio = database_audio_dir(self.path.parent / settings['audio']['directory'], template)
        audio.mkdir(parents=True, exist_ok=True)
        (audio / 'book.mp3').write_bytes(b'ID3 book')

        self.app.job = Mock(running=True)
        self.app.index_once()  # No index is created during a run.
        self.assertEqual({s['db']: (s['ready'], s['state']) for s in json.loads(self.request('GET', '/api/search/status')[1])['status']},
                         {database.stem: (False, 'waiting'), 'Template': (False, 'waiting')})
        self.app.job = None
        while self.app.index_once():
            pass
        self.assertTrue(search_index.backup_path(database).is_file())
        found = json.loads(self.request('GET', '/api/search?q=' + quote('کتاب'))[1])
        self.assertTrue(found['persian'])
        rows = found['sections'][0]['rows']
        self.assertEqual([(r['head'], r['db']) for r in rows], [('book', database.stem)])  # Once, not per copy.
        self.assertEqual([r['db'] for r in json.loads(self.request('GET', '/api/search?q=car')[1])['sections'][0]['rows']],
                         ['Template'])
        card = json.loads(self.request('GET', f'/api/search/card?db=Template&ref={quote(rows[0]["ref"])}')[1])
        self.assertEqual((card['word'], card['audio'], card['db']), ('book', 'book.mp3', 'Template'))
        self.assertIn('css', card)
        self.assertEqual(self.request('GET', '/media/book.mp3?db=Template', token=False), (200, b'ID3 book'))
        self.assertEqual(self.request('GET', '/media/book.mp3', token=False)[0], 404)  # Not the open database's.
        self.assertEqual(self.request('GET', '/media/book.mp3?db=..%2FTemplate', token=False)[0], 404)
        self.assertEqual(self.request('GET', f'/api/search/card?db=Other&ref={quote(rows[0]["ref"])}')[0], 400)
        self.assertEqual(self.request('GET', '/api/search?q=x', token=False)[0], 403)
        only = json.loads(self.request('GET', '/api/search?q=car&dbs=' + quote(database.stem))[1])
        self.assertEqual(only['sections'], [])  # car is only in Template.
        self.assertEqual(json.loads(self.request('GET', '/api/search?q=book&dict=oxford')[1])['sections'], [])
        self.assertEqual(len(json.loads(self.request('GET', '/api/search?q=book&dict=fastdic')[1])['sections']), 1)
        self.assertEqual(json.loads(self.request('GET', '/api/search?q=book&dict=lexin%3Apersian')[1])['sections'], [])
        self.assertEqual(self.request('POST', '/api/dictionary/stop', {})[0], 200)
        self.assertTrue(self.app.lookup_cancel.is_set())

        # The picker and the card follow the chosen databases; a database that is not open is only read.
        saved = lambda names: {c['id'] for c in self.app.dictionary_list(names) if c['saved']}
        self.assertEqual(saved(['Template']), {'fastdic', 'oxford'})
        self.assertEqual(saved([database.stem]), {'fastdic'})
        status, body = self.request('POST', '/api/dictionary/choices', {'databases': ['Template']})
        self.assertEqual(status, 200)
        self.assertIn('oxford', {c['id'] for c in json.loads(body)['choices'] if c['saved']})
        with patch('app.gui.tools.lookup_word') as lookup:
            card = self.app.dictionary('bil', 'oxford', ['Template'])
            lookup.assert_not_called()  # The open database is not chosen: nothing is looked up.
        self.assertEqual([(s['name'], s['db'], s['cached']) for s in card['sources']], [('oxford', 'Template', True)])
        self.assertIn('car', card['sources'][0]['html'])
        with patch('app.gui.tools.lookup_word') as lookup:
            book = self.app.dictionary('book', 'all', ['Template'])
        self.assertEqual([(s['name'], s['db']) for s in book['sources']], [('fastdic', 'Template')])
        self.assertEqual((book['audio'], book['audio_db']), ('book.mp3', 'Template'))
        self.assertEqual(self.app.dictionary('book', 'all', [])['sources'], [])
        # One card per dictionary: the newest saved, from any chosen database.
        DictionaryCache(template).put('k1', 'fastdic', 'book', '<div class="dict-v2"><div class="dict-hw">book</div>'
                                      '<div class="dict-def">newer</div></div>', '', [], [])
        import sqlite3
        db = sqlite3.connect(template)  # Saved later (saved_at counts whole seconds).
        with db:
            db.execute("UPDATE results SET saved_at = '2999-01-01 00:00:00' WHERE key = 'k1'")
        db.close()
        with patch('app.gui.tools.lookup_word'):
            both = self.app.dictionary('book', 'fastdic', [database.stem, 'Template'])
        self.assertEqual([(s['name'], s['db']) for s in both['sources']], [('fastdic', 'Template')])
        self.assertIn('newer', both['sources'][0]['html'])
        # The headword recording kept in a chosen database's audio folder, though no result names it.
        from app.lexin_scraper import audio_filename
        (audio / audio_filename('bil', 'google_tts', 'no')).write_bytes(b'ID3 bil')
        with patch('app.gui.tools.lookup_word'):
            bil = self.app.dictionary('bil', 'oxford', ['Template'])
        self.assertEqual((bil['audio'], bil['audio_db']), (audio_filename('bil', 'google_tts', 'no'), 'Template'))
        ref = json.loads(self.request('GET', '/api/search?q=car')[1])['sections'][0]['rows'][0]['ref']
        self.assertEqual(self.app.search_card('Template', ref)['audio'], audio_filename('bil', 'google_tts', 'no'))


class StringsTests(unittest.TestCase):
    def test_persian_covers_every_string_and_setting_with_the_same_placeholders(self):
        import re
        en, fa = i18n.STRINGS['en'], i18n.STRINGS['fa']
        self.assertEqual(fa['_meta']['dir'], 'rtl')
        self.assertEqual([k for k in en if k not in fa and not k.startswith('source.')], [])
        for key, text in fa.items():
            if key in en and key != '_meta':
                self.assertEqual(set(re.findall(r'\{\w+\}', text)), set(re.findall(r'\{\w+\}', en[key])), key)
        schema = config_doc.describe(ROOT / 'config.toml')
        unlabeled = ['.'.join(f['path']) for tab in schema['tabs'] for g in tab['groups'] for f in g['fields']
                     if 'field.' + '.'.join(f['path']) not in fa and 'field.' + f['key'] not in fa]
        self.assertEqual(unlabeled, [])
        self.assertEqual(i18n.strings('fa')['action.run'], 'اجرا')

    def test_every_language_has_a_flag_the_page_can_draw(self):
        script = (ROOT / 'app' / 'gui' / 'static' / 'app.js').read_text(encoding='utf-8')
        flags = {language['code']: language['flag'] for language in i18n.languages()}
        self.assertEqual(flags, {'en': 'us', 'fa': 'ir-lion-sun'})
        for flag in flags.values():
            self.assertTrue(f"  {flag}:" in script or f"  '{flag}':" in script, flag)

    def test_other_languages_fall_back_to_english(self):
        self.assertEqual(i18n.strings('xx')['action.run'], 'Run')
        self.assertEqual(i18n.languages()[0]['code'], i18n.DEFAULT_LANGUAGE)
        for language, table in i18n.STRINGS.items():
            self.assertIn(table['_meta']['dir'], ('ltr', 'rtl'), language)


if __name__ == '__main__':
    unittest.main()
