"""The name and the password a page was opened with, taken out of the replays that an AgentCake before 0.6.9 stored:
agentcake/replay_rules.py (without_sign_in) and replay_cleanup.py, which keeps a changed stylesheet as another one.

    python3 -I -m unittest discover -s tests -p test_replay_sign_in.py -v      (from the AgentCake folder)

A page opened as https://name:password@example.com/ has both in every address rrweb made whole by the document's own
(tests/browser/test_own_site_signed_address.py), though not in the page's address in the Meta event.
"""
import json
import os
import sys
import unittest
from urllib.parse import quote

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import replay_cleanup, store, streams, styles  # noqa: E402
from agentcake.replay_mask import Masker  # noqa: E402
from agentcake.replay_rules import without_sign_in  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402
from test_replay_cleanup import NOW, T0, Store  # noqa: E402
from test_replay_mask import add, element, masked, mutation, snapshot, word  # noqa: E402
from test_replay_own_address import HIDDEN, SECRET, environment, own, page, stack, traced  # noqa: E402

SITE = "shop.example:8443"
SIGN_IN = "staff:s3cret(%21)'x"  # as an address writes them
OPENED = f"https://{SIGN_IN}@{SITE}"
PLAIN = f"https://{SITE}"


def meta(href=f"{PLAIN}/cart", at=1):
    return {"type": 4, "timestamp": at, "data": {"href": href, "width": 800, "height": 600}}


def sheet(address, rules=1):
    return f'.a {{ background: url("{address}/a.png"); }}' + "".join(f" .b{n} {{ color: red; }}" for n in range(rules))


class Addresses(unittest.TestCase):
    """In the events, a stylesheet still in them."""

    def test_a_pages_own_addresses_lose_the_name_and_the_password_wherever_they_stand(self):
        def events(site):
            rule = {"rule": sheet(site), "index": 0}
            return [meta(), snapshot(
                element(2, "a", {"href": f"{site}/next?to=a@b"}),
                element(3, "img", {"src": f"{site}/a.png", "srcset": f"{site}/a.png 1x, {site}/b.png 2x"}),
                element(4, "style", {"_cssText": sheet(site)}),
                element(5, "div", {"style": f"background: url({site}/c.png)"})),
                mutation(adds=[add(1, element(6, "a", {"href": site}))],
                         attributes=[{"id": 5, "attributes": {"style": {"background": f'url("{site}/d.png")'}}}]),
                {"type": 3, "timestamp": 3, "data": {"source": 8, "id": 4, "adds": [rule]}}]
        kept, places = masked(events(OPENED))
        self.assertEqual(events(PLAIN), kept)
        self.assertEqual(9, places)
        self.assertEqual((kept, 0), masked(kept), "masking it again changes nothing")

    def test_any_other_address_stays_as_it_is(self):
        events = [meta(), snapshot(
            element(2, "a", {"href": f"https://{SIGN_IN}@other.example/"}),
            element(3, "a", {"href": f"https://{SIGN_IN}@{SITE}0/"}),
            element(4, "a", {"href": f"https://{SIGN_IN}@{SITE}.other.example/"}),
            element(5, "a", {"href": f"mailto:staff@{SITE}"}), element(6, "a", {"href": f"{PLAIN}/@{SITE}/"}),
            element(7, "p", children=[word(8, f"Write to staff@{SITE} // or to us@{SITE}")]))]
        self.assertEqual((events, 0), masked(events))

    def test_a_page_whose_address_the_replay_does_not_have_stays_as_it_is(self):
        events = [snapshot(element(2, "a", {"href": f"{OPENED}/"}))]
        for before in ([], [meta(None)], [meta("about:blank")], [{"type": 4, "data": {}}]):
            self.assertEqual((before + events, 0), masked(before + events))

    def test_each_page_view_goes_by_its_own_address(self):
        masker, link = Masker(), json.dumps(snapshot(element(2, "a", {"href": f"{OPENED}/"})))
        masker.line(json.dumps(meta()), [], "shop")
        masker.line(json.dumps(meta("https://other.example/")), [], "other")
        self.assertNotIn(SIGN_IN, masker.line(link, [], "shop")[0])
        self.assertIn(SIGN_IN, masker.line(link, [], "other")[0])

    def test_the_places_of_the_stylesheets_taken_out_of_an_event_move_with_it(self):
        def event(site, first="", second=""):
            link = {"href": f"{site}/"}
            return json.dumps(snapshot(element(2, "a", link), element(3, "style", {"_cssText": first}),
                                       element(4, "a", link), element(5, "style", {"_cssText": second})))

        def cut(site):
            whole = event(site, "FIRST", "SECOND")
            return event(site), [[whole.index("FIRST"), "1"], [whole.index("SECOND") - len("FIRST"), "2"]]
        masker = Masker(sheet=lambda digest, hosts, own: digest + "".join(hosts) if digest == "2" else digest)
        masker.line(json.dumps(meta()), [], "pv")
        text, refs = masker.line(*cut(OPENED), "pv")
        plain, places = cut(PLAIN)
        self.assertEqual((plain, [places[0], [places[1][0], "2" + SITE]]), (text, refs))
        self.assertEqual(3, masker.places)


