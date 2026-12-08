"""What a tab's replay showed on each page view (agentcake/shop_dom.py): the order's total after a total's label, kept
as a digest of its amount with the time it began to show, and the first moment a captcha that asks something appeared
(data/shop.json).

    python3 -I -m unittest discover -s tests -p test_shop_dom.py -v

The events are rrweb's as cake.js stores them (compact JSON, oldest first), built here like the flower test shop's
checkout: a summary list of labels and prices, then a single-page app's next page or a page load. A new subtree is
added as the recorder adds it, each node on its own (one_by_one).
"""
import json
import unittest
from unittest import mock

from agentcake import shop_captcha, shop_dom

FULL, INCREMENTAL = 2, 3


def element(node_id, tag, children=(), **attributes):
    return {"type": 2, "id": node_id, "tagName": tag, "attributes": attributes, "childNodes": list(children)}


def text(node_id, value):
    return {"type": 3, "id": node_id, "textContent": value}


def summary(first_id, rows):
    """A <dl> of label and price rows, as the flower shop's order summary."""
    children = []
    for index, (label, value) in enumerate(rows):
        base = first_id + index * 5
        children.append(element(base, "div", [element(base + 1, "dt", [text(base + 2, label)]),
                                              element(base + 3, "dd", [text(base + 4, value)])]))
    return element(first_id - 1, "dl", children)


def one_by_one(parent, node):
    """The adds rrweb's recorder makes for a new subtree: each node on its own (skipChild), the deepest first."""
    adds, stack = [], [(parent, node)]
    while stack:
        at, item = stack.pop()
        alone = {key: value for key, value in item.items() if key != "childNodes"}
        adds.append({"parentId": at, "nextId": None, "node": alone if "childNodes" not in item else
                     {**alone, "childNodes": []}})
        stack.extend((item["id"], child) for child in item.get("childNodes", []))
    return list(reversed(adds))


def full(at, *body):
    html = element(2, "html", [element(3, "head"), element(4, "body", list(body))])
    node = {"type": 0, "id": 1, "childNodes": [html]}
    return at, json.dumps({"type": FULL, "data": {"node": node, "initialOffset": {"top": 0, "left": 0}},
                           "timestamp": at}, separators=(",", ":"))


def mutation(at, adds=(), removes=(), texts=(), attributes=()):
    data = {"source": 0, "texts": list(texts), "attributes": list(attributes), "removes": list(removes),
            "adds": list(adds)}
    return at, json.dumps({"type": INCREMENTAL, "data": data, "timestamp": at}, separators=(",", ":"))


def on(page, event):
    """An event as the stored replay gives it with the page view it was recorded on (cake.js's pv)."""
    return (*event, page)


def amount(value):
    return shop_dom.digest(value)


CHECKOUT = summary(101, [("Subtotal", "$80.00"), ("Delivery", "Free"), ("Tax", "$6.40"), ("Total", "$86.40")])
ORDER = summary(201, [("Subtotal", "$80.00"), ("Delivery", "$9.99"), ("Tax", "$6.40"), ("Total", "$96.39")])


class Prices(unittest.TestCase):
    def test_a_price_is_a_number_with_its_currency(self):
        for written, read in (("$86.40", ("$", "86.40")), ("€ 1.234,5", ("€", "1234.50")),
                              ("1 234,56 kr", ("kr", "1234.56")), ("USD 96", ("USD", "96.00")),
                              ("R$12,90", ("R$", "12.90")), ("¥1,000", ("¥", "1000.00")),
                              ("$66.15 USD", ("$ USD", "66.15")), ("US$1,234.50", ("US$", "1234.50")),
                              ("$0.99", ("$", "0.99")), ("$1 234.00", ("$", "1234.00")),
                              ("US$٢٠", ("US$", "20.00")), ("USD ٠", ("USD", "0.00"))):
            with self.subTest(written=written):
                self.assertEqual(shop_dom.price(written), read)

    def test_other_texts_are_no_price(self):
        for written in ("86.40", "Free", "Pay $86.40 (test mode)", "4242 4242 4242 4242", "$5 $6", "",
                        "$" + "9" * 5000, "Total"):
            with self.subTest(written=written[:20]):
                self.assertIsNone(shop_dom.price(written))


