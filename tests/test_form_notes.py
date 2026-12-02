import unittest

from app.lexin_scraper import form_note, merge_form_notes


class MergeFormNotesTests(unittest.TestCase):
    def test_one_note_per_base_word(self):
        content = ('OWN' + form_note('var', 'vare') + 'A1' + form_note('var', 'være') + 'B1'
                   + form_note('var', 'vare') + 'A2' + form_note('var', 'være') + 'B2')
        merged = merge_form_notes(content)
        self.assertEqual(merged, 'OWN' + form_note('var', 'vare') + 'A1A2' + form_note('var', 'være') + 'B1B2')
        self.assertEqual(merged.count('lexin-form-note'), 2)

    def test_unchanged_without_repeats(self):
        for content in ('', 'plain', 'x' + form_note('gikk', 'gå') + 'y',
                        'x' + form_note('var', 'vare') + 'a' + form_note('var', 'være') + 'b'):
            self.assertEqual(merge_form_notes(content), content)


if __name__ == '__main__':
    unittest.main()
