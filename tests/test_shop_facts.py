"""What the orders report reads of a tab session (agentcake/shop_facts.py): which address each page view was at, and
which sign-in pages were a login wall. tests/test_api_orders.py reads whole tabs through the API.

    python3 -I -m unittest discover -s tests -p test_shop_facts.py -v
"""
import sys
import types
import unittest
from unittest import mock

from agentcake import shop_facts

KINDS = {"product": ("/product/",), "cart": ("/cart",), "checkout": ("/checkout",), "order": ("/checkout/success",)}
STORE = "https://shop.example.com"
HOST = "shop.example.com"


class SignIn(unittest.TestCase):
    def test_a_part_of_the_path_is_a_sign_in_word(self):
        for path in ("/login", "/account/sign-in", "/en/signin/", "/login.php", "/LOGIN", "/customer/log_in"):
            with self.subTest(path=path):
                self.assertTrue(shop_facts._sign_in(path))
        for path in ("/", "/blogin", "/signing-up", "/account", "/login-help/faq.html.x"):
            with self.subTest(path=path):
                self.assertFalse(shop_facts._sign_in(path))

    def test_a_query_that_names_a_page_of_the_shop_to_come_back_to(self):
        for query in ("redirect=/checkout", "next=%2Fcart", "a=1&back=/product/rose",
                      "return_to=https%3A%2F%2Fshop.example.com%2Fcheckout%3Fs%3D1", "next=HTTPS://Shop.Example.com/cart",
                      "next=https://shop.example.com:443/checkout", "next=//shop.example.com/checkout",
                      "next=///shop.example.com/checkout"):
            with self.subTest(query=query):
                self.assertTrue(shop_facts._names_step(query, KINDS, HOST))
        for query in ("", "redirect=/account", "next=checkout", "redirect=//[", "next=https://other.example/checkout",
                      "next=//other.example/checkout", "next=https://shop.example.com.other.example/cart",
                      "next=https://user@other.example/checkout", "next=file:///checkout",
                      "next=///other.example/checkout", "next=/%5Cother.example/checkout",
                      "next=https:%5C%5Cother.example/checkout", "next=javascript:x//checkout",
                      "next=ftp://shop.example.com/checkout"):
            with self.subTest(query=query):
                self.assertFalse(shop_facts._names_step(query, KINDS, HOST))

    def test_a_path_is_read_as_the_browser_opens_it(self):
        """Its dot segments taken out (the URL standard; %2e is a dot): /checkout/../help is /help."""
        for value, path in (("/checkout/../help", "/help"), ("/help/../checkout", "/checkout"),
                            ("/../checkout", "/checkout"), ("/checkout/./success/", "/checkout/success/"),
                            ("/checkout/success/..", "/checkout/"), ("/x/%2E%2e/cart", "/cart"),
                            ("https://shop.example.com/checkout/../help", "/help"), ("/product/", "/product/")):
            with self.subTest(value=value):
                self.assertEqual(shop_facts._return_path(value, HOST), path)
        self.assertFalse(shop_facts._names_step("next=/checkout/../help", KINDS, HOST))
        for port in ("invalid", "99999"):  # an address the browser cannot open sends nowhere
            self.assertFalse(shop_facts._names_step(f"next=https://shop.example.com:{port}/checkout", KINDS, HOST))

    def test_beyond_ascii_and_with_tabs_too(self):
        """The browser writes a path's characters beyond ASCII as %XX of their UTF-8, as the step's part is matched,
        and drops tabs and line breaks from an address: / , a tab and /other.example/checkout is another site (it
        used to count as the shop's /checkout)."""
        kinds = {"checkout": ("/caf%C3%A9/checkout",)}
        self.assertEqual(shop_facts._return_path("/café/checkout", HOST), "/caf%C3%A9/checkout")
        self.assertTrue(shop_facts._names_step("next=%2Fcaf%C3%A9%2Fcheckout", kinds, HOST))
        self.assertTrue(shop_facts._names_step("next=https://shop.example.com/caf%C3%A9/checkout", kinds, HOST))
        for value in ("/\t/other.example/checkout", "/\n/other.example/checkout", "/\r\n/other.example/checkout"):
            with self.subTest(value=value):
                self.assertIsNone(shop_facts._return_path(value, HOST))
        self.assertTrue(shop_facts._names_step("next=/check%09out", KINDS, HOST))

    def test_without_the_shop_host_only_paths_count(self):
        self.assertTrue(shop_facts._names_step("redirect=/checkout", KINDS, None))
        self.assertFalse(shop_facts._names_step("next=https://shop.example.com/checkout", KINDS, None))
        self.assertEqual((shop_facts._host(STORE + "/cart?x=1"), shop_facts._host(None), shop_facts._host("http://[")),
                         (HOST, None, None))