class Stylesheets(Store):
    """Those kept apart, once for every visit (styles.py)."""

    def setUp(self):
        super().setUp()
        self.long = SETTINGS["css_min_length"]

    def shop(self, sid, *sheets, at=T0, href=f"{PLAIN}/cart"):
        self.visit(sid, [meta(href, at), dict(snapshot(*(element(number, "style", {"_cssText": text})
                                                         for number, text in enumerate(sheets, 2))), timestamp=at + 1)])

    def shown(self, sid):
        nodes = self.played(sid)[1][2]["data"]["node"]["childNodes"]
        return [node["attributes"]["_cssText"] for node in nodes]

    def kept(self):
        return {digest: styles.Lookup(styles.fetch(self.con, [digest]))(digest)
                for (digest,) in self.con.execute("SELECT hash FROM styles")}

    def used(self, sid):
        return {digest for (names,) in self.con.execute("SELECT styles FROM chunks WHERE session_id=?", (sid,))
                for digest in (names or "").split()}

    def test_one_with_the_password_is_kept_without_it_for_each_visit_that_shows_it(self):
        signed, plain, other = (sheet(site, self.long) for site in (OPENED, PLAIN, "https://cdn.example"))
        self.shop("first", signed, other)
        self.shop("second", signed)
        self.shop("third", plain, at=T0 + 1)
        self.assertEqual(3, len(self.kept()))
        chunks = self.chunks("third")
        state = replay_cleanup.Cleanup().step(NOW)
        self.assertEqual((3, 2, 2, []), (state["sessions"], state["masked"], state["places"], state["failed"]))
        for sid, shown in (("first", [plain, other]), ("second", [plain]), ("third", [plain])):
            self.assertEqual(shown, self.shown(sid), sid)
        self.assertEqual(self.used("third"), self.used("second"))
        self.assertEqual(chunks, self.chunks("third"), "nothing to change there")
        with store.LOCK:
            self.assertEqual(1, styles.gc_styles(self.con), "the night drops the one with the password")
            self.con.commit()
        self.assertNotIn("s3cret", "".join(self.kept().values()))

    def test_one_that_two_websites_show_changes_only_for_the_one_it_has_the_password_of(self):
        """Its copy without the password, which no visit had, is kept with the replay that shows it."""
        signed = sheet(OPENED, self.long)
        self.shop("elsewhere", signed, href="https://other.example/")
        self.shop("shop", signed, at=T0 + 1)
        self.assertEqual(1, replay_cleanup.Cleanup().step(NOW)["masked"])
        self.assertEqual(([signed], [sheet(PLAIN, self.long)]), (self.shown("elsewhere"), self.shown("shop")))

    def test_one_that_is_gone_or_damaged_keeps_no_visit_from_being_cleaned(self):
        for sid, damage in (("gone", "DELETE FROM styles"), ("damaged", "UPDATE styles SET body=x'00'")):
            with self.subTest(sid):
                events = [meta(at=T0), dict(snapshot(element(2, "style", {"_cssText": sheet(OPENED, self.long)}),
                                                     element(3, "input", {"type": "hidden", "value": "token"})),
                                            timestamp=T0 + 1)]
                self.visit(sid, events)
                used = self.used(sid)
                self.con.execute(damage)
                self.con.commit()
                state = replay_cleanup.Cleanup().step(NOW)
                self.assertEqual([], state["failed"])
                self.assertEqual(used, self.used(sid))
                self.con.execute("INSERT OR REPLACE INTO styles(hash, body, codec, raw_bytes, created_ms) VALUES"
                                 "(?,?,?,?,?)", (*used, *styles._compressed(b"x", SETTINGS), 1, T0))
                self.con.commit()
                self.assertEqual("*" * len("token"), self.played(sid)[1][2]["data"]["node"]["childNodes"][1][
                    "attributes"]["value"])
                store.set_setting(self.con, replay_cleanup.KEY, None, NOW)
                self.con.execute("DELETE FROM sessions")
                self.con.commit()


