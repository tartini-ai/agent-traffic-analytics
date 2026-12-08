"""GET /api/orders (agentcake/api/orders.py) over uploads as cake.js sends them: page records, the addresses batches are
sent from, and rrweb replays of the shop's pages.

    python3 -I -m unittest discover -s tests -p test_api_orders.py -v      (from the AgentCake folder)

A session places one order for each different address of the order page it opens (a reload is none); the funnel says
how far sessions got, how long it took and where they stopped; login walls, captchas and changed totals are found in
what the pages showed, kept as digests: no amount and no order address is in the answer or in what the report keeps
(shop_tabs).
"""
import json
import os
import sys
import time
import unittest

from api_client import contract_problems
from order_uploads import SECOND_MS, SHOWN_MS, STORE, TABS, OrdersCase, steps_hold
from web_uploads import MINUTE_MS, T0, upload
from agentcake import config, shop_dom, shop_facts, shop_pages
from agentcake.api import orders

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "src", "data", "fixtures",
                       "orders.json")


class Orders(OrdersCase):
    def test_without_an_order_page_nothing_is_counted(self):
        config.save_user(shop_order_paths="")
        self.tab(TABS[0], ["/product/rose", "/checkout/success?order=1"])
        self.assertEqual(self.get(), orders.empty())
        self.assertEqual(self.one("SELECT COUNT(*) FROM shop_tabs")[0], 0)

    def test_each_different_address_of_the_order_page_is_one_order(self):
        self.tab(TABS[0], ["/product/rose", "/cart", "/checkout", "/checkout/success?order=1",
                           "/checkout/success?order=1", "/product/tulip", "/checkout", "/checkout/success?order=2",
                           "/account", "/checkout/success?order=1"], agent="Comet")
        self.tab(TABS[1], ["/product/rose"], agent="Comet")
        self.tab(TABS[2], ["/cart", "/checkout", "/checkout/success", "/checkout/success"], "human")
        self.tab(TABS[3], ["/checkout", "/checkout/success?order=9"], "bot")
        body = self.get()
        self.assertEqual((body["set_up"], body["steps"], body["unread"]),
                         (True, ["product", "cart", "checkout", "order"], 0))
        self.assertEqual(body["totals"], {"agent": {"sessions": 2, "ordered": 1, "orders": 2, "conversion": 0.5},
                                          "human": {"sessions": 1, "ordered": 1, "orders": 1, "conversion": 1}})
        self.assertEqual([{key: agent[key] for key in ("name", "sessions", "ordered", "orders", "conversion")}
                          for agent in body["agents"]],
                         [{"name": "Comet", "sessions": 2, "ordered": 1, "orders": 2, "conversion": 0.5}])

    def test_an_order_page_seen_again_in_another_tab_is_the_same_order(self):
        self.tab(TABS[0], ["/product/rose", "/cart", "/checkout", "/checkout/success?order=1"], visit=TABS[0])
        self.tab(TABS[1], ["/checkout/success?order=1"], visit=TABS[0], start=T0 + 4 * MINUTE_MS)
        self.assertEqual(self.session_of(TABS[0]), self.session_of(TABS[1]), "one session of two tabs")
        self.assertEqual(self.get()["totals"]["agent"], {"sessions": 1, "ordered": 1, "orders": 1, "conversion": 1})

    def test_the_contract_fixture_is_an_answer_the_handler_can_make(self):
        """Its shape, and its numbers as the handler relates them."""
        with open(FIXTURE, encoding="utf-8") as f:
            fixture = json.load(f)
        self.assertEqual(contract_problems(fixture, "orders"), [])
        steps_hold(self, fixture)
        for row in [*fixture["totals"].values(), *fixture["agents"]]:
            self.assertEqual(row["conversion"], row["ordered"] / row["sessions"] if row["sessions"] else None, row)
            self.assertLessEqual(row["ordered"], min(row["sessions"], row["orders"]), row)
        agent = fixture["totals"]["agent"]
        self.assertGreaterEqual(sum(row["sessions"] for row in fixture["agents"]), agent["sessions"],
                                "every Agent session counts for its agents")
        self.assertGreaterEqual(sum(row["orders"] for row in fixture["agents"]), agent["orders"])
        for verdict in ("agent", "human"):
            steps = [row[verdict] for row in fixture["funnel"]]
            self.assertEqual(steps[-1]["reached"], fixture["totals"][verdict]["ordered"], "reaching the order page")
            for step, after in zip(steps, steps[1:] + [{"reached": 0}]):
                self.assertLessEqual(step["stopped"], step["reached"] - after["reached"])
                self.assertLessEqual(sum(stop["sessions"] for stop in step["stopped_at"]), step["stopped"])
        for blocker in fixture["blockers"]:
            self.assertEqual(len(blocker["moments"]), min(blocker["agent"] + blocker["human"],
                                                          shop_dom.SHOP["moments_shown"]), blocker["kind"])
            self.assertEqual(sorted(moment["verdict"] for moment in blocker["moments"]),
                             sorted(["agent"] * blocker["agent"] + ["human"] * blocker["human"]))

    def test_agents_with_more_orders_come_first(self):
        self.tab(TABS[0], ["/checkout/success?order=1"], agent="Comet")
        self.tab(TABS[1], ["/product/rose"], agent="Comet")
        self.tab(TABS[2], ["/product/rose"], agent="Comet")
        self.tab(TABS[3], ["/checkout/success?order=2", "/checkout/success?order=3"], agent="Muse")
        self.tab(TABS[4], ["/product/rose"])
        self.assertEqual([(agent["name"], agent["sessions"], agent["orders"]) for agent in self.get()["agents"]],
                         [("Muse", 1, 2), ("Comet", 3, 1), (None, 1, 0)])


