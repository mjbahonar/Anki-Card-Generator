import base64
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app import google_tts
from app.google_tts import SpeechPaused, speak

MP3 = b'ID3' + b'a' * 200


def answer(status=200, audio=MP3):
    encoded = base64.b64encode(audio).decode('ascii')
    return Mock(status_code=status, ok=status < 400, text=')]}\'\n[["wrb.fr","jQ1olc","[\\"' + encoded + '\\"]",null]]')


class GoogleSpeechTests(unittest.TestCase):
    def setUp(self):
        google_tts._paused.clear()
        self.addCleanup(google_tts._paused.clear)

    def test_speech_goes_through_the_workers_proxy(self):
        ctx = SimpleNamespace(proxy='socks5://127.0.0.1:10808', timeout=5)
        with patch('requests.Session.send', return_value=answer()) as send:
            self.assertEqual(speak('framside', 'no', ctx), MP3)
        self.assertEqual(send.call_args.kwargs['proxies'],
                         {'http': 'socks5h://127.0.0.1:10808', 'https': 'socks5h://127.0.0.1:10808'})

    def test_a_429_pauses_only_that_connection(self):
        proxied = SimpleNamespace(proxy='socks5://127.0.0.1:10808', timeout=5)
        direct = SimpleNamespace(proxy='', timeout=5)
        with patch('requests.Session.send', return_value=answer(429)) as send:
            with self.assertRaises(SpeechPaused) as first:
                speak('framside', 'no', direct)
            self.assertTrue(first.exception.first)
            self.assertIn('429', str(first.exception))
            with self.assertRaises(SpeechPaused) as later:
                speak('frammøte', 'no', direct)  # Not asked again while paused.
            self.assertFalse(later.exception.first)
            self.assertEqual(send.call_count, 1)
            send.return_value = answer()
            self.assertEqual(speak('framside', 'no', proxied), MP3)  # Another connection still speaks.
        google_tts._paused[''] = 0.0  # The pause is over.
        with patch('requests.Session.send', return_value=answer()):
            self.assertEqual(speak('framside', 'no', direct), MP3)

    def test_other_errors_do_not_pause(self):
        from gtts.tts import gTTSError
        ctx = SimpleNamespace(proxy='', timeout=5)
        with patch('requests.Session.send', return_value=answer(500)):
            with self.assertRaises(gTTSError):
                speak('framside', 'no', ctx)
        self.assertEqual(google_tts.paused_until(''), 0)


class TableAudioRefusalTests(unittest.TestCase):
    def test_refused_speech_stops_the_words_other_forms_and_is_reported_once(self):
        from app.lexin_scraper import download_table_audio
        entry, page = Mock(), Mock()
        buttons = entry.locator.return_value
        buttons.count.return_value = 3
        controls = [Mock(), Mock(), Mock()]
        buttons.nth.side_effect = lambda i: controls[i]
        for button, text in zip(controls, ('framside', 'framsida', 'framsider')):
            button.locator.return_value.locator.return_value.first.inner_text.return_value = text
        page.expect_response.side_effect = TimeoutError('Table service unavailable')
        fallback = Mock(side_effect=SpeechPaused('', 10 ** 9, first=True))
        errors = []
        sounds = download_table_audio(entry, page, None, 'no', lambda: 10000, fallback=fallback,
                                      on_error=lambda source, error: errors.append((source, error)),
                                      cache=False, native_state={'unavailable': False})
        self.assertEqual(sounds, {})
        self.assertEqual(fallback.call_count, 1)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0][0], 'lexin_table_audio')

    def test_a_failing_fallback_is_not_asked_twice_for_one_form(self):
        from app.lexin_scraper import download_table_audio
        entry, page = Mock(), Mock()
        buttons = entry.locator.return_value
        buttons.count.return_value = 1
        buttons.nth.return_value.locator.return_value.locator.return_value.first.inner_text.return_value = 'framside'
        fallback = Mock(side_effect=RuntimeError('No speech'))
        errors = []
        download_table_audio(entry, page, None, 'no', lambda: 10000, fallback=fallback, cache=False,
                             on_error=lambda source, error: errors.append(error),
                             native_state={'unavailable': True})
        self.assertEqual(fallback.call_count, 1)
        self.assertEqual(len(errors), 1)


if __name__ == '__main__':
    unittest.main()
