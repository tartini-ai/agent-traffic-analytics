"""Which page of a shop a path is (agentcake/shop_pages.py), from the four settings that name the kinds by parts of a
path, as PostHog 1.0 defined an action by its URL (posthog/models.py ActionStep.url, matched with LIKE '%url%').

    python3 -I -m unittest discover -s tests -p test_shop_pages.py -v

A page is of a kind when its path contains one of the kind's parts; when parts of more than one kind are in it, the
longest part names it, and between parts of one length the later step. The settings are tidied and checked as every
setting is (config.coerce), so `agentcake config set` and the settings page save the same value.
"""
import unittest

from agentcake import config, shop_pages

FLOWER = {"shop_product_paths": "/product/", "shop_cart_paths": "/cart", "shop_checkout_paths": "/checkout",
          "shop_order_paths": "/checkout/success"}


def settings(**values):
    return {**config.DEFAULTS, **values}


class Parts(unittest.TestCase):
    def test_every_kind_is_unset_by_default(self):
        self.assertEqual(shop_pages.parts(config.DEFAULTS), {})

    def test_each_kind_reads_its_own_setting_in_step_order(self):
        found = shop_pages.parts(settings(**FLOWER))
        self.assertEqual(list(found), list(shop_pages.STEPS))
        self.assertEqual(found["order"], ("/checkout/success",))

    def test_a_kind_can_have_several_parts(self):
        found = shop_pages.parts(settings(shop_order_paths="/checkout/success, /order-received/"))
        self.assertEqual(found, {"order": ("/checkout/success", "/order-received/")})


class PageType(unittest.TestCase):
    def setUp(self):
        self.parts = shop_pages.parts(settings(**FLOWER))

    def test_a_path_that_contains_a_part_is_of_its_kind(self):
        self.assertEqual(shop_pages.page_type("/product/blushing-bliss-rose-bundle", self.parts), "product")
        self.assertEqual(shop_pages.page_type("/cart", self.parts), "cart")
        self.assertEqual(shop_pages.page_type("/en/checkout", self.parts), "checkout")

    def test_the_longest_part_names_the_page(self):
        """/checkout/success contains /checkout too: the order page is not a checkout page."""
        self.assertEqual(shop_pages.page_type("/checkout/success", self.parts), "order")

    def test_between_parts_of_one_length_the_later_step_names_it(self):
        parts = shop_pages.parts(settings(shop_cart_paths="/basket", shop_checkout_paths="/basket"))
        self.assertEqual(shop_pages.page_type("/basket", parts), "checkout")

    def test_other_paths_are_no_shop_page(self):
        for path in ("/", "/shop", "/login", "/account", "/products-we-love", "/Cart"):
            with self.subTest(path=path):
                self.assertIsNone(shop_pages.page_type(path, self.parts))

    def test_no_settings_no_shop_pages(self):
        self.assertIsNone(shop_pages.page_type("/checkout/success", {}))

    def test_a_part_is_matched_as_the_browser_writes_a_path(self):
        """The browser writes a path's characters beyond ASCII as %XX of their UTF-8 (location.pathname): a part
        typed or pasted as the address bar shows it is matched in that form (it used to match no page), and a part
        written with %XX as it is."""
        for typed in ("/café/merci", "https://shop.example.com/café/merci", "/caf%C3%A9/merci"):
            with self.subTest(typed=typed):
                parts = shop_pages.parts(settings(shop_order_paths=config.coerce("shop_order_paths", typed)))
                self.assertEqual(shop_pages.page_type("/fr/caf%C3%A9/merci/7421", parts), "order")
        parts = shop_pages.parts(settings(shop_order_paths="/注文完了"))
        self.assertEqual(shop_pages.page_type("/%E6%B3%A8%E6%96%87%E5%AE%8C%E4%BA%86/", parts), "order")
        self.assertEqual(shop_pages.opened("/50%off/ü"), "/50%off/%C3%BC")
        # what Firefox 157 and WebKit 27.2 write; Chromium 149 the same, but | as %7C
        self.assertEqual(shop_pages.opened("""/!"$&'()*+,-.:;<=>@[]^_`{|}~ """),
                         "/!%22$&'()*+,-.:;%3C=%3E@[]%5E_%60%7B|%7D~%20")

    def test_a_part_with_a_bar_is_matched_in_every_browser(self):
        """The URL standard leaves a | in a path as it is, and Firefox and Safari do; Chromium writes it as %7C."""
        for part in ("/buy|now", "/buy%7Cnow"):
            found = shop_pages.parts({"shop_checkout_paths": part})
            for path in ("/en/buy|now/2", "/en/buy%7Cnow/2"):
                self.assertEqual(shop_pages.page_type(path, found), "checkout", (part, path))
            self.assertIsNone(shop_pages.page_type("/en/buynow", found))


class Setting(unittest.TestCase):
    """Tidied and checked by config.coerce, as `agentcake config set` and the settings page save them."""

    def test_tidied_to_comma_separated_parts(self):
        for typed, saved in ((" /checkout/success ", "/checkout/success"),
                             ("/checkout/success,/thanks ,, /checkout/success", "/checkout/success, /thanks"),
                             ("https://shop.example.com/checkout/success?order=BS-1#top", "/checkout/success"),
                             ("/checkout/success?order=1", "/checkout/success"),
                             ("", ""), (" , ", "")):
            with self.subTest(typed=typed):
                self.assertEqual(config.coerce("shop_order_paths", typed), saved)

    def test_refused(self):
        """A pasted address without a path is refused as its root is, not saved as nothing."""
        for value in ("checkout/success", "/", "/check out", "/a, b", "/" + "a" * 1000, "https://shop.example.com",
                      "https://shop.example.com/", "/cart, https://shop.example.com?x=1", "?order=1", "#complete",
                      "/cart, ?order=1"):  # a query or a fragment alone names no path: refused, not saved as nothing
            for key in shop_pages.SETTINGS.values():
                with self.subTest(key=key, value=value), self.assertRaises(ValueError) as refused:
                    config.coerce(key, value)
                self.assertIn(key, str(refused.exception))


if __name__ == "__main__":
    unittest.main()
