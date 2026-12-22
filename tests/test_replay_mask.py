"""What an AgentCake before 0.6.9 recorded in replays though PRIVACY.md says it never does, masked in the stored events:
agentcake/replay_mask.py.

    python3 -I -m unittest discover -s tests -p test_replay_mask.py -v      (from the AgentCake folder)

tests/fixtures/replay_0_6_8/typed-values.json is what 0.6.8's cake.js recorded of tests/browser/pages/typed-values.html
in Chromium: the page holds a word of its own wherever 0.6.8 recorded one it should not have. Events made by hand, in
the shapes rrweb gives them, cover what that page has none of.
"""
import json
import os
import re
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import styles  # noqa: E402
from agentcake.replay_mask import Masker  # noqa: E402

RECORDED = os.path.join(TESTS, "fixtures", "replay_0_6_8", "typed-values.json")
PUBLIC = ("[public text]", "[public button]", "[slot public]")
PRIVATE = ("[hidden first]", "[hidden set]", "[hidden attribute]", "[hidden added]", "[box ticked]", "[box chosen]",
           "[file chosen]", "[text early]", "[text late]", "[search early]", "late@email.example", "[tel late]",
           "https://url-early.example", "[textarea early]", "[textarea late]", "8314159265", "3021-04-05", "3022-06",
           "3023-W07", "13:57:24.68", "3024-08-09T10:11", "[component first]", "[component set]", "[component added]",
           "address%20first", "address%20changed", "[pasted title]", "[pasted alt]", "[pasted image]", "pasted-link",
           "[slot private]", "[source private first]", "[noscript field first]", "[comment first]", "[comment set]",
           "[script set]", "[svg script first]", "[meta first]", "[meta added]", "[state first]", "[state set]",
           "[code first]", "[code added]", "[file first]", "[file set]")
SHOWN = r"\[(public|\w+ public|title|label|picture|image)\b[^]]*\]"  # the words the page shows, or its styles go by
NAMED = "[capitals password]"  # what a password field is called, in a page of XML
DOCUMENT, ELEMENT, TEXT = 0, 2, 3  # rrweb's node types
BOX = {"class": "x", "rr_width": "10px", "rr_height": "10px"}


def recorded():
    with open(RECORDED, encoding="utf-8") as f:
        return json.load(f)


def texts(events):
    return [json.dumps(event, separators=(",", ":"), ensure_ascii=False) for event in events]


def masked(events, masker=None):
    """(the events as they are kept, how many places changed)"""
    masker = masker or Masker()
    return [json.loads(masker.line(text, [], "pv")[0]) for text in texts(events)], masker.places


def element(node, tag, attributes=None, children=(), **more):
    return {"type": ELEMENT, "tagName": tag, "attributes": attributes or {}, "childNodes": list(children), "id": node,
            **more}


def word(node, text, **more):
    return {"type": TEXT, "textContent": text, "id": node, **more}


def snapshot(*children):
    return {"type": 2, "timestamp": 1, "data": {"node": {"type": DOCUMENT, "childNodes": list(children), "id": 1}}}


def mutation(**what):
    data = {"source": 0, "texts": [], "attributes": [], "removes": [], "adds": []}
    return {"type": 3, "timestamp": 2, "data": {**data, **what}}


def add(parent, node):
    return {"parentId": parent, "nextId": None, "node": node}


class Recording(unittest.TestCase):
    """What 0.6.8 recorded of a page with a word of its own in each place."""

    def test_no_private_word_is_left_and_every_public_one_is(self):
        page = recorded()["page"]
        before, after = json.dumps(page), json.dumps(masked(page)[0])
        self.assertEqual([], [each for each in PRIVATE + PUBLIC if each not in before], "the recording holds them all")
        self.assertEqual([], [each for each in PRIVATE if each in after])
        self.assertEqual([], [each for each in PUBLIC if each not in after])
        words = set(re.findall(r"\[[a-z]+(?: [a-zA-Z]+)+\]", before))
        self.assertEqual({each for each in words if re.match(SHOWN, each)} | {NAMED}, {
            each for each in words if each in after}, "of every other word of the page too")

    def test_the_events_and_their_nodes_stay(self):
        def outline(value):
            if isinstance(value, list):
                return [outline(each) for each in value]
            if isinstance(value, dict):
                return {key: outline(each) for key, each in value.items()
                        if key not in ("attributes", "textContent", "text", "value", "href")}
            return value

        for view, events in recorded().items():
            after, _ = masked(events)
            self.assertEqual(outline(events), outline(after), view)
            self.assertEqual([len(event["data"].get("text", "")) for event in events],
                             [len(event["data"].get("text", "")) for event in after], "an input keeps its length")

    def test_masking_again_changes_nothing(self):
        once, places = masked(recorded()["page"])
        self.assertGreater(places, 0)
        self.assertEqual((once, 0), masked(once))

    def test_of_a_public_frame_of_the_page_only_its_source_is_gone(self):
        """A comment, and the content of a meta element."""
        events = recorded()["public frame"]
        after, places = masked(events)
        expected = json.dumps(events)
        for source in (re.search(r'"type": 5, "textContent": "([^"]+)"', expected)[1], "[meta first]"):
            self.assertEqual(1, expected.count(source))
            expected = expected.replace(source, "")
        self.assertEqual((json.loads(expected), 2), (after, places))


