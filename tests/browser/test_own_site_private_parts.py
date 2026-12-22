"""Nothing a private part of a page shows, takes in or changes is uploaded, in Chromium, WebKit and Firefox.

rrweb, which records the replay, looks for a private element (data-cake-private, or what the site owner hides in
AgentCake's settings) in a node's own tree alone. In 0.6.8 and before, the replay showed in plain text what a
component that is private itself rendered into its shadow root once the recording ran, the whole document in a private
frame of the site's own, what a component showed through a slot in a private box of its own, and what changed inside an
element made private after the page opened. privacy.js leaves all of that out.

The page, tests/browser/pages/private-parts.html, builds private parts of every making, and beside each a public one
made alike: an element, a form, a component (shadow root), a component's slot, a frame, and one inside another. Each
shows a text, a field's value and placeholder, and the title, alt and aria-label of an element: before the recording
runs; changed in place once it runs, at the moment some parts are made private or moved into a private one, and once
more after that; then anew, and changed again. At the end its field is clicked and typed into. No upload may hold a word
of a private part, name an element of one, or tell of a key typed there; the public ones, and keys that go to no field,
show that they would be found.

CAKE_SITE_BROWSERS names the browsers (e.g. "chromium,webkit,firefox"), and each must be installed then; without it, all
three run and one that isn't installed is skipped. Skipped, saying what is missing, without node or playwright-core (see
harness.py).
"""
import json
import os
import re
import subprocess
import unittest

from . import collector, harness, uploads

DRIVER = os.path.join(harness.HERE, "private_parts.mjs")
NAMED = os.environ.get("CAKE_SITE_BROWSERS")
BROWSERS = (NAMED or "chromium,webkit,firefox").split(",")
PRIVATE = ("box!", "component!", "box!/component", "component/box!", "component/box!/component", "component/component!",
           "component!/component", "frame!", "box!/frame", "component!/frame", "frame!/component", "frame/box!",
           "frame/component!", "frame/frame!", "component?", "frame?", "slot!", "slot?", "slot!/component",
           "slot!/frame", "component/slot!", "slot/slot!", "form!", "form?")  # as the page's comment says
TURNED = ("box+", "component+", "box+/component", "frame+", "slot+",  # private from the moment the page runs
          "box>/component", "component>/component", "component^/box", "component^/component")
PUBLIC = tuple(sorted({part.translate({ord(mark): None for mark in "!?+>^"}) for part in PRIVATE + TURNED}))
MOMENTS = ("first", "marked", "settled", "later", "changed")
PLACES = ("text", "value", "placeholder", "title", "alt", "aria-label")
TYPED = "12345"
HIDDEN = {"hide_selectors": ".owner-hides"}
INPUT = 5  # rrweb IncrementalSource
INTERACTIONS = (2, 3, INPUT, 7)  # the same: MouseInteraction, Scroll, Input, MediaInteraction
WORD = re.compile(r"\[(\S+) \w+ [\w-]+\]")  # word()'s


def word(part, moment, place):
    return f"[{part} {moment} {place}]"


def ids(node):
    yield node["id"]
    for child in node.get("childNodes", ()):
        yield from ids(child)


def strangers(events):
    """What the events say of nodes the replay doesn't hold: [(source, field, id)]."""
    held, found = set(), []
    for event in events:
        data = event["data"]
        if event["type"] == uploads.RRWEB_FULL_SNAPSHOT:
            held.update(ids(data["node"]))
        elif event["type"] == uploads.RRWEB_INCREMENTAL:
            for add in data.get("adds", ()):
                held.update(ids(add["node"]))
            named = [(field, change["parentId" if field in ("adds", "removes") else "id"])
                     for field in ("adds", "removes", "texts", "attributes") for change in data.get(field, ())]
            named += [("id", data["id"])] if data["source"] in INTERACTIONS else []
            found += [(data["source"], field, node) for field, node in named if node not in held]
    return found


def parts_told_of(events):
    """Of which parts the events tell what the visitor does there, or the page with a field: {part: [source]}. An
    element is told apart by the words it shows."""
    part_of, told = {}, {}
    for event in events:
        data = event["data"]
        if event["type"] == uploads.RRWEB_FULL_SNAPSHOT:
            part_of.update(parts(data["node"]))
        elif event["type"] == uploads.RRWEB_INCREMENTAL:
            for add in data.get("adds", ()):
                part_of.update(parts(add["node"]))
            if data["source"] in INTERACTIONS and data["id"] in part_of:
                told.setdefault(part_of[data["id"]], []).append(data["source"])
    return told


