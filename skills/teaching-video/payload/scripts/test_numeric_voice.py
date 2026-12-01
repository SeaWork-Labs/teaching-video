"""Numeric semantic regression; no ASR/model calls or real teaching review."""
import unittest
from media_quality import check_voice, anchor_time


def words(tokens):
    return [{'word': token, 'start': i * .3, 'end': i * .3 + .2}
            for i, token in enumerate(tokens)]


class NumericVoice(unittest.TestCase):
    def check(self, text, tokens, spoken=None):
        expected = {'id': 'a', 'text': text}
        if spoken is not None:
            expected['spoken_text'] = spoken
        return check_voice([expected], words(tokens), 20)

    def test_wrong_numeric_meanings_rejected(self):
        for expected, actual in [('3.5', '35'), ('-5', '5'), ('+5', '5'),
                                 ('30%', '30'), ('1/2', '12'), ('2+3=5', '235'),
                                 ('2<3', '2>3'), ('3²', '32'), ('3^2', '32'),
                                 ('1:2', '12'), ('3.05', '3.5'), ('.5', '5')]:
            with self.subTest(expected=expected, actual=actual):
                self.assertFalse(self.check(expected, [actual])['passed'])

    def test_separate_decimal_and_operator_tokens(self):
        for text, tokens in [('3.5', ['3', '.', '5']), ('-5', ['-', '5']),
                             ('30%', ['30', '%']), ('1/2', ['1', '/', '2']),
                             ('2+3=5', ['2', '+', '3', '=', '5'])]:
            with self.subTest(text=text):
                self.assertTrue(self.check(text, tokens)['passed'])

    def test_numeric_anchor_uses_full_symbol_sequence(self):
        q = self.check('值为-3.5。', ['值为', '-', '3', '.', '5', '。'])
        self.assertTrue(q['passed'])
        self.assertAlmostEqual(anchor_time({'audio_id':'a','quote':'-3.5','edge':'start'},q['aligned']), .3)
        self.assertAlmostEqual(anchor_time({'audio_id':'a','quote':'-3.5','edge':'end'},q['aligned']), 1.4)
        with self.assertRaises(ValueError):
            anchor_time({'audio_id':'a','quote':'35'}, q['aligned'])

    def test_explicit_spoken_reading(self):
        self.assertTrue(self.check('3.5', ['三', '点', '五'], '三点五')['passed'])
        self.assertFalse(self.check('3.5', ['三十五'], '三点五')['passed'])

    def test_sentence_punctuation_and_width_remain_supported(self):
        self.assertTrue(self.check('Hello, world!', ['hello', 'world.'])['passed'])
        self.assertTrue(self.check('观察水面。', ['观察', '水面'])['passed'])
        self.assertTrue(self.check('－３．５', ['−', '3', '.', '5'])['passed'])


if __name__ == '__main__':
    unittest.main()
