"""cake.js's frame checks leave a website's own history alone: agentcake/static/src/automation.js run on its own in Node
(tests/browser/frames_logic.mjs, on a page whose history counts writes as each browser engine's does). The same in the
real browsers is tests/browser/test_own_site.py.

The check for a Chrome started without its IPC flooding protection writes 300 history entries in a hidden frame. WebKit,
which every browser on an iPhone runs, counts a page's writes and its frames' together and refuses more than 100 in 10
seconds. In 0.4.0 to 0.6.7 the check used them up there: for 10 seconds the site's own history.pushState threw a
SecurityError, and a link of a single-page app failed. Now only Blink, whose protection it is, gets the writes, and the
engine says which it is, not the user agent; every other browser's record has no ipcFlooding. A script that a Chrome's
driver puts into every frame, to hide that Chrome is driven, may lock Error.prepareStackTrace: the check still runs.

Up to 0.6.8 each write that Chrome let through was work for its browser process, 200 in a row, and the whole browser
stood still meanwhile. Now the check counts the "navigate" events of the writes and cancels them, so none gets there.

Skipped without node.
"""
import json
import os
import shutil
import subprocess
import unittest

from . import harness

DRIVER = os.path.join(harness.HERE, "frames_logic.mjs")
NOT_BLINK = ["Safari on an iPhone", "Chrome on an iPhone", "Safari on a Mac", "Safari that says it is Chrome",
             "a Safari to come that asks Error.prepareStackTrace", "a Safari to come that writes functions as V8 does",
             "Firefox"]
PROTECTED = 200  # writes a frame has in 10 seconds in Blink, its protection on
NO_DOCUMENT = {"Chrome whose frame never loads", "Chrome whose frame a script of the page takes out"}
COUNTED_ANEW = {"Chrome whose frame loads so late that the count starts over",
                "Chrome on a computer that stops for a while between the writes",
                "Chrome 101 on a computer that stops for a while between the writes"}
TAKEN_BETWEEN = {"Chrome whose frame a script takes out between the writes": PROTECTED - 51,  # its document counts too
                 "Chrome 101 whose frame a script takes out between the writes": None}


class FramesLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise unittest.SkipTest("needs node")
        out = subprocess.run(["node", DRIVER], check=True, capture_output=True, text=True, encoding="utf-8",
                             timeout=60).stdout
        cls.browsers = json.loads(out)

    def test_the_websites_own_route_change_works_right_after_the_checks(self):
        self.assertEqual({name: "changed" for name in self.browsers},
                         {name: browser["route"] for name, browser in self.browsers.items()})

    def test_a_browser_that_is_not_blink_gets_no_history_write(self):
        for name in NOT_BLINK:
            with self.subTest(browser=name):
                browser = self.browsers[name]
                self.assertEqual(0, browser["writes"])
                # the frame itself is checked in every browser
                self.assertEqual({"ty": "frames", "t": 1, "iframeSharesRealm": False}, browser["record"])

    def test_blink_is_checked_as_before_whatever_it_says_it_is(self):
        with open(os.path.join(harness.ROOT, "agentcake", "data", "cakejs.json"), encoding="utf-8") as f:
            asked = json.load(f)["script"]["env"]["frame_history_writes"]
        for name in sorted(set(self.browsers) - set(NOT_BLINK) - NO_DOCUMENT - COUNTED_ANEW - set(TAKEN_BETWEEN)):
            with self.subTest(browser=name):
                old = "101" in name  # before the event: no second document, whose loading counts as a write
                applied = asked if "without its limit" in name else PROTECTED - (not old)
                self.assertEqual(asked, self.browsers[name]["writes"])
                self.assertEqual({"applied": applied, "error": None, "all300": applied == asked},
                                 self.browsers[name]["record"]["ipcFlooding"])
                self.assertEqual(applied if old else 0, self.browsers[name]["given"], "writes the browser had to make")

    def test_a_count_that_chrome_may_have_started_anew_says_nothing(self):
        """Chrome counts for 10 seconds from the frame's making on. After that the count starts over, so that all 300
        writes go through in a person's browser too."""
        for name in sorted(COUNTED_ANEW):
            with self.subTest(browser=name):
                self.assertNotIn("ipcFlooding", self.browsers[name]["record"])

    def test_a_frame_taken_out_between_the_writes_ends_the_check_without_an_error_in_the_page(self):
        """The history of a frame that has left the page throws, whether it is written or read. Up to 0.6.8 the check
        read it all the same: the website got the error, and the end of cake.js's start-up was never sent."""
        for name, applied in sorted(TAKEN_BETWEEN.items()):
            with self.subTest(browser=name):
                self.assertEqual([], self.browsers[name]["thrown"])
                self.assertEqual({"applied": applied, "error": "SecurityError", "all300": False},
                                 self.browsers[name].get("record", {}).get("ipcFlooding"))

    def test_there_is_one_record_and_no_error(self):
        self.assertEqual({name: (1, []) for name in self.browsers},
                         {name: (browser["records"], browser["thrown"]) for name, browser in self.browsers.items()})

    def test_a_frame_without_its_second_document_leaves_the_question_open(self):
        for name in sorted(NO_DOCUMENT):
            with self.subTest(browser=name):
                self.assertEqual((0, 0), (self.browsers[name]["writes"], self.browsers[name]["given"]))
                self.assertEqual({"ty": "frames", "t": 1, "iframeSharesRealm": False}, self.browsers[name]["record"])

    def test_no_frame_stays_on_the_page(self):
        self.assertEqual({name: (1, 0) for name in self.browsers},
                         {name: (browser["frames"], browser["left"]) for name, browser in self.browsers.items()})


if __name__ == "__main__":
    unittest.main()
