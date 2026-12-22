"""The tokens in the addresses of links, forms and frames, masked in the replays stored before 0.6.9 as cake.js masks
them since: agentcake/replay_rules.py, by the names in agentcake/data/privacy.json (token_parameter).

    python3 -I -m unittest discover -s tests -p test_replay_links.py -v      (from the AgentCake folder)

tests/fixtures/link_addresses.json has the addresses. tests/browser/test_own_site_link_tokens.py goes through the same
ones with cake.js, so the two can't differ.
"""
import json
import os
import re
import sys
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(os.path.dirname(TESTS), "agentcake", "static")
sys.path.insert(0, os.path.dirname(TESTS))
from agentcake.datafiles import load  # noqa: E402
from agentcake.replay_mask import Masker  # noqa: E402

SECRET = "zq4j2-0xT7/kW+e="  # as tokens are written: base64's signs too
DOCUMENT, ELEMENT, TEXT = 0, 2, 3  # rrweb's node types
SNAPSHOT, INCREMENTAL, META, MUTATION = 2, 3, 4, 0  # rrweb's events
FRAMED = "rr_src"  # where rrweb records the address of an iframe that it can't look into; it leaves out that of others


def addresses():
    """(as the page has them, as the replay may hold them)"""
    with open(os.path.join(TESTS, "fixtures", "link_addresses.json"), encoding="utf-8") as f:
        rows = json.load(f)["addresses"]
    return [row.replace("{}", SECRET) for row in rows], [row.replace("{}", "*" * len(SECRET)) for row in rows]


def element(node, tag, attributes, *children):
    return {"type": ELEMENT, "tagName": tag, "attributes": attributes, "childNodes": list(children), "id": node}


def kept(*events):
    """(the events as the cleaning keeps them, how many places it changed)"""
    masker = Masker()
    return [json.loads(masker.line(json.dumps(event), [], "pv")[0]) for event in events], masker.places


def snapshot(*children):
    return {"type": SNAPSHOT, "data": {"node": {"type": DOCUMENT, "childNodes": list(children), "id": 1}}}


def attributes_of(event):
    return [child["attributes"] for child in event["data"]["node"]["childNodes"]]


def mutation(**what):
    return {"type": INCREMENTAL, "data": {"source": MUTATION, **what}}


