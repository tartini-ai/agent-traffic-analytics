"""Uploads of a shop's tab sessions as cake.js sends them, and the GET /api/orders answer over them, for
tests/test_api_orders.py and tests/test_api_orders_reading.py: page records, the addresses batches are sent from, and
rrweb replays of the shop's pages.
"""
import json

import visit_rows
from api_client import Client, contract_problems
from web_uploads import MINUTE_MS, T0, WebCase, upload

STORE = "https://shop.example.com"
SHOP = {"shop_product_paths": "/product/", "shop_cart_paths": "/cart", "shop_checkout_paths": "/checkout",
        "shop_order_paths": "/checkout/success"}
TABS = tuple(f"{n:032x}" for n in range(1, 21))
SECOND_MS = 1000
SHOWN_MS = 5  # the replay's snapshot of a page comes just after cake.js's page record
ANCHOR = "https://www.google.com/recaptcha/api2/anchor?ar=1&k=site&size=normal"  # a reCAPTCHA checkbox's frame


def snapshot(at, total=None, captcha=False):
    """rrweb's full snapshot of a page that shows a total's label and its price, and a captcha that asks."""
    body = []
    if total:
        body.append({"type": 2, "id": 10, "tagName": "dl", "attributes": {}, "childNodes": [
            {"type": 2, "id": 11, "tagName": "dt", "attributes": {}, "childNodes": [
                {"type": 3, "id": 12, "textContent": "Total"}]},
            {"type": 2, "id": 13, "tagName": "dd", "attributes": {}, "childNodes": [
                {"type": 3, "id": 14, "textContent": total}]}]})
    if captcha:
        body.append({"type": 2, "id": 20, "tagName": "iframe", "attributes": {"rr_src": ANCHOR}, "childNodes": []})
    html = {"type": 2, "id": 2, "tagName": "html", "attributes": {}, "childNodes": [
        {"type": 2, "id": 3, "tagName": "head", "attributes": {}, "childNodes": []},
        {"type": 2, "id": 4, "tagName": "body", "attributes": {}, "childNodes": body}]}
    return {"type": 2, "data": {"node": {"type": 0, "id": 1, "childNodes": [html]},
                                "initialOffset": {"top": 0, "left": 0}}, "timestamp": at}


def steps_hold(test, body):
    """A step that sessions reached has their median time, and one that none reached has none."""
    for row in body["funnel"]:
        for verdict in ("agent", "human"):
            step = row[verdict]
            test.assertEqual(step["reached"] > 0, isinstance(step["median_ms"], int), (row["step"], verdict))


class OrdersCase(WebCase):
    settings = SHOP

    def tab(self, tab, pages, verdict="agent", agent=None, visit=None, start=T0):
        """A tab session of page loads: pages, (ms after start, address after the store's origin, what the replay
        shows: snapshot's keywords), or an address for a page a minute after the one before."""
        last = None
        for n, item in enumerate(pages):
            at, address, shown = item if isinstance(item, tuple) else (
                (last + MINUTE_MS if last is not None else 0), item, {})
            last = at
            t = start + at
            body = upload(0, t, tab=tab, pv=f"{n + 301:032x}", url=STORE + address, page={})
            body["bs"] = visit or tab
            body["x"][0]["p"] = address.split("?")[0]
            body["e"] = [snapshot(t + SHOWN_MS, **shown)]
            self.post(body)
        self.judged(tab, verdict, agent)

    def judged(self, tab, verdict, agent=None):
        self.con.execute("UPDATE sessions SET verdict_class=?, judged_ms=end_ms + 1 WHERE id=?", (verdict, tab))
        if agent:
            self.con.execute("UPDATE sessions SET verdict_detail=? WHERE id=?",
                             (json.dumps({"display_name": agent}), tab))
        visit_rows.refreshed(self.con)

    def session_of(self, tab):
        return self.one("SELECT visit_id FROM session_web WHERE session_id=?", tab)[0]

    def get(self, **query):
        answer = Client().get("/api/orders", range="all", **query)
        self.assertEqual(answer.status, 200, answer.body)
        self.assertEqual(contract_problems(answer.body, "orders"), [])
        steps_hold(self, answer.body)
        return answer.body

    def bump(self, tab):
        """What an upload does to a tab's row in sessions: a new end."""
        self.con.execute("UPDATE sessions SET end_ms = end_ms + 1 WHERE id=?", (tab,))
        self.con.commit()
