"""digits.value (agentcake/digits.py): a number someone else wrote in decimal digits, read without letting int() see
more digits than the bound has.

    python3 -I -m unittest discover -s tests -p test_digits.py -v
"""
import unittest

from agentcake import digits


class Value(unittest.TestCase):
    def test_ascii_digits_within_the_bound(self):
        for text, most, number in (("5", 10, 5), ("10", 10, 10), ("0", 0, 0), ("000", 0, 0), ("00005", 10, 5),
                                   ("0" * 5000 + "7", 10, 7), ("1" + "0" * 40, 10 ** 40, 10 ** 40)):
            with self.subTest(text=text[:12], most=most):
                self.assertEqual(digits.value(text, most), number)

    def test_a_number_over_the_bound_is_none_however_many_digits_it_has(self):
        """5,000 nines would make int() raise ValueError (sys.get_int_max_str_digits() is 4,300)."""
        for text, most in (("11", 10), ("9" * 5000, 10 ** 6), ("1" + "0" * 4400, 10 ** 6), ("0", -1)):
            with self.subTest(text=text[:12], most=most):
                self.assertIsNone(digits.value(text, most))

    def test_anything_but_ascii_digits_is_none(self):
        """int() reads other scripts' digits and underscores, and str.isdigit() passes superscripts int() refuses."""
        for text in ("", " 1", "1 ", "1\n", "+1", "-1", "1_000", "0x10", "1.0", "²", "٣", "1²", None, 5, b"5"):
            with self.subTest(text=text):
                self.assertIsNone(digits.value(text, 10 ** 6))

    def test_the_pattern_is_ascii_digits_only(self):
        self.assertTrue(digits.DIGITS.fullmatch("0123456789"))
        for text in ("²", "٣", "1\n", ""):
            with self.subTest(text=text):
                self.assertIsNone(digits.DIGITS.fullmatch(text))


if __name__ == "__main__":
    unittest.main()
