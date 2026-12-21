"""The tokens in a page's own address never leave it, in Chromium, WebKit and Firefox.

A link in an e-mail opens a page with a token in its address (?token=…), and a sign-in elsewhere comes back with one
(?code=…). Up to 0.6.8 each upload carried the address with its whole query string, and so did the replay. Now the value
of each parameter with the name of a secret is masked in both, by the same list as in the addresses of links
(test_own_site_link_tokens.py). The rest of the address stays: the dashboard shows it under Pages visited, and what it
tells of a campaign or an ad is counted as before. So does the path, whatever it holds: the web server's log lines are
matched to the page view by it.

A page names itself in more places. rrweb tells each address of a replay whole, so where a picture, an SVG gradient or a
style has only # or a relative address, the replay had the page's own, or that of the frame that they stand in. A
picture that tells an ad network of the visit carries it percent-encoded, and a page may keep the address that it was
opened with after it has gone on to another, or has taken the tokens out of its address before cake.js runs. And a stack
trace names the scripts in a page by its address: one that cake.js makes, when the page's own script wraps the timers,
and that of a lookup that an automation tool makes, with the hook_dom setting. Firefox's has what follows the # too,
which is kept nowhere else.

CAKE_SITE_BROWSERS names the browsers, as for the others (test_own_site_typed_values.py).
"""
import json
import os
import re
import secrets
import subprocess
import unittest
from urllib.parse import quote

from . import collector, harness, uploads

DRIVER = os.path.join(harness.HERE, "page_address.mjs")
NAMED = os.environ.get("CAKE_SITE_BROWSERS")
BROWSERS = (NAMED or "chromium,webkit,firefox").split(",")
PAGE = "/pages/page-address.html"
OPENED = ("?token={}&code={}&state=open&utm_source=news&utm_campaign=winter&gclid=Cj0&next=%2Forders%3Fsession%3D{}"
          "&back=/orders/7")
THEN = ";jsessionid=4F2?product_code=R-40&reset_key={}&page=2"
FRAGMENT = "#access_token={}"
CARRIED = r'/none\.gif\?p={}%3Ftoken%3D\*+(%23clean)?&size=1x1"'  # in a picture's address, whose own parameters stay


class PageAddress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lacking = harness.missing()
        if lacking:
            raise unittest.SkipTest("browser tests need " + "; ".join(lacking))
        cls.secret = "zq" + secrets.token_urlsafe(12)

    def filled(self, base, query, word):
        return base + PAGE + query.replace("{}", word)

    def visit(self, browser, opened):
        """(the collector's address, what the driver says, every upload's batch); opened: what follows the path"""
        kind = "hash" if opened[0] == "#" else opened.partition("#")[2].strip("{}=") or "query"
        out = harness.out_dir(f"page-address-{kind}-{browser}")
        server = collector.serve(out, runtime={"hook_dom": True})
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            opened, then = (each.replace("{}", self.secret) for each in (opened, PAGE + THEN + FRAGMENT))
            walk = subprocess.run(["node", DRIVER, "--base", base, "--browser", browser, "--opened", opened, "--then",
                                   then], check=False, capture_output=True, text=True, encoding="utf-8",
                                  timeout=harness.DRIVE_TIMEOUT_S,
                                  env=dict(os.environ, CAKE_PLAYWRIGHT=harness.playwright_dir()))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(0, walk.returncode, f"page_address.mjs in {browser}:\n{walk.stdout}{walk.stderr}")
        return base, json.loads(walk.stdout), sorted(uploads.unique(uploads.load(out)), key=lambda batch: batch["seq"])

    def stack(self, batches):
        """The stack trace that each environment record has, when its first lines name the page."""
        stack = next(record["errorStack"] for batch in batches for record in batch["x"] if record["ty"] == "auto")
        self.assertIn(PAGE, stack)
        return stack

    def test_no_token_is_sent_and_the_rest_of_the_address_is(self):
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                base, run, batches = self.visit(browser, OPENED + FRAGMENT)
                if "missing" in run and not NAMED:
                    self.skipTest(f"{browser} is not installed: {run['missing']}")
                self.assertEqual([self.filled(base, query + FRAGMENT, self.secret) for query in (OPENED, THEN)],
                                 run["addresses"], "the page itself keeps them")
                self.assertNotIn(self.secret, json.dumps(batches))
                opened, then = (self.filled(base, query, "*" * len(self.secret)) for query in (OPENED, THEN))
                self.assertEqual([opened, then], list(dict.fromkeys(batch["u"] for batch in batches)))
                pages = [event["data"]["href"] for batch in batches for event in batch["e"]
                         if event["type"] == uploads.RRWEB_META]
                self.assertEqual(opened, pages[0])
                replay = json.dumps([batch["e"] for batch in batches])
                in_frame = opened.replace(PAGE, "/none")
                for named in (opened + "#", opened + "#colors", then + "#", in_frame + "#",
                              opened.removesuffix("7") + "images/paper.png"):  # as rrweb makes a style's whole
                    self.assertIn(f'"{named}"' if "#" in named else f"({named})", replay)
                self.assertIn(f'{{"data-from": "{opened}{FRAGMENT.format("*" * len(self.secret))}"}}', replay)
                self.assertRegex(replay, CARRIED.format(re.escape(quote(base + PAGE, safe=""))))
                self.stack(batches)
                signals = [record for batch in batches for record in batch["x"]]
                page = next(record for record in signals if record["ty"] == "page")
                self.assertEqual(({"utm_source": "news", "utm_campaign": "winter"}, ["gclid"]),
                                 (page["utm"], page["ck"]))
                if browser == "chromium":  # the marks that hook_dom knows an automation tool by are in its stacks only
                    stacks = [hit["stack"] for record in signals if record["ty"] == "globals"
                              for hit in record.get("hookHits", [])]
                    self.assertTrue(any(f"{PAGE}?token=**" in stack for stack in stacks), stacks)

    def test_so_it_is_when_the_page_has_taken_them_out_of_its_address_before_the_page_script_runs(self):
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                base, run, batches = self.visit(browser, OPENED + "#clean")
                if "missing" in run and not NAMED:
                    self.skipTest(f"{browser} is not installed: {run['missing']}")
                self.assertEqual([base + PAGE, self.filled(base, THEN + FRAGMENT, self.secret)], run["addresses"])
                self.assertNotIn(self.secret, json.dumps(batches))
                replay = json.dumps([batch["e"] for batch in batches])
                opened = self.filled(base, OPENED, "*" * len(self.secret))
                self.assertIn(f'{{"data-from": "{opened}#clean"}}', replay)
                self.assertRegex(replay, CARRIED.format(re.escape(quote(base + PAGE, safe=""))))

    def test_what_follows_the_hash_is_in_no_stack_trace(self):
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                _, run, batches = self.visit(browser, "#{}")
                if "missing" in run and not NAMED:
                    self.skipTest(f"{browser} is not installed: {run['missing']}")
                self.assertRegex(self.stack(batches), PAGE + r":\d+:\d+")


if __name__ == "__main__":
    unittest.main()
