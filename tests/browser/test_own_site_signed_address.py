"""A page opened with a name and a password in its address, in Chromium, WebKit and Firefox: the visit is recorded, and
neither of the two leaves the page.

A site behind the browser's own sign-in can be opened with both in the address (https://name:password@example.com/), as
staging sites and automation often are. The page's address as cake.js reads it (location) leaves them out, but the
browser puts them in each address that it makes whole by the document's own. In 0.6.8 and before
  - the replay held the password in plain text in every link, picture and style sheet with an address of the site, as
    rrweb makes each whole, and percent-encoded where another address carries the page's, as that of a picture that
    tells an ad network of the visit;
  - a page that loads cake.js from a path on the site (src="/cake/cake.js") sent nothing at all: the address for its
    uploads, made from the script's, had both, and fetch refuses such an address.
cake.js's own stack traces (the environment record's, and that of a lookup that an automation tool makes, with the
hook_dom setting) name the scripts by such addresses too.

The page, tests/browser/pages/signed-address.html, has an address of its own in each place that a replay has one; their
paths are to be in the replay, the name and the password in no upload.

CAKE_SITE_BROWSERS names the browsers, as for the others (test_own_site_typed_values.py).
"""
import json
import os
import subprocess
import unittest

from . import collector, harness, uploads

DRIVER = os.path.join(harness.HERE, "signed_address.mjs")
NAMED = os.environ.get("CAKE_SITE_BROWSERS")
BROWSERS = (NAMED or "chromium,webkit,firefox").split(",")
NAME, PASSWORD = "signed-name", "signed-password%21"  # as an address writes them
PATHS = ("sheet.gif", "style.gif", "link", "picture.gif", "visit.gif?p=http%3A%2F%2F127.0.0.1", "added", "changed.gif")


class SignedAddress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lacking = harness.missing()
        if lacking:
            raise unittest.SkipTest("browser tests need " + "; ".join(lacking))

    def visit(self, browser, script):
        """(what the driver says, every upload's batch)."""
        out = harness.out_dir(f"signed-address-{browser}")
        server = collector.serve(out, runtime={"hook_dom": True})
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            walk = subprocess.run(["node", DRIVER, "--base", base, "--browser", browser, "--sign-in",
                                   f"{NAME}:{PASSWORD}", *script], check=False, capture_output=True, text=True,
                                  encoding="utf-8", timeout=harness.DRIVE_TIMEOUT_S,
                                  env=dict(os.environ, CAKE_PLAYWRIGHT=harness.playwright_dir()))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(0, walk.returncode, f"signed_address.mjs in {browser}:\n{walk.stdout}{walk.stderr}")
        sent = os.path.exists(os.path.join(out, "collect.ndjson"))
        return json.loads(walk.stdout), [entry["batch"] for entry in uploads.load(out)] if sent else []

    def recorded(self, script):
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                run, batches = self.visit(browser, script)
                if "missing" in run and not NAMED:
                    self.skipTest(f"{browser} is not installed: {run['missing']}")
                self.assertIn(f"//{NAME}:{PASSWORD}@", run["address"], "the page was opened with them")
                sent = json.dumps(batches, ensure_ascii=False)
                self.assertEqual([], [path for path in PATHS if f"/none-{path}" not in sent])
                self.assertEqual([], [word for word in (NAME, PASSWORD, "signed-pass") if word in sent])
                yield browser, [record for batch in batches for record in batch["x"]]

    def test_a_page_that_loads_the_script_from_a_path_on_the_site(self):
        for browser, signals in self.recorded([]):
            stacks = [record["errorStack"] for record in signals if record["ty"] == "auto"]
            self.assertTrue(stacks and all("/cake.js" in stack for stack in stacks), f"{browser}: {stacks}")

    def test_a_page_that_loads_the_script_from_an_address_of_its_own(self):
        for browser, signals in self.recorded(["--script", "whole"]):
            stacks = [hit["stack"] for record in signals if record["ty"] == "globals"
                      for hit in record.get("hookHits", [])]
            if browser == "chromium":  # the marks that hook_dom knows an automation tool by are in its stacks only
                self.assertTrue(any("/signed-address.html" in stack for stack in stacks), stacks)


if __name__ == "__main__":
    unittest.main()