class Fields(unittest.TestCase):
    def kept(self, tag, attributes):
        events, _ = masked([snapshot(element(2, tag, attributes))])
        return events[0]["data"]["node"]["childNodes"][0]["attributes"]

    def test_the_words_on_a_button_and_the_numbers_of_the_page_stay(self):
        for tag, attributes in (("input", {"type": "submit", "value": "Pay now"}), ("button", {"value": "go"}),
                                ("input", {"type": "IMAGE", "value": "go", "alt": "Go"}), ("li", {"value": "3"}),
                                ("progress", {"value": "0.4"}), ("option", {"value": "red"}),
                                ("input", {"type": "text", "value": "****", "placeholder": "Name"})):
            self.assertEqual(attributes, self.kept(tag, attributes))

    def test_a_value_rrweb_would_have_masked_is_what_the_field_held_before(self):
        self.assertEqual({"type": "email", "value": ""}, self.kept("input", {"type": "email", "value": "a@b.example"}))
        self.assertEqual({"value": ""}, self.kept("input", {"value": "before"}))

    def test_a_type_is_read_as_the_browser_reads_it(self):
        self.assertEqual({"type": "Hidden", "value": "***"}, self.kept("input", {"type": "Hidden", "value": "abc"}))

    def test_a_field_whose_type_changes_is_masked_by_its_new_type(self):
        events, _ = masked([snapshot(element(2, "input", {"type": "submit", "value": "Go"})),
                            mutation(attributes=[{"id": 2, "attributes": {"type": "hidden", "value": "token"}}])])
        self.assertEqual({"type": "hidden", "value": "*****"}, events[1]["data"]["attributes"][0]["attributes"])

    def test_the_value_a_browser_gives_a_box_without_one_stays(self):
        event = {"type": 3, "timestamp": 1, "data": {"source": 5, "text": "on", "isChecked": True, "id": 7}}
        self.assertEqual(([event], 0), masked([event]))

    def test_an_option_does_not_say_it_was_chosen(self):
        events, _ = masked([snapshot(element(2, "option", {"value": "red"}, [word(3, "Red")])),
                            mutation(attributes=[{"id": 2, "attributes": {"selected": ""}}])])
        self.assertEqual({}, events[1]["data"]["attributes"][0]["attributes"])


