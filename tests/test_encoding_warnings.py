"""The tests run with EncodingWarning as an error, so that text read or written without an encoding fails the test that
reaches it, and with every other warning shown, as unittest shows warnings.

    CAKE_HOME="$(mktemp -d)" python3 -I -X warn_default_encoding -W default -W error::EncodingWarning \\
        -m unittest discover -s tests -v

A file opened as text, or a process's output read as text, without an encoding uses the system's own: UTF-8 on Linux
and macOS, a code page such as cp1252 on Windows, where a character outside it (a name in a path, a URL) cannot be
written. AgentCake reads and writes its text as UTF-8 everywhere. Python names each call that leaves the encoding out
with an EncodingWarning when -X warn_default_encoding is given (PEP 597), and -W error::EncodingWarning turns the
warning into an error. Both must be on the command line: python3 -I ignores the PYTHONWARNDEFAULTENCODING variable.
A -W option also stops unittest from showing the other warnings (a DeprecationWarning, a file left open): -W default,
given before the error, shows them again. This test fails when the tests run without these options. (CAKE_HOME, a
scratch folder, keeps the tests out of the person's own AgentCake data: test_cake_home.py.)
"""
import sys
import unittest
import warnings

from cake_home import COMMAND


class EncodingWarnings(unittest.TestCase):
    def test_the_tests_run_with_encoding_warnings_as_errors(self):
        self.assertTrue(sys.flags.warn_default_encoding, f"run the tests with: {COMMAND}")
        with self.assertRaises(EncodingWarning, msg=f"run the tests with: {COMMAND}"):
            with open(__file__):  # no encoding, on purpose
                pass

    def test_the_other_warnings_are_still_shown(self):
        with warnings.catch_warnings(record=True) as shown:  # keeps the filters the command line set
            warnings.warn("a warning the tests should show", DeprecationWarning)
        self.assertEqual(len(shown), 1, f"run the tests with: {COMMAND}")


if __name__ == "__main__":
    unittest.main()
