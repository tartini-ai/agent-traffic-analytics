"""The source a replay stored before 0.6.9 holds of a page, which no page shows, is gone: agentcake/replay_rules.py.

    python3 -I -m unittest discover -s tests -p test_replay_rules.py -v      (from the AgentCake folder)

Events made by hand, in the shapes rrweb gives them; tests/browser/test_own_site_typed_values.py asks the same of what
cake.js sends now.
"""
import base64
import json
import os
import sys
import unittest
from urllib.parse import quote

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake.replay_rules import SOURCE  # noqa: E402
from test_replay_mask import DOCUMENT, add, element, masked, mutation, snapshot, word  # noqa: E402

PICTURE, STATE = "data:image/png;base64,AA", '{"email": "secret"}'
SIGNATURE_CHARS = 43  # protocol: 256 bits in base64 without padding


class Attributes(unittest.TestCase):
    """What an attribute holds for the page's scripts."""

    def check(self, tag, name, text, kept):
        """Told in a snapshot and as a change alike; what is kept is never changed again."""
        for told in (text, kept):
            (first, then), places = masked([snapshot(element(2, tag, {name: told})),
                                            mutation(attributes=[{"id": 2, "attributes": {name: told}}])])
            with self.subTest(tag=tag, attribute=name, text=told[:99]):
                self.assertEqual([{name: kept}] * 2, [first["data"]["node"]["childNodes"][0]["attributes"],
                                                      then["data"]["attributes"][0]["attributes"]])
                self.assertEqual(0 if told == kept else 2, places)

    def test_data_as_json_is_gone_plain_or_encoded(self):
        state = [{"email": "secret", "of": ["a", "b"]}]
        for value in (state, state[0], [state], ["secret", "words"]):
            for text in (json.dumps(value, indent=indent) for indent in (None, 2)):
                for encoded in (text, f"\n {text} ", quote(text), base64.b64encode(text.encode()).decode()):
                    self.check("div", "data-state", encoded, "")
        self.check("astro-island", "props", STATE, "")
        self.check("div", "data-wp-context", f"jetpack/form::{STATE}", "")  # as WordPress writes whose it is
        self.check("div", "data-state", "{}", "")
        for text in ('{"a" is no JSON', '["a", "b"] and more', '{"a": 1} or {"b": 2}', "[1, 2"):
            self.check("div", "data-state", text, text)

    def test_a_long_one_is_told_by_its_start_and_its_end(self):
        long = "x" * SOURCE["json_read_chars_max"]
        self.check("div", "data-state", f'{{"a": "{long}", ...}} ', "")
        self.check("div", "data-wp-context", f'a::{{"a": "{long}", ...}}', "")
        for text in (f"{{a: '{long}'}}", f'{{"a": "{long}', f"a::{long}"):
            self.check("div", "data-state", text, text)

    def test_a_token_is_gone_by_its_form_or_its_attributes_name(self):
        signed = ".".join(("SFMyNTY", "g2gDaAJhBXQAAAAEZAACaWQ", "x" * SIGNATURE_CHARS))
        for name in ("data-phx-session", "value2", "href"):
            self.check("div", name, signed, "")
            self.check("div", name, signed[:-1], "" if "session" in name else signed[:-1])
            self.check("div", name, f"{signed} and words", f"{signed} and words")
        enough = "s" * SOURCE["token_chars_min"]
        for name in ("data-csrf", "signed-stream-name", "data-client-secret", "Data-Api-Key", "x-xsrf", "my_nonce"):
            self.check("a", name, enough, "")
            self.check("a", name, enough[:-1], enough[:-1])
            self.check("a", name, f"{enough} words", f"{enough} words")
        for name in ("data-unsigned", "data-author", "class", "title"):
            self.check("a", name, enough, enough)

    def test_code_is_gone_and_the_attribute_stays(self):
        for name in ("onclick", "onClick", "@click", "wire:click", "x-on:click", ":class", "x-data", "x-init",
                     "ng-init", "data-ng-init", "x-ng-init", "data-bind"):
            self.check("button", name, "send('secret')", "")
            self.check("button", name, "open", "open")  # a word, which is no code
        self.check("a", "href", " JavaScript:send('secret')", "javascript:")

    def test_so_is_html_in_a_data_attribute_or_at_the_start_of_another(self):
        self.check("a", "data-bs-content", "Signed in as <b data-cake-private>secret</b>", "")
        self.check("x-card", "content", " <p>secret</p>", "")
        self.check("x-card", "content", "1 < 2 <b>", "1 < 2 <b>")

    def test_a_file_in_an_address_is_gone_unless_the_element_shows_it(self):
        page = "data:text/html,secret"
        for tag, name, text, kept in (
                ("iframe", "rr_src", " DATA:text/html;charset=utf-8,secret", "data:"),
                ("object", "data", page, "data:"), ("embed", "src", "data:,secret", "data:"),
                ("a", "href", "data:text/csv,secret", "data:"),
                ("a", "href", PICTURE, "data:"), ("div", "data-src", PICTURE, "data:"),
                ("iframe", "rr_src", PICTURE, "data:"), ("frame", "src", PICTURE, "data:"),
                ("object", "data", PICTURE, PICTURE), ("link", "href", "data:text/css,a{}", "data:text/css,a{}"),
                ("img", "src", "data:application/octet-stream;base64,AA", "data:application/octet-stream;base64,AA"),
                ("iframe", "rr_src", "https://pay.example/data:x", "https://pay.example/data:x")):
            self.check(tag, name, text, kept)

    def test_what_the_page_shows_or_its_styles_go_by_stays(self):
        for name, text in (("title", STATE), ("alt", STATE), ("placeholder", STATE), ("class", "[&_a]:underline"),
                           ("style", "--x: {a: 1}"), ("data-label", "{name}"), ("data-sizes", "[1, 2]"),
                           ("data-wp-text", "jetpack/form::state.name"),
                           ("xlink:href", "#a b"), ("xml:space", "preserve all"), ("x-placement", "bottom-start"),
                           ("data-id", "eyJhbGci"), ("aria-label", "5 > 3 < 4")):
            self.check("p", name, text, text)

    def test_a_meta_elements_content_is_gone_but_where_the_page_is_drawn_by_it(self):
        (kept, _), places = masked([
            snapshot(*(element(number, "meta", {"name": name, "content": "secret"})
                       for number, name in enumerate(("csrf-token", "Viewport", "color-scheme"), 2))),
            mutation(attributes=[{"id": number, "attributes": {"content": ""}} for number in (2, 3)])])
        self.assertEqual(["", "secret", "secret"], [meta["attributes"]["content"]
                                                    for meta in kept["data"]["node"]["childNodes"]])
        self.assertEqual(1, places)
        (_, then), _ = masked([snapshot(element(2, "meta", {"property": "x", "content": ""})),
                               mutation(attributes=[{"id": 2, "attributes": {"content": "secret"}}])])
        self.assertEqual({"content": ""}, then["data"]["attributes"][0]["attributes"])


