"""What a view of a tab's replay begins with (agentcake/shop_dom.py): the total the page shows as it begins, taken
from the page before unless a change of the view's own shows it (one made in the lead_ms before its path included),
a lead that never reaches past another page's load, and a replay's cost within the work counted.

    python3 -I -m unittest discover -s tests -p test_shop_dom_begin.py -v

The events are built as test_shop_dom.py builds them. The views below are the cart at 10 s, a page between it and the
order page at 20 s (one that is no step of the shop: it shows an estimate), and the order page at 30 s.
"""
import unittest
from unittest import mock

from agentcake import shop_dom
from test_shop_dom import amount, element, full, mutation, on, one_by_one, summary, text

VIEWS = [10_000, 20_000, 30_000]


def cart_and_order(*events):
    """The cart's and the order page's views as read() gives them."""
    return shop_dom.read(list(events), VIEWS, totals_for=[0, 2])[::2]


class Begin(unittest.TestCase):
    def test_a_change_just_before_the_path_that_shows_no_total_takes_the_one_shown_from_the_page_before(self):
        """The app changes a heading 5 ms before the order page's path: the estimate's $30 the page still shows is the
        page before's, so it is gone once the app takes that summary away just after the path (it used to stand)."""
        cart, order = cart_and_order(
            full(10_000, element(10, "h1", [text(11, "Cart")]), summary(101, [("Total", "$20.00")])),
            mutation(20_004, texts=[{"id": 105, "value": "$30.00"}]),
            mutation(29_995, texts=[{"id": 11, "value": "Thank you"}]),
            mutation(30_004, removes=[{"parentId": 4, "id": 100}]), mutation(31_000))
        self.assertEqual((cart.last_total, order.last_total), (amount("20.00"), None))

    def test_one_that_shows_a_total_shows_the_order_pages_own(self):
        """The order page's summary, added 5 ms before its path, is its own: it stands when the app takes it away."""
        cart, order = cart_and_order(
            full(10_000, summary(101, [("Total", "$20.00")])),
            mutation(29_990, removes=[{"parentId": 4, "id": 100}]),
            mutation(29_995, adds=one_by_one(4, summary(201, [("Total", "$30.00")]))),
            mutation(35_000, removes=[{"parentId": 4, "id": 200}]))
        self.assertEqual((cart.last_total, order.last_total, order.last_t), (amount("20.00"), amount("30.00"), 29_995))

    def test_a_total_of_its_own_the_same_as_the_one_it_took_stands(self):
        """The order page puts its own summary in place of the estimate, showing the same $30, and folds it away later:
        its $30 was its own, so it stands (the equal amount used to leave it taken from the page before)."""
        cart, order = cart_and_order(
            full(10_000, summary(101, [("Total", "$20.00")])),
            mutation(20_004, texts=[{"id": 105, "value": "$30.00"}]),
            mutation(30_004, removes=[{"parentId": 4, "id": 100}],
                     adds=one_by_one(4, summary(201, [("Total", "$30.00")]))),
            mutation(35_000, removes=[{"parentId": 4, "id": 200}]))
        self.assertEqual((cart.last_total, order.last_total, order.last_t), (amount("20.00"), amount("30.00"), 30_000))


class LeadAcrossALoad(unittest.TestCase):
    def test_a_change_before_another_page_loads_stays_its_pages_when_that_page_is_shown_again(self):
        """The checkout changes to $25 10 ms before the order page's record, that page loads showing $25, and 50 ms
        later the checkout is shown again from the back-forward cache and records its path again: the change is the
        checkout's view's, not that later view's (whose document was not rebuilt, so the change used to be lost)."""
        events = [on("checkout", full(10_000, summary(101, [("Total", "$20.00")]))),
                  on("checkout", mutation(19_990, texts=[{"id": 105, "value": "$25.00"}])),
                  on("order", full(20_005, summary(201, [("Total", "$25.00")])))]
        checkout, order, _ = shop_dom.read(events, [10_000, 20_000, 20_050], [0, 1], ["checkout", "order", "checkout"])
        self.assertEqual((checkout.last_total, checkout.last_t), (amount("25.00"), 19_990))
        self.assertEqual(order.last_total, amount("25.00"))


class NoUnion(set):
    """A set that fails a test that joins it with another (every member gone through)."""

    def __or__(self, other):
        raise AssertionError("every label gone through for one change")

    __ror__ = __or__


class Cost(unittest.TestCase):
    def test_a_change_that_takes_nothing_away_goes_through_no_label(self):
        """On a page of many labels, each change used to go through all of them, outside the work counted."""
        totals = shop_dom._Totals(shop_dom._Views([10_000], None), [0], [dict.fromkeys(shop_dom.Shown._fields)])
        totals.labels, totals.used = NoUnion(range(100_000)), NoUnion({1, 2})
        totals.dom = mock.Mock(removed={7}, touched=set(), placed=set())
        self.assertTrue(totals._changed(), "label 7 taken away")
        totals.dom = mock.Mock(removed=set(), touched=set(), placed=set())
        self.assertFalse(totals._changed())

    def test_text_changes_count_toward_the_work_allowed(self):
        """A replay that changes one text over and over stops once its work is spent, as any replay too slow to
        rebuild: a total shown after that is not read."""
        ticks = [mutation(11_000 + n, texts=[{"id": 11, "value": f"Updated {n}"}]) for n in range(300)]
        events = [full(10_000, element(10, "p", [text(11, "Updated")]), summary(101, [("Total", "$20.00")])), *ticks,
                  mutation(12_000, texts=[{"id": 105, "value": "$25.00"}])]
        with mock.patch.dict(shop_dom.SHOP, {"dom_work": 200}):
            self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, amount("20.00"))
        self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, amount("25.00"))


if __name__ == "__main__":
    unittest.main()