class Text(unittest.TestCase):
    def test_the_count_is_of_the_addresses_changed(self):
        self.assertEqual((f"{PLAIN}/a {PLAIN}/b", 2), without_sign_in(f"{OPENED}/a {OPENED}/b", SITE))
        self.assertEqual(("//x@y", 0), without_sign_in("//x@y", SITE))

    def test_so_it_is_where_another_address_carries_it_percent_encoded(self):
        """As that of a picture does that tells an ad network of the visit; its own parameters stay."""
        for written in (lambda text: quote(text, safe=""), lambda text: quote(text, safe="").lower()):
            with self.subTest(written("//")):
                picture = "https://ads.example/pixel?page={}&size=1x1 //x@y"
                self.assertEqual((picture.format(written(f"{PLAIN}/a?b=1")), 1),
                                 without_sign_in(picture.format(written(f"{OPENED}/a?b=1")), SITE))
        for other in ("//ads.example/%2F%2Fx%40y",
                      *(quote(f"{OPENED}{more}/", safe="") for more in (".example", "x", "-x", ":8"))):
            self.assertEqual((other, 0), without_sign_in(other, SITE))


class Elsewhere(Store):
    """Where no event of the replay tells the page's host. Chrome and Firefox name a script of the page by its address
    with the name and the password too (cake.js takes them out since 0.6.9: C.traced)."""
    maxDiff = None

    def signals(self, errors, told, replay=None):
        masker = Masker(addresses=told)
        if replay:
            masker.line(json.dumps(meta(replay)), [], "pv")
        return json.loads(masker.signals(json.dumps(environment("auto", errorStack=errors)), "pv"))["errorStack"]

    def test_a_replay_without_the_meta_event_goes_by_the_hosts_that_the_uploads_tell(self):
        """The part of a visit with the page's Meta event may be freed for space, before the collector cut the visit and
        the page went on: the uploads still tell its address, as location gives it, without the name and the password."""
        signed = own(SECRET).replace("://", f"://{SIGN_IN}@")
        for told in ([own(SECRET)], [f"{PLAIN}/", own(HIDDEN)], ["https://other.example/", own(SECRET)]):
            with self.subTest(told=told):
                self.assertEqual(page(own(HIDDEN)), masked(page(signed), Masker(addresses=told))[0])

    def test_a_stack_trace_loses_them_without_a_replay_and_where_it_was_cut(self):
        """The replay that tells the page's host may be freed for space, and cake.js 0.6.8 cut a stack where
        stack_chars ended, in a host too."""
        whole = stack(own(SECRET).replace("://", f"://{SIGN_IN}@"))
        cut = whole[:whole.rindex(f"{SIGN_IN}@") + len(f"{SIGN_IN}@sh")]
        for replay in (None, own(SECRET)):
            for errors, wanted in ((whole, traced(stack(own(SECRET)))), (cut, None)):
                with self.subTest(replay=replay, cut=wanted is None):
                    kept = self.signals(errors, [own(SECRET)], replay)
                    self.assertNotIn(SIGN_IN, kept)
                    self.assertNotIn(SECRET, kept)
                    if wanted:
                        self.assertEqual(wanted, kept)
        plain = f"{PLAIN}/cart?page=2"
        self.assertEqual(stack(plain), self.signals(stack(plain.replace("://", f"://{SIGN_IN}@")), [plain]),
                         "nor need the page have a secret in its address")

    def test_so_does_each_one_stored(self):
        signed = own(SECRET).replace("://", f"://{SIGN_IN}@")
        for sid, at in (("shown", T0), ("freed", T0 + 100)):
            self.visit(sid, [meta(own(SECRET), at), dict(snapshot(), timestamp=at + 1)])
            self.con.execute("INSERT INTO batches(session_id, pv, seq, recv_ms, url, n_rrweb, n_raw, n_env) "
                             "VALUES(?, 'pv', 0, ?, ?, 2, 0, 0)", (sid, at, own(SECRET)))
            streams.append(self.con, sid, "env", [(at + 2, environment("auto", at + 2, errorStack=stack(signed)),
                                                   "pv")], at + 2)
            streams.seal(self.con, at + 2, force=True)
        streams.drop_replay(self.con, "freed")
        self.con.commit()
        state = replay_cleanup.Cleanup().step(NOW)
        self.assertEqual((2, 2, []), (state["sessions"], state["masked"], state["failed"]))
        for sid in ("shown", "freed"):
            events = [json.loads(text) for _, _, text in streams.read_events(self.con, sid, ["env"])]
            self.assertEqual([traced(stack(own(SECRET)))], [each["errorStack"] for each in events], sid)


if __name__ == "__main__":
    unittest.main()
