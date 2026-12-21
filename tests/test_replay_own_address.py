"""The secrets in a page's own address, masked wherever a replay stored before 0.6.9 tells that address, and in the
stack traces of the environment records: agentcake/own_address.py, replay_mask.py, and replay_cleanup.py, which keeps
a changed stylesheet as another one.

    python3 -I -m unittest discover -s tests -p test_replay_own_address.py -v      (from the AgentCake folder)

rrweb tells each address of a replay whole. Where the page has only # or a relative one, what it adds is the address of
the document: of a picture that is yet to come (`<img src="#">`), of the colors that an SVG gradient takes from another,
and in a style up to the last slash, which may be one in the query string.
"""
import json
import os
import sys
import time
import re
import unittest
from urllib.parse import quote, quote_plus

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import replay_cleanup, store, streams, styles  # noqa: E402
from agentcake.detect import hook_frames  # noqa: E402
from agentcake.replay_mask import Masker  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402
from test_replay_cleanup import NOW, T0, Store  # noqa: E402
from test_replay_mask import add, element, masked, mutation, snapshot, word  # noqa: E402

SITE = "https://shop.example:8443"
SECRET = "zq4j2-0xT7_kW+e="  # as tokens are written: base64's signs too
HIDDEN = "*" * len(SECRET)
PLAIN = f"{SITE}/cart?page=2&next=/orders/7"


def own(secret, page="/account/welcome(1)"):
    """A page's address with tokens, one before a parameter with slashes in it and one after."""
    return f"{SITE}{page}?lang=en&token={secret}&next=/orders/7&reset_key={secret}"


def in_style(address, relative):
    """As rrweb makes a relative address in a style whole by the document's: it leaves out what follows the last slash
    of that, though it be in the query string."""
    return f"{address.rpartition('/')[0]}/{relative}"


def meta(href, at=1):
    return {"type": 4, "timestamp": at, "data": {"href": href, "width": 800, "height": 600}}


def rules(address, more=0):
    """The text of a stylesheet that names two pictures and an SVG filter."""
    return (f'.a {{ background: url("{in_style(address, "images/a.png")}") center; color: red; }} '
            f'.b {{ background-image: url("{in_style(address, "b.png")}"), url("{SITE}/c.png?token=c"); }} '
            f'.c {{ filter: url("{in_style(address, "#soft")}"); }}' + "".join(f" .d{n} {{ top: 0; }}"
                                                                          for n in range(more)))


def page(address):
    """What rrweb told of a page in the places where it makes an address whole, as it opens and later."""
    style = f"fill:url({in_style(address, '#red')});stroke:blue; background: url('{in_style(address, 'a.png')}') top"
    sheet = element(20, "style", {"_cssText": rules(address)}, [word(21, rules(address))])
    return [snapshot(
        element(2, "img", {"src": f"{address}#", "srcset": f"{address}# 1x, {SITE}/b.png 2x", "alt": "Roses"}),
        element(3, "img", {"srcset": f"{address}#, {SITE}/b.png"}), element(4, "video", {"src": f"{address}#"}),
        element(5, "link", {"rel": "icon", "href": f"{address}#"}), element(6, "table", {"background": f"{address}#"}),
        element(7, "lineargradient", {"href": f"{address}#red"}, isSVG=True),
        element(8, "textpath", {"href": f"{address}#wave"}, isSVG=True),
        element(9, "image", {"href": f"{address}#"}, isSVG=True), element(10, "object", {"data": f"{address}#"}),
        element(11, "p", {"style": style}, [word(12, f"Your own link is {address}, or ask us (see {address}) again")]),
        sheet),
        mutation(adds=[add(1, element(30, "img", {"src": f"{address}#"})), add(1, element(31, "i", {"style": style}))],
                 attributes=[{"id": 2, "attributes": {"src": f"{address}#"}},
                             {"id": 11, "attributes": {"style": style}},
                             {"id": 11, "attributes": {"style": {"fill": f'url("{in_style(address, "#red")}")'}}}],
                 texts=[{"id": 21, "value": rules(address)}]),
        {"type": 3, "timestamp": 3, "data": {"source": 8, "id": 20, "adds": [{"rule": rules(address), "index": 0}]}}]


