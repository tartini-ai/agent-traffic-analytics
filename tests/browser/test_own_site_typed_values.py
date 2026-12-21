"""What a page's fields hold never leaves it, whatever the field and however its value came, in Chromium, WebKit and
Firefox.

PRIVACY.md says that every form input is masked (only its length is kept), that text pasted or typed into an editable
element is masked the same way, and that a password, a payment card field and a private element are not recorded at all,
not even when a key was typed there. rrweb, which records the replay, masks what a field shows now, for the types of
field it lists. In 0.6.8 and before, the replay or the upload held in plain text
- the value of a hidden field, and of a box that can be ticked, and the name of a chosen file;
- what a field held before it was emptied, and the value of a component's own field (a custom element);
- what follows the # of the page's address, where sign-in links put their token;
- the address of a link and of a picture pasted into an editor, with its title and description;
- the whole page in a private frame, where that page has cake.js of its own, and what a component shows through a slot
  in a private part of its own;
- the private parts and the fields of a frame whose page stands in the frame's own tag (srcdoc, or a data: address),
  and those in a noscript element or a comment;
- the data in a script element once the page changes it, and any in an SVG's or in a page of XML;
- what a page's own scripts keep in attributes: data as JSON (a framework's state, with what the visitor typed), code,
  and the file in a link's data: address; and the content of a meta element, where sites put a token;
- the name of a password field that a page of XML writes type="PASSWORD";
and the kind and the moment of each key typed into a password while the page showed it, into a password field the page
makes of a text field, and into the fields of a closed component (a shadow root no script outside it can look into).

The page, tests/browser/pages/typed-values.html, holds a word of its own in each of these. No upload may hold one; the
words of the public text, button, frame and component beside them show that they would be found.

CAKE_SITE_BROWSERS names the browsers (e.g. "chromium,webkit,firefox"), and each must be installed then; without it, all
three run and one that isn't installed is skipped. Skipped, saying what is missing, without node or playwright-core (see
harness.py).
"""
import base64
import json
import os
import subprocess
import unittest
from urllib.parse import quote

from . import collector, harness, uploads

DRIVER = os.path.join(harness.HERE, "typed_values.mjs")
NAMED = os.environ.get("CAKE_SITE_BROWSERS")
BROWSERS = (NAMED or "chromium,webkit,firefox").split(",")
EMPTIED = ("[text {}]", "[search {}]", "{}@email.example", "[tel {}]", "https://url-{}.example", "[textarea {}]")
DATED = ("8314159265", "3021-04-05", "3022-06", "3023-W07", "13:57:24.68", "3024-08-09T10:11")  # at both moments
TYPED = "12345"
TYPING = ("keydown", "keyup", "input", "change")
PUBLIC = "public"