class PrivateParts(unittest.TestCase):
    """What rrweb recorded inside an element it had left an empty box for."""

    def test_what_a_private_components_shadow_root_showed_is_gone(self):
        title = {"title": "secret title", "href": "/secret"}
        events, places = masked([
            snapshot(element(2, "my-card", dict(BOX)), element(9, "p", {"title": "public"}, [word(10, "public")])),
            mutation(adds=[add(2, element(3, "p", dict(title), [word(4, "secret text")], isShadow=True))]),
            mutation(texts=[{"id": 4, "value": "secret later"}], attributes=[{"id": 3, "attributes": dict(title)}]),
            mutation(adds=[add(3, word(5, "secret added"))])])
        self.assertNotIn("secret", json.dumps(events))
        self.assertEqual(2, json.dumps(events).count("public"))
        self.assertEqual(7, places)
        self.assertEqual([3, 4, 4, 3, 5], [(found["node"] if "node" in found else found)["id"]
                                           for event in events[1:] for found in self.told(event["data"])])

    @staticmethod
    def told(data):
        found = list(data["adds"]) + [child for each in data["adds"] for child in each["node"].get("childNodes", ())]
        return found + data["texts"] + data["attributes"]

    def test_so_is_what_a_private_frame_showed(self):
        page = {"type": DOCUMENT, "id": 5, "childNodes": [element(6, "html", {"lang": "secret"}, [word(7, "secret")])]}
        events, _ = masked([snapshot(element(2, "iframe", dict(BOX))),
                            mutation(adds=[add(2, page)], isAttachIframe=True),
                            mutation(texts=[{"id": 7, "value": "secret later"}])])
        self.assertNotIn("secret", json.dumps(events))

    def test_and_what_a_component_shows_in_a_private_part_of_its_own(self):
        def card(part):
            return element(2, "my-card", {}, [word(3, "secret text"), element(4, "b", {"title": "secret"}),
                                              element(5, "i", {"slot": "open"}, [word(6, "public")]), part,
                                              element(8, "slot", {"name": "open"}, isShadow=True)], isShadowHost=True)

        events, _ = masked([snapshot(card(element(7, "section", dict(BOX), isShadow=True)))])
        self.assertNotIn("secret", json.dumps(events))
        self.assertIn("public", json.dumps(events))
        shown = [snapshot(card(element(7, "section", {}, [element(9, "slot")], isShadow=True)))]
        self.assertEqual((shown, 0), masked(shown), "a slot in a public part shows it")

    def test_an_element_that_moves_into_one_or_out_of_one_is_masked_while_it_is_there(self):
        page = snapshot(element(2, "my-card", dict(BOX)), element(3, "p", {}, [word(4, "public")]))
        into = mutation(removes=[{"parentId": 1, "id": 3}], adds=[
            add(3, word(4, "secret")), add(2, element(3, "p", {"title": "secret"}, isShadow=True))])
        out = mutation(removes=[{"parentId": 2, "id": 3}], adds=[add(1, element(3, "p")), add(3, word(4, "public"))])
        events, _ = masked([page, into, out, mutation(texts=[{"id": 4, "value": "public later"}])])
        self.assertNotIn("secret", json.dumps(events))
        self.assertEqual(3, json.dumps(events).count("public"))

    def test_a_component_that_moves_into_one_shows_nothing_more(self):
        """rrweb takes it from its old place and tells of no new one, but 0.6.8 went on telling what it showed."""
        card = element(3, "my-card", {}, [element(4, "p", {}, [word(5, "public")], isShadow=True)], isShadowHost=True)
        events, _ = masked([
            snapshot(element(2, "section", dict(BOX)), card), mutation(removes=[{"parentId": 1, "id": 3}]),
            mutation(adds=[add(4, word(6, "secret added"))], texts=[{"id": 5, "value": "secret later"}],
                     attributes=[{"id": 4, "attributes": {"title": "secret title"}}]),
            mutation(adds=[add(1, card)]), mutation(texts=[{"id": 5, "value": "public again"}])])
        self.assertNotIn("secret", json.dumps(events))
        self.assertEqual(3, json.dumps(events).count("public"))

    def test_one_that_moves_between_the_page_and_a_component_stays_private_or_public(self):
        """rrweb tells of its new place first, then takes it from the old one."""
        frame, plain = element(3, "iframe", dict(BOX)), element(9, "p")
        editor = element(4, "div", {"contenteditable": ""})
        page = {"type": DOCUMENT, "id": 5, "childNodes": [element(6, "p", {}, [word(7, "secret")])]}
        link = element(8, "a", {"href": "/secret"})
        for old, new in ((True, False), (False, True)):
            before, after = {"isShadow": True} if old else {}, {"isShadow": True} if new else {}
            moved = (frame, editor, plain)
            card = element(2, "my-card", {}, [dict(each, **before) for each in moved], isShadowHost=True)
            events, _ = masked([
                snapshot(card), mutation(adds=[add(2, dict(each, **after)) for each in moved]),
                mutation(removes=[{"parentId": 2, "id": each["id"], **before} for each in moved]),
                mutation(adds=[add(3, page), add(4, link), add(9, word(10, "shown"))])])
            self.assertNotIn("secret", json.dumps(events), f"out of a component: {old}")
            self.assertIn("shown", json.dumps(events), f"out of a component: {old}")

    def test_what_the_replay_has_no_slot_for_stays_private_when_the_visit_goes_on(self):
        """A page that was open through the upgrade, or the tab's next session: what was masked before is read again."""
        card = element(2, "my-card", {}, [element(3, "b", {"slot": "closed", "title": "secret"}, [word(4, "secret")]),
                                          element(5, "p", children=[word(6, "public")]),
                                          element(7, "section", dict(BOX), isShadow=True),
                                          element(8, "slot", isShadow=True)], isShadowHost=True)
        later = mutation(adds=[add(3, word(9, "secret added"))], texts=[{"id": 4, "value": "secret later"}],
                         attributes=[{"id": 3, "attributes": {"title": "secret title"}}])
        once, _ = masked([snapshot(card)])
        at_once, _ = masked([snapshot(card), later])
        self.assertEqual(at_once, masked(once + [later])[0])
        self.assertNotIn("secret", json.dumps(at_once))
        self.assertNotIn("closed", json.dumps(at_once))
        self.assertIn("public", json.dumps(at_once))

    def test_so_does_what_asks_for_another_slot_later_or_whose_slot_gets_another_name(self):
        card = element(2, "my-card", {}, [element(3, "b", {"slot": "open"}, [word(4, "public")]),
                                          element(7, "section", dict(BOX), isShadow=True),
                                          element(8, "slot", {"name": "open"}, isShadow=True)], isShadowHost=True)
        for changed in ({"id": 3, "attributes": {"slot": "closed"}}, {"id": 8, "attributes": {"name": "other"}}):
            back = {"id": changed["id"], "attributes": dict.fromkeys(changed["attributes"], "open")}
            events, _ = masked([snapshot(card), mutation(attributes=[changed]),
                                mutation(texts=[{"id": 4, "value": "secret"}]), mutation(attributes=[back]),
                                mutation(texts=[{"id": 4, "value": "public again"}])])
            with self.subTest(changed=changed):
                self.assertNotIn("secret", json.dumps(events))
                self.assertIn("public again", json.dumps(events))

    def test_a_form_marked_private_that_rrweb_recorded_all_the_same(self):
        form = element(2, "form", {"data-cake-private": "", "action": "/secret"}, [
            element(3, "input", {"name": "matches"}), element(4, "p", {}, [word(5, "secret")])])
        events, _ = masked([snapshot(form), mutation(texts=[{"id": 5, "value": "secret later"}])])
        self.assertNotIn("secret", json.dumps(events))
        self.assertEqual((events, 0), masked(events))