class Read(unittest.TestCase):
    """Views begin at 10 s and 20 s, as cake.js's page and path records say."""
    VIEWS = [10_000, 20_000]

    def test_each_view_keeps_the_last_total_it_showed_and_when_it_began(self):
        events = [full(10_000, CHECKOUT),
                  mutation(15_000, texts=[{"id": 120, "value": "$90.00"}]),
                  mutation(19_300, removes=[{"parentId": 4, "id": 100}]),  # the app takes the old page away first
                  mutation(20_004, adds=one_by_one(4, ORDER))]
        first, second = shop_dom.read(events, self.VIEWS, totals_for=[0, 1])
        self.assertEqual((first.last_total, first.last_t), (amount("90.00"), 15_000),
                         "the last total it showed, not the next page's")
        self.assertEqual((second.last_total, second.last_t), (amount("96.39"), 20_004))

    def test_the_next_page_shown_just_before_its_path_is_the_next_views(self):
        """Measured on the test shop: an app's next page can show up to 9 ms before cake.js records its path."""
        events = [full(10_000, CHECKOUT), mutation(19_300, removes=[{"parentId": 4, "id": 100}]),
                  mutation(19_991, adds=one_by_one(4, ORDER))]
        first, second = shop_dom.read(events, self.VIEWS, totals_for=[0, 1])
        self.assertEqual(first.last_total, amount("86.40"))
        self.assertEqual(second.last_total, amount("96.39"))

    def test_a_checkout_change_before_that_stays_the_checkouts(self):
        """The checkout updates its total half a second before the order page shows the same one: no change."""
        paid = summary(201, [("Total", "$90.00")])
        events = [full(10_000, CHECKOUT), mutation(19_500, texts=[{"id": 120, "value": "$90.00"}]),
                  mutation(19_990, removes=[{"parentId": 4, "id": 100}]),
                  mutation(19_995, adds=one_by_one(4, paid))]
        first, second = shop_dom.read(events, self.VIEWS, totals_for=[0, 1])
        self.assertEqual((first.last_total, second.last_total), (amount("90.00"), amount("90.00")))

    def test_a_page_load_is_a_document_of_its_own(self):
        """The checkout changes just before the next page's record; that page loads (its snapshot after the record)."""
        events = [full(10_000, CHECKOUT), mutation(19_950, texts=[{"id": 120, "value": "$90.00"}]),
                  full(20_005, ORDER)]
        first, second = shop_dom.read(events, self.VIEWS, totals_for=[0, 1], pages=["checkout", "order"])
        self.assertEqual((first.last_total, first.last_t), (amount("90.00"), 19_950))
        self.assertEqual((second.last_total, second.last_t), (amount("96.39"), 20_005))

    def test_a_page_load_after_the_order_page_takes_nothing_of_it(self):
        """The order page settles to the checkout's total just before the next page's record; that page loads."""
        events = [full(10_000, summary(101, [("Total", "$20.00")])), full(20_005, summary(201, [("Total", "$25.00")])),
                  mutation(29_950, texts=[{"id": 205, "value": "$20.00"}]), full(30_005, element(10, "h1"))]
        second = shop_dom.read(events, [10_000, 20_000, 30_000], [0, 1], ["checkout", "order", "account"])[1]
        self.assertEqual((second.last_total, second.last_t), (amount("20.00"), 29_950))

    def test_a_page_shown_again_from_the_back_forward_cache_changes_nothing_shown(self):
        """Back from the order page to the checkout, kept whole by the browser: it records no page view and takes no
        snapshot, and its change names its own node 105, which on the order page's document is the order's total."""
        events = [on("checkout", full(10_000, summary(101, [("Total", "$20.00")]))),
                  on("order", full(20_005, summary(101, [("Total", "$20.00")]))),
                  on("checkout", mutation(25_000, texts=[{"id": 105, "value": "$25.00"}]))]
        first, second = shop_dom.read(events, self.VIEWS, [0, 1], ["checkout", "order"])
        self.assertEqual((first.last_total, first.last_t), (amount("20.00"), 10_000))
        self.assertEqual((second.last_total, second.last_t), (amount("20.00"), 20_005))

    def test_a_snapshot_stamped_just_before_its_page_record_is_that_pages(self):
        """rrweb stamps its events with Date.now(), cake.js its records with the page's time origin: the order page's
        snapshot may come a moment before its record. It and every change after it are still the order page's."""
        events = [on("checkout", full(10_000, CHECKOUT)), on("order", full(19_998, ORDER)),
                  on("order", mutation(25_000, texts=[{"id": 220, "value": "$99.00"}]))]
        first, second = shop_dom.read(events, self.VIEWS, [0, 1], ["checkout", "order"])
        self.assertEqual((first.last_total, first.last_t), (amount("86.40"), 10_000))
        self.assertEqual((second.last_total, second.last_t), (amount("99.00"), 25_000))

    def test_a_summary_kept_on_the_page_from_one_path_to_the_next(self):
        """A single-page app keeps its order summary from the product page on and changes it only on the order page:
        the checkout, with no change of its own, shows the total the page shows as it begins."""
        events = [full(10_000, element(10, "h1", [text(11, "Peony")]), summary(101, [("Total", "$20.00")])),
                  mutation(30_004, texts=[{"id": 105, "value": "$25.00"}])]
        checkout, order = shop_dom.read(events, [10_000, 20_000, 30_000], totals_for=[1, 2])[1:]
        self.assertEqual((checkout.last_total, checkout.last_t), (amount("20.00"), 20_000))
        self.assertEqual((order.last_total, order.last_t), (amount("25.00"), 30_004))

    def test_a_total_taken_away_as_the_next_path_begins_is_not_that_views(self):
        """The order page takes the estimate's $30 from the page before, and the app takes that summary away 5 ms before
        its path, in the same millisecond, or just after: the total it took is gone, so it has none."""
        for at in (29_995, 30_000, 30_004):
            events = [full(10_000, summary(101, [("Total", "$20.00")])),
                      mutation(20_004, texts=[{"id": 105, "value": "$30.00"}]),
                      mutation(at, removes=[{"parentId": 4, "id": 100}]), mutation(31_000, texts=[])]
            cart, order = shop_dom.read(events, [10_000, 20_000, 30_000], totals_for=[0, 2])[::2]
            self.assertEqual((cart.last_total, order.last_total), (amount("20.00"), None), at)

    def test_a_price_of_nothing_that_becomes_text_brings_the_next_price_in(self):
        """A label's next price, $0.00, is passed over (an empty cart's); once it says something else, the price after
        it is the total."""
        page = [element(10, "p", [text(11, "Total")]), element(12, "p", [text(13, "$0.00")]),
                element(14, "p", [text(15, "$25.00")])]
        events = [full(10_000, *page), mutation(12_000, texts=[{"id": 13, "value": "Paid"}])]
        view = shop_dom.read(events, [10_000], [0])[0]
        self.assertEqual((view.last_total, view.last_t), (amount("25.00"), 12_000))

    def test_a_text_taken_away_after_a_label_reads_the_total_again(self):
        """Taking away a text between a label and its price brings the price within the texts read after it."""
        page = [element(10, "p", [text(11, "Total $20.00")]), element(12, "p", [text(13, "Grand total")]),
                element(14, "p", [text(15, "Includes taxes")]), element(16, "p", [text(17, "Shipping is free")]),
                element(18, "p", [text(19, "Thank you")]), element(20, "p", [text(21, "$30.00")])]
        events = [full(10_000, *page), mutation(12_000, removes=[{"parentId": 4, "id": 16}])]
        view = shop_dom.read(events, [10_000], [0])[0]
        self.assertEqual((view.last_total, view.last_t), (amount("30.00"), 12_000))

    def test_a_total_being_read_as_the_work_runs_out_is_not_kept(self):
        """However far the work goes, the page shows its last label's total or none, never an earlier label's."""
        far = element(30, "div", [element(31 + n, "span") for n in range(60)])
        events = [full(10_000, element(10, "p", [text(11, "Estimated total $10.00")]),
                       element(12, "p", [text(13, "Grand total")]), far, element(100, "p", [text(101, "$20.00")]))]
        found = set()
        for work in range(0, 400, 3):
            with self.subTest(work=work), mock.patch.dict(shop_dom.SHOP, {"dom_work": work}):
                found.add(shop_dom.read(events, [10_000], [0])[0].last_total)
        self.assertEqual(found, {None, amount("20.00")})

    def test_a_page_too_big_to_rebuild_stops_there(self):
        events = [full(10_000, CHECKOUT)]
        with mock.patch.dict(shop_dom.SHOP, {"dom_nodes": 10}):
            self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, None)
        self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, amount("86.40"))

    def test_a_total_that_settles_later_on_the_order_page(self):
        events = [full(10_000, CHECKOUT), full(20_005, summary(201, [("Total", "$86.40")])),
                  mutation(25_000, texts=[{"id": 205, "value": "$96.39"}])]
        second = shop_dom.read(events, self.VIEWS, totals_for=[0, 1])[1]
        self.assertEqual((second.last_total, second.last_t), (amount("96.39"), 25_000))

    def test_one_total_in_two_currency_spellings_is_one(self):
        for checkout, order in (("US$20.00", "20.00 USD"), ("$66.15 USD", "$66.15"), ("€ 1.234,50", "1234,5 EUR")):
            with self.subTest(checkout=checkout):
                events = [full(10_000, summary(101, [("Total", checkout)])),
                          full(20_005, summary(201, [("Total", order)]))]
                first, second = shop_dom.read(events, self.VIEWS, totals_for=[0, 1])
                self.assertIsNotNone(first.last_total)
                self.assertEqual(first.last_total, second.last_total)

    def test_a_total_taken_away_leaves_the_one_still_shown(self):
        events = [full(10_000, summary(101, [("Total", "$40.00")]), summary(201, [("Total", "$86.40")])),
                  mutation(12_000, removes=[{"parentId": 4, "id": 200}])]
        view = shop_dom.read(events, [10_000], [0])[0]
        self.assertEqual((view.last_total, view.last_t), (amount("40.00"), 12_000))

    def test_a_summary_moved_keeps_its_total(self):
        events = [full(10_000, element(10, "main"), CHECKOUT),
                  mutation(12_000, adds=[{"parentId": 10, "nextId": None, "node": element(100, "dl")}]),
                  mutation(13_000, texts=[{"id": 120, "value": "$90.00"}])]
        self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, amount("90.00"))

    def test_a_page_added_one_node_at_a_time(self):
        events = [full(10_000, CHECKOUT), mutation(19_300, removes=[{"parentId": 4, "id": 100}]),
                  mutation(20_004, adds=one_by_one(4, ORDER))]
        self.assertEqual(shop_dom.read(events, self.VIEWS, totals_for=[1])[1].last_total, amount("96.39"))

    def test_only_the_views_asked_for_are_read(self):
        events = [full(10_000, CHECKOUT), mutation(19_300, removes=[{"parentId": 4, "id": 100}]),
                  mutation(20_004, adds=one_by_one(4, ORDER))]
        first, second = shop_dom.read(events, self.VIEWS, totals_for=[1])
        self.assertEqual((first.last_total, first.last_t), (None, None))
        self.assertEqual(second.last_total, amount("96.39"))
        self.assertEqual(shop_dom.read(events, self.VIEWS), [shop_dom.Shown(None, None, None)] * 2)

    def test_a_page_load_starts_the_document_again(self):
        events = [full(10_000, CHECKOUT), full(20_000, ORDER)]
        self.assertEqual(shop_dom.read(events, self.VIEWS, totals_for=[1])[1].last_total, amount("96.39"))

    def test_a_label_and_its_price_in_one_text(self):
        events = [full(10_000, element(10, "p", [text(11, "Order total: $96.39")]))]
        self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, amount("96.39"))

    def test_the_last_label_with_a_price_names_the_total(self):
        lines = element(10, "table", [element(11, "th", [text(12, "Total")]), element(13, "td", [text(14, "$40.00")]),
                                      element(15, "td", [text(16, "$46.40")])])
        events = [full(10_000, lines, summary(301, [("Grand total", "$86.40")]))]
        self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, amount("86.40"))

    def test_an_empty_carts_total_is_not_the_orders(self):
        """Once the order is placed, a mini-cart later in the page may show an empty cart's total."""
        mini_cart = element(10, "aside", [element(11, "p", [text(12, "Total")]), element(13, "p", [text(14, "$0.00")])])
        events = [full(10_000, ORDER, mini_cart)]
        self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, amount("96.39"))
        alone = [full(10_000, mini_cart)]
        self.assertEqual(shop_dom.read(alone, [10_000], [0])[0].last_total, None)
        other_digits = element(10, "aside", [element(11, "p", [text(12, "Total")]),
                                             element(13, "p", [text(14, "USD ٠")])])
        self.assertEqual(shop_dom.read([full(10_000, ORDER, other_digits)], [10_000], [0])[0].last_total,
                         amount("96.39"))

    def test_a_page_without_a_total_has_none(self):
        events = [full(10_000, element(10, "p", [text(11, "Pay $86.40 (test mode)")]),
                       element(12, "p", [text(13, "Total")]),
                       element(14, "p", [text(15, "Prices are checked again on the server.")]))]
        self.assertEqual(shop_dom.read(events, [10_000], [0]), [shop_dom.Shown(None, None, None)])

    def test_a_total_inside_a_script_is_no_page_text(self):
        events = [full(10_000, element(10, "script", [text(11, "Total")]), element(12, "p", [text(13, "$86.40")]))]
        self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, None)

    def test_a_replay_too_slow_to_rebuild_stops_there(self):
        """Past dom_work the order page is not reached: it shows no total, so no change of price can be made."""
        events = [full(10_000, CHECKOUT), mutation(19_300, removes=[{"parentId": 4, "id": 100}]),
                  mutation(20_004, adds=one_by_one(4, ORDER))]
        with mock.patch.dict(shop_dom.SHOP, {"dom_work": 10}):
            self.assertEqual(shop_dom.read(events, self.VIEWS, totals_for=[0, 1])[1], shop_dom.Shown(None, None, None))

    def test_mouse_moves_are_not_read(self):
        events = [full(10_000, CHECKOUT), (12_000, json.dumps({"type": 3, "data": {"source": 1, "positions": []},
                                                              "timestamp": 12_000}, separators=(",", ":")))]
        self.assertEqual(shop_dom.read(events, [10_000], [0])[0].last_total, amount("86.40"))

    def test_an_event_written_another_way_is_read(self):
        at, written = full(10_000, CHECKOUT)
        event = json.loads(written)
        for other in (json.dumps({"timestamp": event["timestamp"], "data": event["data"], "type": event["type"]}),
                      json.dumps(event)):  # keys in another order; spaces after the separators
            with self.subTest(other=other[:20]):
                self.assertEqual(shop_dom.read([(at, other)], [10_000], [0])[0].last_total, amount("86.40"))

    def test_no_views_nothing_read(self):
        self.assertEqual(shop_dom.read([full(10_000, CHECKOUT)], [], [0]), [])


