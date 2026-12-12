"""agentcake/addresses.py: an address that cannot be read is no address, never an error (log matching too).

    python3 -I -m unittest discover -s tests -p test_addresses.py -v      (from the repository root)
"""
import os
import sqlite3
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import long_input  # noqa: E402
from agentcake import addresses, log_match, visit_batches  # noqa: E402

LONG_HOST = 1 << 13  # letters in one label of a host, far longer than DNS allows
SHORT_LABELS = 1 << 15  # labels of one letter in a host, far more than DNS allows


class Addresses(unittest.TestCase):
    def test_a_readable_address_gives_its_parts_and_path(self):
        self.assertEqual(addresses.split("https://shop.example/cart?x=1").netloc, "shop.example")
        self.assertEqual(addresses.path("https://shop.example/cart?x=1"), "/cart")
        self.assertEqual(addresses.path("https://shop.example"), "")

    def test_no_address_and_an_unreadable_one_give_none(self):
        for url in (None, "", "https://[", "http://[/cart"):
            with self.subTest(url):
                self.assertIsNone(addresses.split(url))
                self.assertIsNone(addresses.path(url))

    def test_a_page_view_whose_address_cannot_be_read_has_no_path_to_match(self):
        """Anyone can send collect an address urlsplit refuses (an unclosed IPv6 bracket): that page view is matched
        by time only, like one without an address, and the other page views of the session keep their paths."""
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.execute("CREATE TABLE batches (session_id TEXT, pv TEXT, seq INTEGER, url TEXT)")
        con.executemany("INSERT INTO batches VALUES (?, ?, ?, ?)", [("s1", "a", 0, "https://["),
                                                                     ("s1", "b", 0, "https://shop.example/cart")])
        mark = visit_batches.page_mark(addresses.split("https://shop.example/cart"))
        self.assertEqual(log_match._first_urls(con, "s1"),  # (path, scheme, host, whole, mark, endpoint)
                         {"a": (None, None, None, False, None, None),
                          "b": ("/cart", "https", "shop.example", True, mark, "shop.example:443")})

    def test_a_name_with_a_label_dns_cannot_hold_is_compared_as_written(self):
        # IDNA writes no label over 63 characters (RFC 1035 2.3.4); a long name of shorter labels, label by label
        self.assertEqual(addresses.host("bücher.example", "https"), "xn--bcher-kva.example")
        name = "ü" * (addresses.MOST_LABEL + 1) + ".example"
        self.assertEqual(addresses.host(name, "https"), name)
        self.assertEqual(addresses.host(".".join(["bücher"] * 40), "https"), ".".join(["xn--bcher-kva"] * 40))

    def test_a_name_idna_writes_in_another_form_is_compared_as_written(self):
        for name in ("\ufdfa.example", "\ufb01le.example", "bu\u0308cher.example", "\uff42\u00fccher.example"):
            self.assertEqual(addresses.host(name, "https"), name, ascii(name))
        # nameprep reads Unicode 3.2 (RFC 3491), where a letter assigned later is one it keeps as it is
        self.assertEqual(addresses.host("\u2c7c.example", "https"), "xn--zgj.example")

    def test_a_host_is_read_in_bounded_time_on_long_input(self):
        name = "".join(chr(0x4E00 + i) for i in range(LONG_HOST))  # one long label
        host, took = long_input.seconds(addresses.host, name, "https")
        self.assertEqual(host, name)
        self.assertLess(took, long_input.LONG_INPUT_S)

    def test_a_host_of_short_labels_is_read_in_bounded_time_on_long_input(self):
        name = ".".join(["\ufdfa"] * SHORT_LABELS)
        host, took = long_input.seconds(addresses.host, name, "https")
        self.assertEqual(host, name)
        self.assertLess(took, long_input.LONG_INPUT_S)


if __name__ == "__main__":
    unittest.main()
