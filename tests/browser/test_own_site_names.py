"""A page that calls something of its own by a name that the browser has too, in Chromium, WebKit and Firefox: its visit
is recorded, and its private parts are not.

A page's scripts may have a class Node (a list, a tree, a graph), a function Element or a variable URL
(const URL = '/api'), and the page a form or a picture named URL, which document.URL then gives. Read by those names,
the browser's own interfaces aren't there: cake.js took the whole page for a private one and sent nothing, could not
check the replay's events and dropped them, or stopped as it loaded, without window.cake. 0.6.8 sent nothing of a page
with a variable URL either, nor of one with a class Date or a constant fetch, and no replay of one with a class Set.

So does a picture, a form or a frame: document.body is the one named body where a page has one, and form.id the form's
field named id. 0.6.8 sent nothing of a page with an element named hasFocus or currentScript, and told of a button in a
form with such a field as of one in "#[object HTMLInputElement]". An editor in a frame, all of which can be edited, was
taken for a page where what is written there holds an element named designMode, or the browser doesn't know :read-write,
and the addresses and titles of the links in it were sent.
An ad blocker may have a script stop as it reads one of the window's (uBlock Origin's abort-on-property-read): cake.js
does without that one, as 0.6.8 did. And a page may have an Object.prototype.toString of its own, which tells of an
element what the page likes, a list's find() that gives a value's place, or a function Reflect: cake.js starts without
these, as 0.6.8 did. Nor does it take for an element what a library gives scripts in each node's place, which the
browser's own functions refuse (webcomponents.js 0.7, for its Shadow DOM): 0.6.8 recorded such a page too.

The page is tests/browser/pages/own-names.html, with a class of every such name that cake.js reads
(tools/build_js.py), with functions of those that it reads by a node, which take the window's properties too, or with
some that can't be read.

A page may also run scripts in a sandbox (tests/browser/pages/sandbox.html), as frameworks for micro-frontends do: its
document can be a stand-in, which the browser's own functions refuse, and only document.currentScript as the framework
sets it tells the script's tag. 0.6.8 recorded such a visit, with no replay where the document is a stand-in. Or the
sandbox is a frame, whose scripts hear what happens in the page's window.
CAKE_SITE_BROWSERS names the browsers, as for the others (test_own_site_typed_values.py).
"""
import importlib.util
import json
import os
import re
import subprocess
import unittest

from . import collector, harness, uploads

DRIVER = os.path.join(harness.HERE, "own_names.mjs")
NAMED = os.environ.get("CAKE_SITE_BROWSERS")
BROWSERS = (NAMED or "chromium,webkit,firefox").split(",")
PUBLIC = ("[public text]", "[public button]", "[public later]")
SPEC = importlib.util.spec_from_file_location("build_js", os.path.join(harness.ROOT, "tools", "build_js.py"))
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)
CHANGING = ("innerWidth", "innerHeight", "outerWidth", "outerHeight", "screenX", "screenY", "scrollX", "scrollY",
            "devicePixelRatio")  # what the parts read from the window each time
SOURCES = "".join(BUILD.read_part(part) for part in BUILD.load_config()["build"]["parts"] if "licence" not in part)
# rrweb, as it is, records no page with an element of such a name: cake.js tells of the visit without a replay.
RRWEB = ("addEventListener", "compatMode", "createElement", "nodeType", "readyState")
OF_THE_DOCUMENT = sorted({*re.findall(r"(?:C\.own\(document|reader\(Document), '(\w+)'", SOURCES), "currentScript"})
COVERED = ",".join(name for name in OF_THE_DOCUMENT if name not in RRWEB)
FOR_RRWEB = f"img={','.join(RRWEB)}"
PAGES = (f"class={','.join((*BUILD.NODE_NAMES, *BUILD.WINDOW_NAMES))}&let={','.join(CHANGING)}",
         f"function={','.join((*BUILD.NODE_NAMES, 'Reflect'))}",
         "blocked=Audio,Notification,Worker,createImageBitmap",
         f"img={COVERED}", f"form={COVERED}", f"iframe={COVERED}", FOR_RRWEB, "unknown=:read-write",
         "text=toString", "list=find", "wrapped=nodes")


class OwnNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lacking = harness.missing()
        if lacking:
            raise unittest.SkipTest("browser tests need " + "; ".join(lacking))

    def visit(self, browser, names, page="own-names.html"):
        """(what the driver says, every upload's batch)."""
        out = harness.out_dir(f"own-names-{browser}")
        server = collector.serve(out)
        try:
            walk = subprocess.run(["node", DRIVER, "--base", f"http://127.0.0.1:{server.server_address[1]}",
                                   "--browser", browser, "--names", names, "--page", page], check=False,
                                  capture_output=True, text=True, encoding="utf-8", timeout=harness.DRIVE_TIMEOUT_S,
                                  env=dict(os.environ, CAKE_PLAYWRIGHT=harness.playwright_dir()))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(0, walk.returncode, f"own_names.mjs in {browser}:\n{walk.stdout}{walk.stderr}")
        sent = os.path.exists(os.path.join(out, "collect.ndjson"))
        return json.loads(walk.stdout), [entry["batch"] for entry in uploads.load(out)] if sent else []

    def test_the_visit_is_recorded_without_its_private_parts(self):
        for browser in BROWSERS:
            for names in PAGES:
                with self.subTest(browser=browser, names=names[:20]):
                    run, batches = self.visit(browser, names)
                    if "missing" in run and not NAMED:
                        self.skipTest(f"{browser} is not installed: {run['missing']}")
                    self.assertEqual(([], "function"), (run["errors"], run["cake"]))
                    replay = json.dumps([batch["e"] for batch in batches])
                    signals = [record for batch in batches for record in batch["x"]]
                    if names != FOR_RRWEB:
                        self.assertEqual([], [text for text in PUBLIC if text not in replay])
                        faults = [record["where"] for record in signals if record["ty"] == "err"]
                        # botscent, as it is, reads the document by these names, and stops where it finds an element.
                        self.assertEqual([], [where for where in faults if where != "botscent" or COVERED not in names])
                    self.assertNotIn("[private", replay)
                    self.assertNotIn("private-link", replay)
                    clicks = [record for batch in batches for record in batch["r"] if record["ty"] == "click"]
                    self.assertEqual(["#order button"], [click.get("s") for click in clicks])
                    read = [(record["env"]["screen"].get("w"), record["env"]["window"]["iw"], record["env"]["dpr"])
                            for record in signals if record["ty"] == "env"]
                    self.assertEqual([True], [all(type(value) in (int, float) for value in each) for each in read])

    def test_a_visit_is_recorded_where_a_sandbox_runs_scripts(self):
        for browser in BROWSERS:
            for names in ("in=stand-in", "in=window", "in=frame", "in=page"):
                with self.subTest(browser=browser, names=names):
                    run, batches = self.visit(browser, names, "sandbox.html")
                    if "missing" in run and not NAMED:
                        self.skipTest(f"{browser} is not installed: {run['missing']}")
                    self.assertEqual(([], "function"), (run["errors"], run["cake"]))
                    replay = json.dumps([batch["e"] for batch in batches])
                    self.assertEqual([], [text for text in PUBLIC if text not in replay])
                    self.assertNotIn("[private", replay)
                    self.assertEqual([], [record for batch in batches for record in batch["x"] if record["ty"] == "err"])
                    raw = [record for batch in batches for record in batch["r"]]
                    self.assertEqual(["#order button"], [each.get("s") for each in raw if each["ty"] == "click"])
                    self.assertTrue([each for each in raw if each["ty"] == "blur"])


if __name__ == "__main__":
    unittest.main()