class OwnAddress(unittest.TestCase):
    """In the events, a stylesheet still in them."""
    maxDiff = None

    def test_its_secrets_go_wherever_it_stands_and_nothing_else_changes(self):
        kept, places = masked([meta(own(SECRET)), *page(own(SECRET))])
        self.assertEqual([meta(own(HIDDEN)), *page(own(HIDDEN))], kept)
        self.assertGreater(places, 20)
        self.assertEqual((kept, 0), masked(kept), "masking it again changes nothing")

    def test_so_they_do_when_only_the_uploads_tell_the_address(self):
        """A page goes on to another address without a Meta event, and url_cleanup.py masked the uploads' before."""
        for told in (own(SECRET), own(HIDDEN), own(HIDDEN) + "&then=" + "x" * 50):
            masker = Masker(addresses=[None, "", f"{SITE}/", "about:blank", told])
            self.assertEqual(page(own(HIDDEN)), masked(page(own(SECRET)), masker)[0])

    def test_so_they_do_when_the_events_tell_the_address_masked(self):
        self.assertEqual(page(own(HIDDEN)), masked([meta(own(HIDDEN)), *page(own(SECRET))])[0][1:])

    def test_so_they_do_after_the_page_went_on_to_another_address(self):
        first, then = own(SECRET, "/first"), own(SECRET, "/then")
        kept = masked([meta(first), *page(first), meta(then), *page(then), *page(first)])[0]
        self.assertNotIn(SECRET, json.dumps(kept))

    def test_with_the_name_and_the_password_the_page_was_opened_with_both_go(self):
        signed = own(SECRET).replace("://", "://staff:s3cret@")
        self.assertEqual(page(own(HIDDEN)), masked([meta(own(SECRET)), *page(signed)])[0][1:])
        self.assertEqual(page(own(HIDDEN)), masked([meta(signed), *page(signed)])[0][1:])

    def test_a_page_without_a_secret_in_its_address_stays_as_it_is(self):
        for address in (PLAIN, f"{SITE}/cart", f"{SITE}/token=abc/cart?page=2"):
            events = [meta(address), *page(address)]
            self.assertEqual((events, 0), masked(events, Masker(addresses=[address])))

    def test_any_other_address_stays_as_it_is(self):
        """A picture needs all of its address to be shown."""
        page_of = own(SECRET)
        events = [snapshot(*[element(node, "img", {"src": src}) for node, src in enumerate((
            f"{SITE}/picture?token={SECRET}", f"{SITE}/account/welcome(1)/?token={SECRET}",
            f"{SITE}/account/welcome(1).png?token={SECRET}", f"https://cdn.example/account/welcome(1)?token={SECRET}",
            f"{SITE}/sprite.svg?hash={SECRET}#icon", f"/account/welcome(1)?token={SECRET}"), 2)],
            element(10, "use", {"href": f"{SITE}/icons.svg?hash={SECRET}#cart"}, isSVG=True),
            element(11, "image", {"href": f"{SITE}/more.svg?hash={SECRET}#cart"}, isSVG=True),
            element(13, "link", {"rel": "icon", "href": f"{SITE}/one.svg?hash={SECRET}#cart"}),
            element(12, "p", {"style": f"background: url({SITE}/icons.svg?hash={SECRET}#cart)"}))]
        self.assertEqual((events, 0), masked(events, Masker(addresses=[page_of])))

    def test_an_address_within_another_is_found_too(self):
        def shown(secret):
            return [snapshot(element(2, "img", {"src": f"https://cdn.example/200x200?of={own(secret)}"}),
                             element(3, "p", {"style": f"background:url(https://cdn.example/a.png),"
                                                       f"url({own(secret)})"}))]
        self.assertEqual(shown(HIDDEN), masked(shown(SECRET), Masker(addresses=[own(SECRET)]))[0])

    def test_it_is_found_however_it_is_encoded_in_the_address_of_a_picture(self):
        """As an ad service's script puts it in a page (Microsoft's: &p=https%3A%2F%2F...). What follows there stays."""
        def once(text):
            return quote(text, safe="-_.!~*'()")  # as encodeURIComponent does
        ways = {"once": once, "as a form does": quote_plus,
                "in lower case": lambda text: re.sub("%[0-9A-F]{2}", lambda found: found[0].lower(), once(text)),
                "twice": lambda text: once(once(text)),
                "from the ? on": lambda text: text.partition("?")[0] + once("?" + text.partition("?")[2])}
        for way, encoded in ways.items():
            told = encoded(own(SECRET, "/caf%C3%A9/welcome(1)"))
            events = [snapshot(element(2, "img", {"src": f"https://ads.example/0?ti=7&p={told}&sid=4f2a&r=&lt=12"}),
                               element(3, "p", {"style": f"background:url(https://ads.example/0?p={told});color:red"}))]
            with self.subTest(way=way):
                kept, places = masked(events, Masker(addresses=[own(SECRET, "/caf%C3%A9/welcome(1)")]))
                picture, style = [node["attributes"] for node in kept[0]["data"]["node"]["childNodes"]]
                self.assertEqual(2, places)
                self.assertNotIn(encoded(SECRET), json.dumps(kept))
                # Only an address encoded from its start on is known to be carried: else the rest goes too, as in JS.
                self.assertRegex(picture["src"],
                                 r"^https://ads\.example/0\?ti=7&p=http.*lang.*token.*\*&sid=(4f2a|\*{4})&r=&lt=12$")
                self.assertRegex(style["style"], r"^background:url\(https://ads\.example/0\?p=http.*\*\);color:red$")
                self.assertEqual((kept, 0), masked(kept, Masker(addresses=[own(HIDDEN, "/caf%C3%A9/welcome(1)")])))

    def test_so_they_do_when_only_what_follows_the_hash_has_a_secret(self):
        for address in (f"{SITE}/cb?ref=mail#access_token={SECRET}", f"{SITE}/cb#access_token={SECRET}&state=4"):
            shown = [snapshot(element(2, "p", {}, [word(3, f"Your link: {address}, then")]),
                              element(4, "img", {"src": f"https://ads.example/0?p={quote(address, safe='')}&r=1"}))]
            with self.subTest(address=address):
                kept = masked([meta(address), *shown])[0]
                self.assertNotIn(SECRET, json.dumps(kept))
                self.assertIn(", then", json.dumps(kept))
                self.assertIn("&r=1", json.dumps(kept))

    def test_a_bracket_that_the_address_opens_and_closes_does_not_end_it(self):
        address = f"{SITE}/a?q=f(x)&token={SECRET}"
        events = [meta(address), snapshot(element(2, "p", {"style": f"fill:url({address}#colors);stroke:blue"},
                                                  [word(3, f"see {address}, then")]))]
        kept = masked(events)[0]
        self.assertNotIn(SECRET, json.dumps(kept))
        self.assertEqual(f"fill:url({SITE}/a?q=f(x)&token={HIDDEN}#colors);stroke:blue",
                         kept[1]["data"]["node"]["childNodes"][0]["attributes"]["style"])

    def test_a_secret_with_a_bracket_goes_whole_where_a_quote_ends_the_address(self):
        secret = "ab)cd"
        for before, after in (('url("', '") top'), ("url('", "') top"), ("", "")):
            events = [snapshot(element(2, "p", {"style": f"{before}{SITE}/x?token={secret}{after}"}))]
            kept = masked(events, Masker(addresses=[f"{SITE}/x?token={secret}"]))[0]
            self.assertNotIn("cd", json.dumps(kept))
            self.assertTrue(kept[0]["data"]["node"]["childNodes"][0]["attributes"]["style"].endswith(after))

    def test_of_a_secret_with_a_slash_neither_part_is_left(self):
        """In a style rrweb leaves out what follows the slash: the first half of a token stood there."""
        address = f"{SITE}/x?token=ab12cd34/ef56gh78"
        kept = json.dumps(masked([meta(address), *page(address)])[0])
        self.assertNotIn("ab12cd34", kept)
        self.assertNotIn("ef56gh78", kept)

    def test_each_takes_no_longer_than_the_text(self):
        """However many addresses a visit had, and whatever a page makes of its own."""
        many = [f"{SITE}/{number}?token=x" for number in range(20_000)]
        for text in (" ".join(many), "https://" * 100_000, f"{SITE}/1?" * 40_000, f"{SITE}/1?token=" * 30_000,
                     "https://" + "?" * 800_000, "https://" + "%3F" * 250_000, "https%" + "25" * 400_000 + "3A",
                     "%" + "25" * 400_000 + "3F", "https://" + "%25" * 100_000 + "?" * 100_000):
            masker, started = Masker(addresses=many), time.process_time()
            masker.line(json.dumps(snapshot(word(2, text))), [], "pv")
            self.assertLess(time.process_time() - started, 10, text[:40])