def parts(node):
    """(id, part) of each element with words of a part, under a node of the replay's."""
    for text in node.get("attributes", {}).values():
        said = WORD.match(str(text))
        if said:
            yield node["id"], said[1]
            break
    for child in node.get("childNodes", ()):
        yield from parts(child)


class PrivateParts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lacking = harness.missing()
        if lacking:
            raise unittest.SkipTest("browser tests need " + "; ".join(lacking))
        cls.runs = {browser: cls.visit(browser) for browser in BROWSERS}

    @classmethod
    def visit(cls, browser):
        out = harness.out_dir(f"private-parts-{browser}")
        server = collector.serve(out, runtime=HIDDEN)
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            walk = subprocess.run(["node", DRIVER, "--base", base, "--browser", browser, "--parts",
                                   ",".join(PRIVATE + TURNED + PUBLIC)], check=False,
                                  capture_output=True, text=True, encoding="utf-8", timeout=harness.DRIVE_TIMEOUT_S,
                                  env=dict(os.environ, CAKE_PLAYWRIGHT=harness.playwright_dir()))
        finally:
            server.shutdown()
            server.server_close()
        if walk.returncode:
            raise AssertionError(f"private_parts.mjs exited {walk.returncode} in {browser}:\n"
                                 f"{walk.stdout}{walk.stderr}")
        run = json.loads(walk.stdout)
        if "missing" not in run:
            entries = uploads.load(out)
            (run["view"],) = uploads.page_views(uploads.unique(entries)).values()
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

    def sent(self, run, parts, moments, places):
        return [word(part, moment, place) for part in parts for moment in moments for place in places
                if word(part, moment, place) in run["sent"]]

    def test_no_word_of_a_private_part_is_uploaded(self):
        self.in_each_browser(lambda run: self.assertEqual(
            [], self.sent(run, PRIVATE, MOMENTS, PLACES + ("own-title",))))

    def test_nor_one_of_a_part_made_private_from_then_on(self):
        self.in_each_browser(lambda run: self.assertEqual(
            [], self.sent(run, TURNED, MOMENTS[1:], PLACES + ("own-title",))))

    def test_the_words_of_public_parts_are_but_for_what_a_field_holds(self):
        def check(run):
            shown = [place for place in PLACES if place != "value"]
            self.assertEqual([], [word(part, moment, place) for part in PUBLIC for moment in MOMENTS for place in shown
                                  if word(part, moment, place) not in run["sent"]])
            self.assertEqual([], self.sent(run, PUBLIC, MOMENTS, ("value",)))
        self.in_each_browser(check)

    def test_the_replay_tells_of_no_element_it_does_not_hold(self):
        self.in_each_browser(lambda run: self.assertEqual([], strangers(run["view"]["e"])))

    def test_nor_of_anything_done_in_a_private_part(self):
        def check(run):
            told = parts_told_of(run["view"]["e"])
            self.assertEqual({}, {part: told[part] for part in PRIVATE + TURNED if part in told})
            self.assertEqual([], [part for part in PUBLIC if INPUT not in told.get(part, ())])
        self.in_each_browser(check)

    def test_keys_typed_into_a_private_part_are_not_told(self):
        def check(run):
            for part in PRIVATE + TURNED + PUBLIC:  # each field took the keys
                self.assertIn(TYPED, run["typed"][part], part)
            own_window = [part for part in PUBLIC if "frame" not in part]  # cake.js hears no key typed in a frame
            self.assertEqual(len(TYPED) * len(own_window), len(self.keys(run, "digit")))
        self.in_each_browser(check)

    def test_keys_the_page_itself_takes_are(self):
        def check(run):
            self.assertGreaterEqual(run["keys"], 2)  # not every browser lets an element that scrolls have the focus
            self.assertEqual(run["keys"], len(self.keys(run, "arrow")))
        self.in_each_browser(check)

    @staticmethod
    def keys(run, kind):
        return [record for record in run["view"]["r"] if record.get("ty") == "keydown" and record["kc"] == kind]


if __name__ == "__main__":
    unittest.main()