class Addresses(unittest.TestCase):
    """rows as web_time.batch_rows gives them: (page view, address, when it was sent), each page view's in the order
    cake.js numbered them; views as web_time.page_history gives them with_page: (time, path, page view)."""
    HISTORY = [(1_000, "/checkout", "a"), (2_000, "/checkout/success", "a"), (3_000, "/checkout/success", "b")]

    def test_the_first_batch_sent_from_the_views_path_while_it_was_shown(self):
        rows = [("a", STORE + "/checkout?step=2", 1_100), ("a", STORE + "/checkout/success?order=7", 2_500),
                ("a", STORE + "/checkout/success?order=8", 2_600), ("b", STORE + "/checkout/success?order=9", 3_100)]
        self.assertEqual(shop_facts._addresses(rows, self.HISTORY),
                         [("/checkout", "step=2"), ("/checkout/success", "order=7"), ("/checkout/success", "order=9")])

    def test_many_views_and_batches(self):
        history = [(n * 10, "/checkout/success" if n % 2 else "/cart", "a") for n in range(20_000)]
        rows = [("a", STORE + path + f"?n={t}", t + 1) for t, path, _ in history]
        found = shop_facts._addresses(rows, history)
        self.assertEqual((found[1], found[-1]), (("/checkout/success", "n=10"), ("/checkout/success", "n=199990")))

    def test_without_a_batch_from_its_path_a_view_is_its_path(self):
        rows = [("a", STORE + "/checkout", 900), ("a", STORE + "/other?x=1", 2_100), ("a", None, 3_000),
                ("a", STORE + "/checkout/success?order=7", None), ("a", "http://[bad", 3_100)]
        self.assertEqual(shop_facts._addresses(rows, self.HISTORY),
                         [("/checkout", ""), ("/checkout/success", ""), ("/checkout/success", "")])

    def test_a_page_takes_only_its_own_batches(self):
        """Order page a's last batch, sent as it was left, carries a time after page b's record (two documents, two
        clocks): it is still a's, and b keeps its own address."""
        history = [(1_000, "/checkout/success", "a"), (2_000, "/checkout/success", "b")]
        rows = [("a", STORE + "/checkout/success?order=1", 1_500), ("a", STORE + "/checkout/success?order=1", 2_050),
                ("b", STORE + "/checkout/success?order=2", 2_600)]
        self.assertEqual(shop_facts._addresses(rows, history),
                         [("/checkout/success", "order=1"), ("/checkout/success", "order=2")])

    def test_a_batch_sent_in_the_millisecond_the_next_view_began_may_be_this_views(self):
        """Page records keep whole milliseconds (the stream's time), batches their fractions: the order page's only
        batch, sent in the millisecond the next path was recorded in, is still the order page's (its path says so)."""
        history = [(3_000, "/checkout/success", "a"), (4_000, "/account", "a")]
        rows = [("a", STORE + "/checkout/success?order=1", 4_000.4), ("a", STORE + "/account", 4_000.9)]
        self.assertEqual(shop_facts._addresses(rows, history), [("/checkout/success", "order=1"), ("/account", "")])

    def test_batches_sent_at_one_time_keep_their_order(self):
        rows = [("a", STORE + "/checkout/success?order=7", 2_500), ("a", STORE + "/checkout/success?order=1", 2_500)]
        self.assertEqual(shop_facts._addresses(rows, self.HISTORY)[1], ("/checkout/success", "order=7"))

    def test_a_tab_with_batches_takes_nothing_of_its_own_address_for_its_first_view(self):
        """The first view was left before its first batch: the tab's address is the first batch that came, from a later
        view, so its query is not the first view's (two orders at one path would be one)."""
        history = [(1_000, "/checkout/success", "a"), (2_000, "/cart", "a"), (3_000, "/checkout/success", "b")]
        rows = [("b", STORE + "/checkout/success?order=B", 3_100)]
        self.assertEqual(shop_facts._addresses(rows, history, STORE + "/checkout/success?order=B"),
                         [("/checkout/success", ""), ("/cart", ""), ("/checkout/success", "order=B")])

    def test_a_tab_without_batches_takes_its_own_address(self):
        """A cake 0.3.4 tab is one view of its landing address, and has no batches."""
        self.assertEqual(shop_facts._addresses([], [(1_000, "/login", None)], STORE + "/login?next=/checkout"),
                         [("/login", "next=/checkout")])
        self.assertEqual(shop_facts._addresses([], [(1_000, "/cart", None)], STORE + "/login?next=/checkout"),
                         [("/cart", "")])


class Rows(unittest.TestCase):
    def test_another_python_reads_the_tab_again(self):
        """One Python's json can read records another cannot (nested deeper, a number of more digits) and leaves
        out (streams.stored_record): a row read by one is no row of the other, which reads the tab again."""
        kinds = {"order": ("/checkout/success",)}
        before, limit = shop_facts.settings_digest(kinds), sys.get_int_max_str_digits()
        sys.set_int_max_str_digits(limit + 1000)
        try:
            self.assertNotEqual(shop_facts.settings_digest(kinds), before)
        finally:
            sys.set_int_max_str_digits(limit)
        other = types.SimpleNamespace(major=sys.version_info.major, minor=sys.version_info.minor + 1)
        with mock.patch.object(shop_facts.sys, "version_info", other):
            self.assertNotEqual(shop_facts.settings_digest(kinds), before)
        self.assertEqual(shop_facts.settings_digest(kinds), before)


if __name__ == "__main__":
    unittest.main()