class Texts(unittest.TestCase):
    """Private parts and field values stand in a page's source in plain text."""

    def test_the_page_in_a_frames_own_tag_is_gone_and_what_the_frame_shows_stays(self):
        shown = {"type": DOCUMENT, "childNodes": [element(9, "p", children=[word(10, "shown")])], "id": 8}
        own = element(2, "iframe", {"srcdoc": "<p data-cake-private>secret", "class": "x"}, [shown])
        (first, then), places = masked([
            snapshot(own), mutation(attributes=[{"id": 2, "attributes": {"srcdoc": "secret"}}])])
        self.assertEqual([element(2, "iframe", {"class": "x"}, [shown])], first["data"]["node"]["childNodes"])
        self.assertEqual([{}], [change["attributes"] for change in then["data"]["attributes"]])
        self.assertEqual(2, places)

    def test_what_stands_in_a_comment_a_noscript_or_a_script_element_is_gone(self):
        def comment(node):
            return {"type": 5, "textContent": "<input value=secret>", "id": node}
        (first, then), places = masked([
            snapshot(element(2, "noscript", children=[word(3, "<input value=secret>")]),
                     element(4, "iframe", children=[word(5, "<p>secret")]), comment(6),
                     element(7, "script", children=[word(8, "SCRIPT_PLACEHOLDER")]),
                     element(9, "p", children=[word(10, "shown")])),
            mutation(texts=[{"id": node, "value": "secret"} for node in (3, 6, 8)] + [{"id": 10, "value": "shown"}],
                     adds=[add(2, word(11, "secret")), add(9, comment(12))])])
        self.assertNotIn("secret", json.dumps([first, then]))
        self.assertEqual((1, 1), (json.dumps(first).count('"shown"'), json.dumps(then).count('"shown"')))
        self.assertEqual(3 + 3 + 2, places, "rrweb's own word for a script's text is no text of the page")


if __name__ == "__main__":
    unittest.main()