class Funnel(OrdersCase):
    def test_how_far_sessions_got_how_long_it_took_and_where_they_stopped(self):
        self.tab(TABS[0], ["/product/rose", "/cart", "/checkout", "/checkout/success?order=1"])
        self.tab(TABS[1], ["/product/rose", "/product/tulip", "/about"])
        self.tab(TABS[2], ["/cart", "/login?redirect=/checkout"])
        self.tab(TABS[3], ["/about", "/checkout/success?order=2"])
        self.tab(TABS[4], ["/about"])  # no step of the shop: not in the funnel, still one of the sessions
        funnel = {row["step"]: row for row in self.get()["funnel"]}
        self.assertEqual(list(funnel), ["product", "cart", "checkout", "order"])
        self.assertEqual({step: row["agent"] for step, row in funnel.items()}, {
            "product": {"reached": 4, "median_ms": 0, "stopped": 1, "stopped_at": [{"path": "/about", "sessions": 1}]},
            "cart": {"reached": 3, "median_ms": MINUTE_MS, "stopped": 1,
                     "stopped_at": [{"path": "/login", "sessions": 1}]},
            "checkout": {"reached": 2, "median_ms": 3 * MINUTE_MS // 2, "stopped": 0, "stopped_at": []},
            "order": {"reached": 2, "median_ms": 2 * MINUTE_MS, "stopped": 0, "stopped_at": []}})
        self.assertEqual(funnel["order"]["human"], {"reached": 0, "median_ms": None, "stopped": 0, "stopped_at": []})

    def test_only_the_steps_set_are_in_the_funnel(self):
        config.save_user(shop_product_paths="", shop_checkout_paths="")
        self.tab(TABS[0], ["/product/rose", "/cart", "/checkout", "/checkout/success?order=1"])
        body = self.get()
        self.assertEqual((body["steps"], [row["step"] for row in body["funnel"]]), (["cart", "order"],) * 2)


class Blockers(OrdersCase):
    def test_who_met_each_blocker_and_where_the_replay_shows_it(self):
        self.tab(TABS[0], [(0, "/cart", {"total": "$86.40"}), (MINUTE_MS, "/login?redirect=/checkout", {}),
                           (2 * MINUTE_MS, "/checkout", {"total": "$86.40"}),
                           (3 * MINUTE_MS, "/checkout/success?order=1", {"total": "$96.39"})], agent="Comet")
        self.tab(TABS[1], [(0, "/checkout", {"total": "$50.00", "captcha": True}),
                           (MINUTE_MS, "/checkout/success?order=2", {"total": "$50.00"})], "human")
        self.tab(TABS[2], ["/product/rose", "/account/sign-in?next=/profile"])  # a sign-in the shop asked for nowhere
        self.tab(TABS[3], [(0, "/checkout", {}), (2 * SECOND_MS, "/login", {})], agent="Comet")  # nothing to go back to
        self.tab(TABS[4], ["/cart", "/login?next=https://other.example/checkout"], agent="Comet")  # another site
        blockers = {row["kind"]: row for row in self.get()["blockers"]}
        self.assertEqual(list(blockers), ["login_wall", "captcha", "price_changed"])
        self.assertEqual({kind: (row["agent"], row["human"]) for kind, row in blockers.items()},
                         {"login_wall": (1, 0), "captcha": (0, 1), "price_changed": (1, 0)})
        moments = {kind: [(m["session"], m["tab"], m["at_ms"], m["verdict"], m["agent"]) for m in row["moments"]]
                   for kind, row in blockers.items()}
        first, second = (self.session_of(tab) for tab in (TABS[0], TABS[1]))
        self.assertEqual(moments, {
            "login_wall": [(first, 1, MINUTE_MS, "agent", "Comet")],
            "captcha": [(second, 1, SHOWN_MS, "human", None)],
            "price_changed": [(first, 1, 3 * MINUTE_MS + SHOWN_MS, "agent", "Comet")]})

    def test_a_total_that_stays_the_same_is_no_change(self):
        self.tab(TABS[0], [(0, "/checkout", {"total": "$86.40"}),
                           (MINUTE_MS, "/checkout/success?order=1", {"total": "86.40 $"}),
                           (2 * MINUTE_MS, "/checkout/success?order=2", {"total": "$96.39"})])  # no checkout before
        self.assertEqual(self.get()["blockers"][2], {"kind": "price_changed", "agent": 0, "human": 0, "moments": []})

    def test_a_second_look_at_an_order_keeps_the_next_comparison(self):
        """Both orders kept their totals: looking at the first again, with another cart started, changes nothing."""
        self.tab(TABS[0], [(0, "/checkout", {"total": "$10.00"}),
                           (MINUTE_MS, "/checkout/success?order=1", {"total": "$10.00"}),
                           (2 * MINUTE_MS, "/cart", {"total": "$20.00"}),
                           (3 * MINUTE_MS, "/checkout/success?order=1", {"total": "$10.00"}),
                           (4 * MINUTE_MS, "/checkout/success?order=2", {"total": "$20.00"})])
        body = self.get()
        self.assertEqual(body["totals"]["agent"]["orders"], 2)
        self.assertEqual(body["blockers"][2], {"kind": "price_changed", "agent": 0, "human": 0, "moments": []})
        self.con.execute("UPDATE sessions SET end_ms = end_ms + 1 WHERE id=?", (TABS[0],))
        self.con.commit()
        self.tab(TABS[1], [(0, "/checkout", {"total": "$10.00"}),
                           (MINUTE_MS, "/checkout/success?order=1", {"total": "$10.00"}),
                           (2 * MINUTE_MS, "/cart", {"total": "$20.00"}),
                           (3 * MINUTE_MS, "/checkout/success?order=3", {"total": "$25.00"})])
        self.assertEqual(self.get()["blockers"][2]["agent"], 1, "the next order's own total is still compared")

    def test_an_order_seen_again_in_another_tab_compares_nothing(self):
        """The session's second tab starts a new cart ($20) and looks at its first order again ($10): only an order's
        first look compares, in whichever tab it was, so there is no change of price, and one order."""
        self.tab(TABS[0], [(0, "/checkout", {"total": "$10.00"}),
                           (MINUTE_MS, "/checkout/success?order=1", {"total": "$10.00"})], visit=TABS[0])
        self.tab(TABS[1], [(0, "/cart", {"total": "$20.00"}),
                           (MINUTE_MS, "/checkout/success?order=1", {"total": "$10.00"})], visit=TABS[0],
                 start=T0 + 4 * MINUTE_MS)
        body = self.get()
        self.assertEqual(body["totals"]["agent"]["orders"], 1)
        self.assertEqual(body["blockers"][2], {"kind": "price_changed", "agent": 0, "human": 0, "moments": []})

    def test_two_orders_whose_confirmations_opened_in_each_others_tab_change_no_price(self):
        """Checkout in one tab ($10), its order confirmed in the other; checkout in that one ($20), its order confirmed
        in the first. The first tab's $10 was never used up there, and its comparison with the second order's $20 was a
        change of price that never was: an order compared with a total that another order's first look came after
        compares nothing (a real change then goes unseen, never one that was not)."""
        self.tab(TABS[0], [(0, "/checkout", {"total": "$10.00"}),
                           (3 * MINUTE_MS, "/checkout/success?order=2", {"total": "$20.00"})], visit=TABS[0])
        self.tab(TABS[1], [(MINUTE_MS, "/checkout/success?order=1", {"total": "$10.00"}),
                           (2 * MINUTE_MS, "/checkout", {"total": "$20.00"})], visit=TABS[0])
        body = self.get()
        self.assertEqual(body["totals"]["agent"]["orders"], 2)
        self.assertEqual(body["blockers"][2], {"kind": "price_changed", "agent": 0, "human": 0, "moments": []})
        self.tab(TABS[2], [(0, "/checkout", {"total": "$10.00"}),
                           (MINUTE_MS, "/checkout/success?order=3", {"total": "$15.00"})])
        self.assertEqual(self.get()["blockers"][2]["agent"], 1, "with no other order between, a change still counts")

    def test_the_crossed_orders_change_no_price_whichever_tab_comes_first(self):
        """The same two orders, the second tab's checkout ($20) and confirmation ($10, the first tab's order) first:
        the second tab compared that confirmation with its own $20, which was the order the first tab confirmed
        after. Another tab's first look at an order after the total compared with, at any time, makes it none."""
        self.tab(TABS[0], [(0, "/checkout", {"total": "$10.00"}),
                           (3 * MINUTE_MS, "/checkout/success?order=2", {"total": "$20.00"})], visit=TABS[0])
        self.tab(TABS[1], [(MINUTE_MS, "/checkout", {"total": "$20.00"}),
                           (2 * MINUTE_MS, "/checkout/success?order=1", {"total": "$10.00"})], visit=TABS[0])
        body = self.get()
        self.assertEqual(body["totals"]["agent"]["orders"], 2)
        self.assertEqual(body["blockers"][2], {"kind": "price_changed", "agent": 0, "human": 0, "moments": []})

    def test_many_orders_are_read_in_linear_time(self):
        """An upload decides how many orders a tab holds: each one compared with its own total used to scan every
        earlier order's first look (n * n / 2 comparisons, seconds a report); now one pass, then each in constant
        time."""
        n = 50_000  # the old scan: 1.25e9 steps, tens of seconds; so the bound below tells the two apart anywhere
        views = [(TABS[0], shop_facts.View(k * 10 + offset, path, step, address, None, 0, price_t, base_t))
                 for k in range(n) for offset, path, step, address, price_t, base_t in
                 ((0, "/checkout", "checkout", None, None, None), (5, None, "order", f"o{k}", k * 10 + 6, k * 10 + 1))]
        began = time.monotonic()
        facts = orders.facts_of(views, list(shop_pages.STEPS))
        self.assertLess(time.monotonic() - began, 5)
        self.assertEqual((facts.orders, facts.met["price_changed"]), (n, (6, TABS[0])))

    def test_a_row_read_under_another_digit_limit_is_read_again(self):
        """A row keeps the Python that read it (shop_facts.settings_digest: its version and its int-digit limit), as
        a record one Python's json leaves out another may read (streams.stored_record): a row written under one limit
        is read again under another, and under the first again."""
        self.tab(TABS[0], ["/product/rose", "/checkout/success?order=1"])
        self.get()
        (written,) = self.one("SELECT shop FROM shop_tabs")
        limit = sys.get_int_max_str_digits()
        sys.set_int_max_str_digits(limit + 1000)
        try:
            self.get()
            (other,) = self.one("SELECT shop FROM shop_tabs")
        finally:
            sys.set_int_max_str_digits(limit)
        self.assertNotEqual(other, written)
        self.get()
        self.assertEqual(self.one("SELECT shop FROM shop_tabs"), (written,))

    def test_back_to_the_checkout_from_the_back_forward_cache_changes_no_order(self):
        """The browser shows the checkout again as it was left: no page record, no snapshot, and a change of its own
        node 14, which on the order page is the order's total."""
        self.tab(TABS[0], [(0, "/checkout", {"total": "$20.00"}),
                           (MINUTE_MS, "/checkout/success?order=1", {"total": "$20.00"})])
        t = T0 + 2 * MINUTE_MS
        body = upload(1, t, tab=TABS[0], pv=f"{301:032x}", url=STORE + "/checkout")
        body["x"] = [{"t": t, "ty": "pageshow", "persisted": True}]
        body["e"] = [{"type": 3, "data": {"source": 0, "texts": [{"id": 14, "value": "$25.00"}], "attributes": [],
                                          "removes": [], "adds": []}, "timestamp": t + SECOND_MS}]
        self.post(body)
        self.judged(TABS[0], "agent")  # judged again after its last upload
        answer = self.get()
        self.assertEqual(answer["totals"]["agent"]["orders"], 1)
        self.assertEqual(answer["blockers"][2], {"kind": "price_changed", "agent": 0, "human": 0, "moments": []})

    def test_no_amount_and_no_order_address_is_kept(self):
        """Nor the order page's path, which may hold the order's number (/checkout/order-received/7421/): its digest
        names the order."""
        self.tab(TABS[0], [(0, "/checkout", {"total": "$86.40"}),
                           (MINUTE_MS, "/checkout/success?order=BS-1234", {"total": "$96.39"}),
                           (2 * MINUTE_MS, "/checkout/success/7421/", {"total": "$5.00"})])
        body = json.dumps(self.get())
        kept = " ".join(views for (views,) in self.rows("SELECT views FROM shop_tabs"))
        for text in (body, kept):
            for secret in ("86.40", "96.39", "8640", "9639", "BS-1234", "order=", "7421", "/checkout/success"):
                self.assertNotIn(secret, text)


if __name__ == "__main__":
    unittest.main()