class Frames(unittest.TestCase):
    """A frame of the same site, whose own address the replay doesn't tell."""

    def events(self, secret, *known):
        """A page without a secret in its address, then what rrweb told of the frame in it."""
        address = own(secret, "/pay")
        frame = {"type": 0, "id": 40, "childNodes": [
            element(41, "style", {"_cssText": rules(address)}),
            element(42, "p", {"style": f"fill:url({in_style(address, '#red')})"}),
            *(element(50 + number, tag, {name: f"{address}{end}"}) for number, (tag, name, end) in enumerate(known))]}
        return [meta(PLAIN), snapshot(element(2, "iframe")), mutation(adds=[add(2, frame)], isAttachIframe=True),
                mutation(attributes=[{"id": 42, "attributes": {"style": f"fill:url({in_style(address, '#blue')})"}}])]

    def test_it_is_known_by_what_the_frame_has_only_a_fragment_for(self):
        for known in (("a", "href", "#"), ("a", "href", "#top"), ("area", "href", "#top"), ("img", "src", "#"),
                      ("lineargradient", "href", "#red"), ("textpath", "href", "#wave"), ("link", "href", "#"),
                      ("image", "href", "#"), ("table", "background", "#")):
            with self.subTest(known=known):
                kept = masked(self.events(SECRET, known))[0]
                self.assertEqual(self.events(HIDDEN, known), kept)
                self.assertEqual((kept, 0), masked(kept), "masking it again changes nothing")

    def test_without_any_it_stays_as_changelog_says(self):
        events = self.events(SECRET)
        self.assertEqual((events, 0), masked(events))