class Captcha(unittest.TestCase):
    ANCHOR = "https://www.google.com/recaptcha/api2/anchor?ar=1&k=site&size="

    def shown_at(self, node, at=15_000):
        events = [full(10_000, element(10, "p", [text(11, "Sign in")])), mutation(at, adds=one_by_one(4, node))]
        return shop_dom.read(events, [10_000])[0].captcha_t

    def test_a_captcha_that_asks_is_seen_when_it_appears(self):
        for node in (element(30, "iframe", title="reCAPTCHA", rr_src=self.ANCHOR + "normal"),
                     element(30, "iframe", rr_src="https://www.google.com/recaptcha/enterprise/anchor?k=site"),
                     element(30, "iframe", rr_src="https://newassets.hcaptcha.com/captcha/v1/abc/static/hcaptcha.html"
                                                  "#frame=checkbox&size=normal"),
                     element(30, "iframe", rr_src="https://geo.captcha-delivery.com/captcha/?initialCid=x"),
                     element(30, "div", [element(31, "div", id="px-captcha")])):
            with self.subTest(node=node["attributes"]):
                self.assertEqual(self.shown_at(node), 15_000)

    def test_a_captcha_written_inside_an_add_is_not_built(self):
        """The replayer builds an added node alone: what an upload writes inside it shows nowhere."""
        inside = element(30, "div", [element(31, "div", id="px-captcha")])
        events = [full(10_000, element(10, "p", [text(11, "Sign in")])),
                  mutation(15_000, adds=[{"parentId": 4, "nextId": None, "node": inside}])]
        self.assertIsNone(shop_dom.read(events, [10_000])[0].captcha_t)

    def test_a_captcha_in_a_frames_document_as_it_comes(self):
        """A frame's document comes whole, and the replayer builds what is in it (rrweb_dom.py): a captcha inside."""
        document = {"type": 0, "id": 40, "childNodes": [element(41, "html", [
            element(42, "body", [element(43, "iframe", rr_src=self.ANCHOR + "normal")])])]}
        events = [full(10_000, element(30, "iframe")),
                  mutation(15_000, adds=[{"parentId": 30, "nextId": None, "node": document}])]
        self.assertEqual(shop_dom.read(events, [10_000])[0].captcha_t, 15_000)

    def test_a_captcha_of_a_page_no_longer_shown_is_no_views(self):
        """The order page has loaded; a change recorded on the checkout (being left, or shown again from the
        back-forward cache) gives its frame a captcha's address: it is none of the views'."""
        change = mutation(25_000, attributes=[{"id": 30, "attributes": {"rr_src": self.ANCHOR + "normal"}}])
        events = [on("checkout", full(10_000, element(30, "iframe"))), on("order", full(20_005, element(10, "h1"))),
                  on("checkout", change)]
        shown = shop_dom.read(events, [10_000, 20_000], pages=["checkout", "order"])
        self.assertEqual([view.captcha_t for view in shown], [None, None])

    def test_a_captcha_in_the_page_as_it_loads(self):
        events = [full(10_000, element(30, "iframe", rr_src=self.ANCHOR + "normal"))]
        self.assertEqual(shop_dom.read(events, [10_000])[0].captcha_t, 10_000)

    def test_a_captcha_that_may_never_ask_is_not_counted(self):
        for node in (element(30, "iframe", rr_src=self.ANCHOR + "invisible"),
                     element(30, "iframe", rr_src="https://www.google.com/recaptcha/api2/bframe?k=site"),
                     element(30, "div", **{"class": "g-recaptcha", "data-size": "invisible"}),
                     element(30, "div", **{"class": "g-recaptcha"}),  # a container says nothing until its frame shows
                     element(30, "div", **{"class": "cf-turnstile"}),
                     element(30, "div", **{"class": "recaptcha-help-text"}),
                     element(30, "img", alt="captcha")):
            with self.subTest(node=node["attributes"]):
                self.assertIsNone(self.shown_at(node))

    def test_a_frame_given_its_address_later(self):
        """rrweb records a cross-origin frame's new src as rr_src, its whole address in the one change."""
        for size, seen in (("normal", 15_000), ("invisible", None)):
            with self.subTest(size=size):
                events = [full(10_000, element(30, "iframe"), element(31, "div", **{"data-size": "invisible"})),
                          mutation(15_000, attributes=[{"id": 30, "attributes": {"rr_src": self.ANCHOR + size}},
                                                       {"id": 31, "attributes": {"class": "g-recaptcha"}}])]
                self.assertEqual(shop_dom.read(events, [10_000])[0].captcha_t, seen)

    def test_every_marker_holds_the_word_looked_for_first(self):
        """read() parses only the events whose text holds shop_captcha.WORD: each marker's value must hold it."""
        for marker in shop_captcha.MARKERS:
            with self.subTest(marker=marker):
                parts = [marker.get("word", ""), marker.get("contains", ""), marker.get("contains_too", "")]
                self.assertTrue(any(shop_captcha.WORD in part for part in parts))


if __name__ == "__main__":
    unittest.main()