class Edited(unittest.TestCase):
    """Of what the visitor edits, only how it looks."""

    def test_an_editor_keeps_its_own_attributes_and_the_looks_of_what_is_in_it(self):
        editor = {"contenteditable": "true", "data-placeholder": "Write here", "title": "Message"}
        inside = element(3, "a", {"class": "c", "style": "color: red", "href": "/secret", "data-x": "secret"}, [
            element(4, "img", {"src": "data:secret", "width": "8", "style": "background: url(secret)"})])
        sheets = [element(5, "style", {"media": "screen"}, [word(6, "p { color: red }")]),
                  element(7, "link", {"rel": "stylesheet", "href": "/editor.css"})]
        events, _ = masked([snapshot(element(2, "div", dict(editor), [inside, *json.loads(json.dumps(sheets))]))])
        div = events[0]["data"]["node"]["childNodes"][0]
        self.assertEqual((editor, sheets), (div["attributes"], div["childNodes"][1:]))
        self.assertEqual({"class": "c", "style": "color: red"}, div["childNodes"][0]["attributes"])
        self.assertEqual({"width": "8"}, div["childNodes"][0]["childNodes"][0]["attributes"])

    def test_an_element_that_becomes_editable_after_its_content_was_recorded(self):
        link = element(5, "a", {"href": "/secret"}, [word(6, "****")])
        events, _ = masked([
            snapshot(element(2, "div", {}, [element(3, "p", {}, [element(4, "a", {"href": "/public"})])])),
            mutation(attributes=[{"id": 2, "attributes": {"contenteditable": "true"}}]),
            mutation(adds=[add(3, link)]),
            mutation(attributes=[{"id": 5, "attributes": {"href": "/secret", "style": {"color": "red"}}}]),
            mutation(attributes=[{"id": 2, "attributes": {"contenteditable": "FALSE"}}]),  # as the page writes it
            mutation(attributes=[{"id": 4, "attributes": {"href": "/public/2"}}])])
        self.assertNotIn("secret", json.dumps(events))
        self.assertIn("/public/2", json.dumps(events))
        self.assertEqual({"style": {"color": "red"}}, events[3]["data"]["attributes"][0]["attributes"])

    def test_a_new_snapshot_says_anew_what_is_edited_or_private(self):
        before = snapshot(element(2, "div", {"contenteditable": ""}, [word(3, "****")]),
                          element(4, "my-card", dict(BOX)))
        after = snapshot(element(2, "div", {}, [word(3, "public")]), element(4, "my-card", {}, [word(5, "public")]))
        self.assertEqual(([before, after], 0), masked([before, after]))