def environment(kind, at=4, **fields):
    """An environment record (cake.js's x stream), as stored."""
    return {"t": at, "ty": kind, **fields}


def stack(address, between="\n"):
    """As Chrome writes one, and Firefox, where a script of the page itself, which wraps the timers, is on it; a
    lookup's, as cake.js keeps it, has " | " between its frames."""
    return between.join(("TypeError: Cannot read properties of null (reading '0')",
                         f"    at F ({SITE}/cake/cake.js:146:4278)",
                         f"    at watched ({address}:12:34)", f"    at {address}:3:9", f"watched@{address}:12:34",
                         "    at evaluate (pptr:evaluate;Page.evaluate:1:9)",
                         "    at UtilityScript.evaluate (<anonymous>:2:3)"))


def traced(trace, between="\n"):
    """A stack trace of own(SECRET)'s frames as cake.js keeps it (C.traced): the last secret of a frame's address runs
    on to the end of the frame, its line and its column too, and is masked so far."""
    def frame(text):
        at = text.rfind(SECRET)
        return text if at < 0 else (text[:at] + "*" * (len(text) - at)).replace(SECRET, HIDDEN)
    return between.join(frame(each) for each in trace.split(between))


class Traces(unittest.TestCase):
    """The stack traces that the environment records keep: what the page's rules read in them stays."""

    def signals(self, record, masker=None, address=None):
        """(the record as it is kept, in how many places it changed)"""
        masker = masker or Masker()
        if address:
            masker.line(json.dumps(meta(address)), [], "pv")
        before = masker.places
        return json.loads(masker.signals(json.dumps(record), "pv")), masker.places - before

    def test_the_secrets_go_as_cake_js_masks_them(self):
        """A secret that runs on to the end of a frame takes its line and its column with it, as in cake.js's; what
        follows a # goes, up to them. The rest of the record goes without the page's secrets, as cake.js sends it."""
        hashed = f"{SITE}/cb?ref=mail#access_token={SECRET}"
        for address, kept_one in ((own(SECRET), traced), (hashed, lambda trace, between="\n": trace.replace(
                f"#access_token={SECRET}", ""))):
            hits = [{"fn": "querySelector", "arg": "#cart", "t": 9, "pptr": True, "stack": stack(address, " | ")}]
            records = [environment("auto", errorStack=stack(address), docInterception={"a": address}),
                       environment("globals", globalsAtEnd={}, hookHits=hits)]
            for record in records:
                with self.subTest(address=address, kind=record["ty"]):
                    kept, places = self.signals(record, address=address)
                    wanted = json.loads(json.dumps(record))
                    if record["ty"] == "auto":  # the rest of it as cake.js sends each record (C.push)
                        wanted["errorStack"] = kept_one(stack(address))
                        wanted["docInterception"]["a"] = address.replace(SECRET, HIDDEN)
                    else:
                        wanted["hookHits"][0]["stack"] = kept_one(stack(address, " | "), " | ")
                    self.assertEqual((wanted, 2 if record["ty"] == "auto" else 1), (kept, places))
                    self.assertNotIn(SECRET, json.dumps(kept["errorStack" if "errorStack" in kept else "hookHits"]))

    def test_a_secret_after_the_hash_goes_too_where_no_stored_address_has_the_hash(self):
        """Firefox names a script of the page by the address the page was opened with, # and all. cake.js 0.6.8 sent
        the page's without it (location.origin + pathname + search), and a page that took the token out of its address
        (history.replaceState) has none in its Meta event either. A stack names nothing but scripts: the secrets of each
        address in it go, as cake.js masks them since 0.6.9 (C.traced)."""
        told, gone = f"{SITE}/cb?ref=mail", f"#access_token={SECRET}&state=1"
        firefox = f"watched@{told}{gone}:12:34\n@{told}{gone}:3:9\n"
        for replay in (None, told):
            with self.subTest(replay=replay):
                kept, places = self.signals(environment("auto", errorStack=firefox), Masker(addresses=[told]), replay)
                self.assertEqual((firefox.replace(gone, ""), 1), (kept["errorStack"], places))
        other = f"    at F ({SITE}/cake/cake.js?key={SECRET}:146:4278)\n    at G (https://cdn.example/a.js?sig={SECRET}:3:5)"
        kept, _ = self.signals(environment("auto", errorStack=other), Masker())
        self.assertEqual(traced(other), kept["errorStack"], "nor need it be the page's")

    def test_a_bracket_in_the_query_does_not_end_the_address_of_a_frame(self):
        """A frame names a script's address up to its line and column: a ) in its query is the address's own. cake.js
        masks a stack's lines whole since 0.6.9 (C.traced)."""
        address = f"{SITE}/cb?ref=a)b&token={SECRET}"
        for frame in (f"    at watched ({address}:12:34)", f"watched@{address}:12:34", f"    at {address}:3:9"):
            with self.subTest(frame=frame):
                kept, _ = self.signals(environment("auto", errorStack=frame), Masker(addresses=[address]))
                self.assertEqual(traced(frame), kept["errorStack"])
                self.assertIn("?ref=a)b&token=*", kept["errorStack"])

    def test_what_the_rules_read_in_a_stack_stays(self):
        hits = [{"fn": "querySelector", "stack": stack(own(SECRET), " | ")}]
        kept, _ = self.signals(environment("globals", hookHits=hits), address=own(SECRET))
        before, after = (hook_frames.frames(each[0]["stack"]) for each in (hits, kept["hookHits"]))
        self.assertEqual(before, after)
        self.assertTrue(after and all(after.values()), after)

    def test_a_record_without_the_secrets_stays_as_it_is(self):
        masker, plain = Masker(addresses=[own(SECRET)]), environment("auto", errorStack=stack(PLAIN))
        for record in (plain, environment("page", p="/cart"), environment("auto", errorStack=7), ["auto"]):
            self.assertEqual(json.dumps(record), masker.signals(json.dumps(record), "pv"))
        self.assertEqual("{not json", masker.signals("{not json", "pv"))
        self.assertEqual(0, masker.places)