class TypedValues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lacking = harness.missing()
        if lacking:
            raise unittest.SkipTest("browser tests need " + "; ".join(lacking))
        cls.runs = {browser: cls.visit(browser) for browser in BROWSERS}

    @classmethod
    def visit(cls, browser):
        out = harness.out_dir(f"typed-values-{browser}")
        server = collector.serve(out)
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            walk = subprocess.run(["node", DRIVER, "--base", base, "--browser", browser], check=False,
                                  capture_output=True, text=True, encoding="utf-8", timeout=harness.DRIVE_TIMEOUT_S,
                                  env=dict(os.environ, CAKE_PLAYWRIGHT=harness.playwright_dir()))
        finally:
            server.shutdown()
            server.server_close()
        if walk.returncode:
            raise AssertionError(f"typed_values.mjs exited {walk.returncode} in {browser}:\n"
                                 f"{walk.stdout}{walk.stderr}")
        run = json.loads(walk.stdout)
        if "missing" not in run:
            entries = uploads.load(out)
            run["views"] = list(uploads.page_views(uploads.unique(entries)).values())
            run["sent"] = json.dumps([entry["batch"] for entry in entries], ensure_ascii=False)
        return run

    def in_each_browser(self, check):
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                run = self.runs[browser]
                if "missing" in run and not NAMED:
                    self.skipTest(f"{browser} is not installed: {run['missing']}")
                self.assertNotIn("missing", run)
                check(run)

    def assert_none_sent(self, *words):
        self.in_each_browser(lambda run: self.assertEqual([], [word for word in words if word in run["sent"]]))

    def assert_not_told(self, *fields):
        """No key typed into the fields is told, each of which took them."""
        def check(run):
            for field in fields:
                span = run["typed"][field]
                self.assertEqual(TYPED, span["value"], field)
                self.assertEqual([], [(field, record["ty"]) for record in self.typing(run, span)])
        self.in_each_browser(check)

    @staticmethod
    def typing(run, span):
        return [record for view in run["views"] for record in view["r"]
                if record.get("ty") in TYPING and span["from"] <= record["t"] <= span["to"]]

    def test_the_words_of_public_parts_are_sent_and_a_public_fields_keys_told(self):
        def check(run):
            self.assertEqual([], [word for word in ("[public text]", "[public button]", "[frame public]",
                                                    "[slot public]") if word not in run["sent"]])
            keys = [record for record in self.typing(run, run["typed"][PUBLIC]) if record["ty"] == "keydown"]
            self.assertEqual(["digit"] * len(TYPED), [key["kc"] for key in keys])
            self.assertIn("*" * len(TYPED), run["sent"])  # the replay shows that something was typed, and how much
        self.in_each_browser(check)

    def test_a_hidden_fields_value_is_not_sent(self):
        self.assert_none_sent("[hidden first]", "[hidden set]", "[hidden attribute]", "[hidden added]")

    def test_nor_is_the_value_of_a_box_though_the_replay_shows_which_are_ticked(self):
        self.assert_none_sent("[box ticked]", "[box chosen]")

    def test_the_name_of_a_chosen_file_is_not_sent(self):
        self.assert_none_sent("[file chosen]")

    def test_what_a_field_held_before_it_was_emptied_is_not_sent(self):
        self.assert_none_sent(*[kind.format(moment) for kind in EMPTIED for moment in ("early", "late")], *DATED)

    def test_the_value_of_a_components_own_field_is_not_sent(self):
        self.assert_none_sent("[component first]", "[component set]", "[component added]")

    def test_what_follows_the_hash_of_the_address_is_not_sent(self):
        self.assert_none_sent("address first", "address changed", "address%20first", "address%20changed")

    def test_a_pasted_links_and_pictures_address_title_and_description_are_not_sent(self):
        def check(run):
            words = [f"[pasted {place}]" for place in ("text", "title", "alt", "image")] + ["pasted-link"]
            self.assertEqual([], [word for word in words if word not in run["editor"]], "the editor took them all")
            self.assertEqual([], [word for word in words if word in run["sent"]])
        self.in_each_browser(check)

    def test_nor_are_those_in_an_editor_in_a_frame_whatever_the_names_in_it(self):
        def check(run):
            self.assertIn("in-frame-editor", run["sent"], "the replay has the frame")
            words = ("[frame editor title]", "[frame editor text]", "frame-editor-link")
            self.assertEqual([], [word for word in words if word in run["sent"]])
        self.in_each_browser(check)

    def test_a_private_frame_whose_page_has_cakejs_of_its_own_sends_nothing(self):
        self.assert_none_sent("[frame private]", "frame=private")

    def test_what_a_component_shows_in_a_private_part_of_its_own_is_not_sent(self):
        self.assert_none_sent("[slot private]")

    def test_the_source_of_a_frames_page_is_not_sent_though_what_the_frame_shows_in_public_is(self):
        self.in_each_browser(lambda run: self.assertEqual([], [word for word in (
            "[source public first]", "[source public set]", "[source public added]") if word not in run["sent"]]))
        self.assert_none_sent(*[f"[source {what} {moment}]" for what in ("private", "field", "data")
                                for moment in ("first", "early", "set", "added")])

    def test_a_picture_in_the_address_of_an_object_is_sent(self):
        self.in_each_browser(lambda run: self.assertEqual([], [word for word in ("[picture first]", "[picture added]")
                                                              if word not in run["sent"]]))

    def test_a_value_in_capitals_means_the_same(self):
        self.in_each_browser(lambda run: self.assertIn("[capitals public]", run["sent"], "not editable, so not typed"))
        self.assert_none_sent("[capitals password]")

    def test_nor_is_what_a_noscript_element_holds(self):
        self.assert_none_sent(*[f"[noscript {what} {moment}]" for what in ("private", "field")
                                for moment in ("first", "early", "set", "added")])

    def test_nor_is_a_comment_or_the_data_in_a_script_element(self):
        self.assert_none_sent("[script in a page of XML]", *[f"[{what} {moment}]" for what in (
            "comment", "script", "svg script") for moment in ("first", "early", "set", "added")])

    def test_nor_is_what_attributes_hold_for_the_pages_own_scripts(self):
        moments = ("first", "early", "set", "added")
        state = [json.dumps({"data": {"password": f"[state {moment}]"}}, **written) for moment in moments
                 for written in ({"separators": (",", ":")}, {"indent": 2})]
        self.assert_none_sent("[code in capitals]", "[state in capitals]", "[source in capitals]",
                              *[f"[{what} {moment}]" for what in ("state", "code", "file") for moment in moments],
                              *[quote(f"[state {moment}]") for moment in moments],
                              *[base64.b64encode(each.encode()).decode().rstrip("=") for each in (
                                  *state, *(f"[token {moment}]" for moment in moments))])

        def check(run):
            kept = ["[&_a]:underline", '"x-placement": "bottom-start"', '"href": "javascript:"', '"href": "data:"',
                    '"data-wp-class--open": "a-site/form::state.isOpen"',
                    '"wire:snapshot": ""', '"onclick": ""', '"@click": ""', '"x-data": ""', '"data-csrf": ""',
                    '"data-session": "open"',
                    *[f"[{what} {moment}]" for what in ("title", "label", "image") for moment in moments]]
            self.assertEqual([], [word for word in kept if word not in run["sent"]], "what styles go by, or is shown")
        self.in_each_browser(check)

    def test_a_cdata_section_is_told_as_text_and_the_replay_plays(self):
        self.assert_none_sent("[cdata edited]")

        def check(run):
            self.assertIsNone(run["replay"]["fault"])
            shown = ("[public text]", "[cdata in a file]", "[cdata in a page of XML]")
            self.assertEqual([], [word for word in shown if word not in run["replay"]["text"]])
            self.assertEqual("rgb(1, 2, 3)", run["replay"]["fill"])  # the file's styles are in a section of their own
        self.in_each_browser(check)

    def test_nor_is_the_content_of_a_meta_element_but_where_the_page_is_drawn_by_it(self):
        self.assert_none_sent("[meta first]", "[meta set]", "[meta added]")
        self.in_each_browser(lambda run: self.assertEqual(
            [], [word for word in ("width=device-width", '"content": "light"') if word not in run["sent"]]))

    def test_a_template_is_not_sent_and_one_that_is_a_shadow_tree_goes_by_the_rules(self):
        self.assert_none_sent("[template first]", "[declared private]")
        self.in_each_browser(lambda run: self.assertIn("[declared public]", run["sent"]))

    def test_keys_typed_into_a_shown_password_are_not_told(self):
        self.assert_not_told("password shown", "password shown midway")

    def test_nor_those_typed_into_a_text_field_that_takes_a_password(self):
        self.assert_not_told("password as text", "new password as text")

    def test_nor_those_typed_into_a_secret_of_a_closed_component(self):
        self.assert_not_told("password in a closed component", "card in a closed component",
                             "private part of a closed component")


if __name__ == "__main__":
    unittest.main()