class Lines(unittest.TestCase):
    """How an event is read and written again."""

    def test_the_stylesheets_taken_out_of_an_event_are_put_back_where_they_were(self):
        css = {"a" * 32: "body{color:red}", "b" * 32: "p{color:\\\"blue\\\"}"}
        page = snapshot(element(2, "style", {"_cssText": ""}),
                        element(3, "input", {"type": "hidden", "value": "token"}), element(4, "link", {"_cssText": ""}))
        text, places, cut = texts([page])[0], [], '"_cssText":"'
        for digest in css:
            places.append([text.index(cut, places[-1][0] if places else 0) + len(cut), digest])
        kept, refs = Masker().line(text, places, "pv")
        self.assertNotIn("token", kept)
        whole = styles.restore(kept, refs, css.get)
        self.assertEqual(styles.restore(text, places, css.get).replace("token", "*****"), whole)

    def test_one_that_goes_with_a_private_part_is_no_longer_named(self):
        page = [snapshot(element(2, "my-card", dict(BOX))), mutation(adds=[add(2, element(
            3, "style", {"_cssText": ""}, isShadow=True)), add(1, element(4, "style", {"_cssText": ""}))])]
        first, second = texts(page)
        cut = '"_cssText":"'
        at = second.index(cut) + len(cut)
        refs = [[at, "a" * 32], [second.index(cut, at) + len(cut), "b" * 32]]
        masker = Masker()
        masker.line(first, [], "pv")
        kept, left = masker.line(second, refs, "pv")
        self.assertEqual(["b" * 32], [digest for _, digest in left])
        self.assertEqual("css", json.loads(styles.restore(kept, left, lambda _: "css"))
                         ["data"]["adds"][1]["node"]["attributes"]["_cssText"])

    def test_an_event_with_nothing_to_mask_is_kept_to_the_byte(self):
        text = '{"type":3, "data":{"source":0,"adds":[],"texts":[{"id":4,"value":"a\\u0041 \\ud83d"}]},"timestamp":1.0}'
        self.assertEqual((text, []), Masker().line(text, [], "pv"))

    def test_half_of_a_cut_emoji_can_still_be_stored(self):
        text = texts([snapshot(element(2, "input", {"type": "hidden", "value": "x"}), word(3, "é"))])[0]
        kept, _ = Masker().line(text.replace("é", "é\\ud83d"), [], "pv")
        self.assertEqual("é\ud83d", json.loads(kept.encode("utf-8"))["data"]["node"]["childNodes"][1]["textContent"])

    def test_two_tabs_of_a_visit_are_told_apart(self):
        masker = Masker()
        masker.line(texts([snapshot(element(2, "my-card", dict(BOX)))])[0], [], "first")
        masker.line(texts([snapshot(element(2, "p"))])[0], [], "second")
        text = texts([mutation(adds=[add(2, word(3, "text"))])])[0]
        self.assertEqual(text, masker.line(text, [], "second")[0])
        self.assertNotIn('"text"', masker.line(text, [], "first")[0].replace('"texts"', ""))

    def test_whatever_an_upload_held_is_read_to_its_end(self):
        """Anyone can send an upload: nodes that stand in each other, ids that are none, objects for texts."""
        around = mutation(adds=[add(3, element(2, "div", {"contenteditable": ""})), add(2, element(3, "p"))])
        odd = [around, mutation(texts=[{"id": 3, "value": "secret"}, {"id": [], "value": {}}, 7, {"id": True}]),
               mutation(adds=[add({}, {"id": {}, "type": 2}), add(2, None), {}], removes=[None], attributes="x"),
               snapshot(None, element("x", "p"), element(8, ["p"], {"type": [], "slot": {}, "style": 3, "name": 4}),
                        {"id": 9, "type": 2, "tagName": "input", "attributes": {"type": {}, "value": 5}}),
               {"type": 2, "data": {"node": 5}}, {"type": 4, "data": {"href": 5}}, {"type": 3, "data": {"source": 5}},
               {"type": 4, "data": []}, {"type": 2}]
        events, _ = masked(odd)
        self.assertNotIn("secret", json.dumps(events))
        for text in ("7", '"type":2', '{"type":2,"data":' + "[" * 100_000 + "]" * 100_000 + "}"):
            self.assertEqual((text, []), Masker().line(text, [], "pv"))


if __name__ == "__main__":
    unittest.main()