class Stylesheets(Store):
    """Those kept apart, once for every visit (styles.py)."""

    def setUp(self):
        super().setUp()
        self.long = SETTINGS["css_min_length"]

    def shop(self, sid, address, *sheets, at=T0, told=None):
        sheets = [element(number, "style", {"_cssText": text}) for number, text in enumerate(sheets, 2)]
        self.visit(sid, [meta(address, at), dict(snapshot(*sheets), timestamp=at + 1)])
        for seq, url in enumerate(told or ()):
            self.con.execute("INSERT INTO batches(session_id, pv, seq, recv_ms, url, n_rrweb, n_raw, n_env) "
                             "VALUES(?, 'pv', ?, ?, ?, 2, 0, 0)", (sid, seq, at, url))
        self.con.commit()

    def shown(self, sid):
        nodes = self.played(sid)[1][2]["data"]["node"]["childNodes"]
        return [node["attributes"]["_cssText"] for node in nodes]

    def kept(self):
        return {digest: styles.Lookup(styles.fetch(self.con, [digest]))(digest)
                for (digest,) in self.con.execute("SELECT hash FROM styles")}

    def test_one_with_the_secret_is_kept_without_it_for_each_visit_that_shows_it(self):
        signed, hidden, other = rules(own(SECRET), self.long), rules(own(HIDDEN), self.long), rules(PLAIN, self.long)
        self.shop("first", own(SECRET), signed, other)
        self.shop("second", own(SECRET), signed, at=T0 + 1)
        self.shop("plain", PLAIN, other, at=T0 + 2)
        chunks = self.chunks("plain")
        state = replay_cleanup.Cleanup().step(NOW)
        self.assertEqual((3, 2, []), (state["sessions"], state["masked"], state["failed"]))
        shown = [self.shown(sid) for sid in ("first", "second", "plain")]
        self.assertEqual([[hidden, other], [hidden], [other]], shown)
        self.assertEqual(chunks, self.chunks("plain"), "nothing to change there")
        with store.LOCK:
            self.assertEqual(1, styles.gc_styles(self.con), "the night drops the one with the secret")
            self.con.commit()
        self.assertNotIn(SECRET, "".join(self.kept().values()))

    def test_so_does_the_address_from_before_the_visit_went_on_as_another_one(self):
        """The page stays open when window.cake.reset() ends the visit, and it may show a picture from before."""
        first, then = own(SECRET, "/first"), own(SECRET, "/then")
        self.shop("before", first, told=[first])
        self.shop("after", then, at=T0 + 10)
        self.visit("after", [dict(snapshot(element(2, "img", {"src": f"{first}#"})), timestamp=T0 + 20)])
        self.con.execute("INSERT INTO batches(session_id, pv, seq, recv_ms, url, n_rrweb, n_raw, n_env) "
                         "VALUES('after', 'pv', 1, ?, ?, 2, 0, 0)", (T0 + 10, then))
        self.con.commit()
        replay_cleanup.Cleanup().step(NOW)
        self.assert_cleaned("before", "after", word=SECRET)

    def test_the_stack_traces_go_with_the_replay_and_without_one(self):
        """A replay freed for space (space.py) leaves the session's environment records."""
        for sid, at in (("shown", T0), ("freed", T0 + 100)):
            self.shop(sid, own(SECRET), "", at=at, told=[own(SECRET)])
            streams.append(self.con, sid, "env", [(at + 2, environment("auto", at + 2, errorStack=stack(own(SECRET))),
                                                   "pv")], at + 2)
            streams.seal(self.con, at + 2, force=True)
        streams.drop_replay(self.con, "freed")
        self.con.commit()
        state = replay_cleanup.Cleanup().step(NOW)
        self.assertEqual((2, 2, []), (state["sessions"], state["masked"], state["failed"]))
        for sid in ("shown", "freed"):
            events = [json.loads(text) for _, _, text in streams.read_events(self.con, sid, ["env"])]
            self.assertEqual([traced(stack(own(SECRET)))], [each["errorStack"] for each in events], sid)
        self.assert_cleaned("shown", word=SECRET)

    def test_the_address_that_only_an_upload_tells_counts_there_too(self):
        signed = rules(own(SECRET), self.long)
        self.shop("s", PLAIN, signed, told=[PLAIN, None, own(SECRET)])
        self.assertEqual(1, replay_cleanup.Cleanup().step(NOW)["masked"])
        self.assertEqual([rules(own(HIDDEN), self.long)], self.shown("s"))
        stored = [url for (url,) in self.con.execute("SELECT url FROM batches ORDER BY seq")]
        self.assertEqual([PLAIN, None, own(HIDDEN)], stored, "the upload's is masked before")


if __name__ == "__main__":
    unittest.main()