class Links(unittest.TestCase):
    maxDiff = None

    def in_links(self, rows, name="href", tag="a"):
        """The rows as a snapshot of links with these addresses has them after the cleaning."""
        links = [element(node, tag, {name: row}) for node, row in enumerate(rows, 2)]
        return [each[name] for each in attributes_of(kept(snapshot(*links))[0][0])]

    def test_a_token_in_a_links_address_is_masked_and_the_rest_of_the_address_stays(self):
        given, wanted = addresses()
        self.assertEqual(wanted, self.in_links(given))
        self.assertEqual(wanted, self.in_links(given, tag="area"))
        self.assertEqual(wanted, self.in_links(given, name="xlink:href"))  # a link in an SVG picture
        self.assertEqual(wanted, self.in_links(given, name="action", tag="form"))  # it often repeats the page's own
        self.assertEqual(wanted, self.in_links(given, name="formaction", tag="button"))  # where this button sends it
        self.assertEqual(wanted, self.in_links(given, name="formaction", tag="input"))
        self.assertEqual(wanted, self.in_links(given, name=FRAMED, tag="iframe"))
        self.assertEqual(wanted, self.in_links(given, name="src", tag="iframe"))
        self.assertEqual(wanted, self.in_links(given, name="src", tag="frame"))

    def test_so_is_one_in_a_link_or_a_frame_that_appears_or_changes_later(self):
        given, wanted = addresses()
        for tag, name in (("a", "href"), ("iframe", FRAMED)):
            page = snapshot(element(2, "div", {}), element(3, tag, {name: "/"}))
            events, _ = kept(page,
                             mutation(adds=[{"parentId": 2, "nextId": None, "node": element(node, tag, {name: row})}
                                            for node, row in enumerate(given, 4)]),
                             *[mutation(attributes=[{"id": 3, "attributes": {name: row}}]) for row in given])
            with self.subTest(tag=tag):
                self.assertEqual(wanted, [add["node"]["attributes"][name] for add in events[1]["data"]["adds"]])
                self.assertEqual(wanted, [event["data"]["attributes"][0]["attributes"][name] for event in events[2:]])

    def test_a_replay_shows_the_same_without_the_address_of_a_frame_as_the_player_never_reads_it(self):
        for name, has_it in (("rrweb-record.min.js", True), ("rrweb-player.umd.cjs", False)):
            with open(os.path.join(STATIC, name), encoding="utf-8") as f:
                self.assertEqual(has_it, FRAMED in f.read(), name)

    def test_so_is_one_in_the_pages_own_address_which_ends_before_the_fragment(self):
        """Its path stays whole, as in the upload's (tests/test_upload.py)."""
        for row, masked in zip(*addresses()):
            path = re.match("[^?#]*", row)[0]
            wanted = path + masked[len(path):].partition("#")[0]
            page = {"type": META, "data": {"href": row, "width": 1280, "height": 900}}
            self.assertEqual([dict(page, data=dict(page["data"], href=wanted))], kept(page)[0])

    def test_masking_again_changes_nothing(self):
        _, wanted = addresses()
        page = snapshot(*[element(node, "a", {"href": row}) for node, row in enumerate(wanted, 2)])
        self.assertEqual(([page], 0), kept(page))

    def test_what_the_dashboard_reads_of_an_address_to_tell_where_a_visit_came_from_stays(self):
        source = load("data/cakejs.json")["script"]["source"]
        rows = [f"https://shop.example/?{name}={SECRET}" for name in source["campaign"] + source["click_ids"]]
        self.assertGreater(len(rows), 10)
        self.assertEqual(rows, self.in_links(rows))

    def test_the_address_of_a_picture_stays_whole_as_the_picture_needs_it(self):
        given, _ = addresses()
        for tag, name in (("img", "src"), ("source", "srcset"), ("image", "href"), ("link", "href")):
            with self.subTest(tag=tag):
                self.assertEqual(given, self.in_links(given, name=name, tag=tag))

    def test_so_does_what_a_link_shows(self):
        shown = {"title": f"token={SECRET}", "class": "key=1", "aria-label": "Your code"}
        page = snapshot(element(2, "a", shown, {"type": TEXT, "textContent": f"?token={SECRET}", "id": 3}))
        self.assertEqual(([page], 0), kept(page))

    def test_a_link_in_the_head_is_masked_when_it_names_another_page(self):
        """The same page in another language, for phones, or its usual address: sites write the parameters of the page's
        own address into it. A style sheet's stays whole: a site may not give it without them."""
        given, wanted = addresses()
        for rel, is_masked in (("canonical", True), ("alternate", True), ("Alternate", True), ("amphtml", True),
                               ("shortlink", True), ("next", True), ("prev", True), ("stylesheet", False),
                               ("alternate stylesheet", False), ("preload", False), ("icon", False)):
            page = snapshot(*[element(node, "link", {"rel": rel, "href": row}) for node, row in enumerate(given, 3)],
                            element(2, "link", {"rel": rel, "href": "/"}))
            events, _ = kept(page, *[mutation(attributes=[{"id": 2, "attributes": {"href": row}}]) for row in given])
            with self.subTest(rel=rel):
                rows = wanted if is_masked else given
                self.assertEqual([*rows, "/"], [each["href"] for each in attributes_of(events[0])])
                self.assertEqual(rows, [event["data"]["attributes"][0]["attributes"]["href"] for event in events[1:]])

    def test_what_a_link_holds_for_the_pages_scripts_is_gone_whatever_address_is_in_it(self):
        """JSON with a part masked is no JSON any more: it would stay, and all else in it."""
        state = {"email": "secret", "next": f"/x?token={SECRET}"}
        for text in (json.dumps(state), json.dumps({**state, "long": "x" * 2000}), "shop/cart::" + json.dumps(state),
                     json.dumps([{"next": f"/x?token={SECRET}"}, "secret"])):
            for tag in ("a", "area", "form", "iframe"):
                with self.subTest(tag=tag, text=text[:60]):
                    self.assertEqual([""], self.in_links([text], name="data-state", tag=tag))

    def test_a_file_that_a_link_holds_is_gone_at_once_however_long_it_is(self):
        """A page that makes a file for download puts the whole of it in a link: it isn't searched for secrets."""
        started = time.process_time()
        file = "data:text/csv;charset=utf-8," + "R-4012%2Cred%20roses%0A" * 250_000
        self.assertEqual(["data:"], self.in_links([file]))
        self.assertLess(time.process_time() - started, 2)  # searched, it takes more than 4 seconds

    def test_a_made_up_address_of_any_length_takes_no_longer_than_its_length(self):
        for part in ("token", "token=", "token" + "." * 41, "%25", "?a=", "_sig"):
            started = time.process_time()
            self.in_links(["https://shop.example/?" + part * (200_000 // len(part))])
            self.assertLess(time.process_time() - started, 10, part)  # each takes half a second at most


if __name__ == "__main__":
    unittest.main()
