"""The samples' shop settings (web/src/data/fixtures/settings.json) are the demo shop's own, as a site owner fills
them in from the addresses of their shop. Every kind of shop page is set. Each part of a setting is in the path of a
page that the session page samples open, so no part types a page the samples never show. With all of them in force,
the shop's home page (/demo) is no kind of shop page. The product page, the cart, checkout and the order confirmation
page each get their own kind.

    python3 -I -m unittest discover -s tests -p test_sample_shop.py -v      (from the AgentCake folder)
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from agentcake import shop_pages  # noqa: E402

FIXTURES = os.path.join(ROOT, "web", "src", "data", "fixtures")
# Each path the session page samples open, and the kind of shop page it is on the demo shop
DEMO_SHOP = {"/demo": None, "/demo/product": "product", "/demo/cart": "cart", "/demo/checkout": "checkout",
             "/demo/done": "order"}


def sample(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return json.load(f)


def visited_paths():
    """The path (no query or fragment, as a page view's location.pathname) of every page a session page sample
    opens."""
    folder = os.path.join(FIXTURES, "session")
    names = ["session.json"] + [f"session/{name}" for name in sorted(os.listdir(folder)) if name.endswith(".json")]
    return {page["path"].split("#")[0].split("?")[0] for name in names for page in sample(name)["pages"]}


class SampleShop(unittest.TestCase):
    def test_every_kind_of_shop_page_is_set(self):
        self.assertEqual(list(shop_pages.parts(sample("settings.json"))), list(shop_pages.STEPS))

    def test_each_part_of_a_setting_is_in_a_page_the_samples_open(self):
        paths = visited_paths()
        for kind, named in shop_pages.parts(sample("settings.json")).items():
            for part in named:
                with self.subTest(kind=kind, part=part):
                    self.assertTrue([path for path in paths if shop_pages.page_type(path, {kind: (part,)}) == kind],
                                    f"no sample opens a page with {part} in its path")

    def test_with_every_part_in_force_each_page_the_samples_open_is_its_own_kind(self):
        parts = shop_pages.parts(sample("settings.json"))
        self.assertEqual({path: shop_pages.page_type(path, parts) for path in visited_paths()}, DEMO_SHOP)


if __name__ == "__main__":
    unittest.main()
