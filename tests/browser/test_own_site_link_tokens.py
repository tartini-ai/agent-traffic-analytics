"""The tokens in the addresses of a page's links and frames never leave it, in Chromium, WebKit and Firefox.

A link can let whoever has its address in: one to unsubscribe, to set a password anew, to a private file in a cloud's
storage, or to sign out with the token that a framework adds. Up to 0.6.8 a replay held such an address whole. Now each
value is masked whose parameter has the name of a secret (agentcake/data/privacy.json, token_parameter), and the rest of
the address stays, with the campaign parameters. A frame's address can hold such a token too. A picture's address stays
whole: many a site shows a picture only with all its parameters; but one in the address of a frame goes, as the replay
doesn't show it. Of the links in the page's head, a style sheet's stays whole too, and one that names another page, such
as the same in another language, is masked: sites write the parameters of the page's own address into it.

The addresses are those of tests/fixtures/link_addresses.json, which tests/test_replay_links.py goes through too, for
the replays stored before.

CAKE_SITE_BROWSERS names the browsers, as for the others (test_own_site_typed_values.py).
"""
import json
import os
import secrets
import subprocess
import unittest

from . import collector, harness, uploads

DRIVER = os.path.join(harness.HERE, "link_tokens.mjs")
TABLE = os.path.join(os.path.dirname(harness.HERE), "fixtures", "link_addresses.json")
NAMED = os.environ.get("CAKE_SITE_BROWSERS")
BROWSERS = (NAMED or "chromium,webkit,firefox").split(",")


def elements(node):
    """Each element that rrweb tells of in a node, itself included."""
    if "attributes" in node:
        yield node
    for child in node.get("childNodes", []):
        yield from elements(child)


class LinkTokens(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        lacking = harness.missing()
        if lacking:
            raise unittest.SkipTest("browser tests need " + "; ".join(lacking))
        cls.secret = "zq" + secrets.token_urlsafe(12)
        with open(TABLE, encoding="utf-8") as f:
            rows = json.load(f)["addresses"]
        cls.given = [row.replace("{}", cls.secret) for row in rows]
        cls.wanted = [row.replace("{}", "*" * len(cls.secret)) for row in rows]

    def visit(self, browser):
        """(what the driver says, every event of the replay, all that was sent)"""
        out = harness.out_dir(f"link-tokens-{browser}")
        server = collector.serve(out)
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            walk = subprocess.run(["node", DRIVER, "--base", base, "--browser", browser, "--addresses",
                                   json.dumps(self.given)], check=False, capture_output=True, text=True,
                                  encoding="utf-8", timeout=harness.DRIVE_TIMEOUT_S,
                                  env=dict(os.environ, CAKE_PLAYWRIGHT=harness.playwright_dir()))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(0, walk.returncode, f"link_tokens.mjs in {browser}:\n{walk.stdout}{walk.stderr}")
        batches = uploads.unique(uploads.load(out))
        return json.loads(walk.stdout), [event for batch in batches for event in batch["e"]], json.dumps(batches)

    def test_no_token_is_sent_and_the_rest_of_each_address_is(self):
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                run, events, sent = self.visit(browser)
                if "missing" in run and not NAMED:
                    self.skipTest(f"{browser} is not installed: {run['missing']}")
                self.assertEqual(self.given, run["addresses"], "the page itself keeps them")
                self.assertNotIn(self.secret, sent)
                self.assertIn("/none.gif?w=640&sig=[picture]", sent)
                self.assertIn("/none.css?key=[style]", sent)
                for address in self.wanted[:2]:
                    self.assertIn(f'"formaction": "{address}"', sent, "where a button sends its form")
                self.assertIn('"data-state": ""', sent)
                self.assertNotIn("[beside a token", sent, "data for the page's scripts, in a link too")
                snapshot = next(event for event in events if event["type"] == uploads.RRWEB_FULL_SNAPSHOT)
                changes = [event["data"] for event in events
                           if event["type"] == uploads.RRWEB_INCREMENTAL and "adds" in event["data"]]
                found = {name: [] for name in ("first", "added", "in-map", "in-picture", "in-head")}
                for node in (snapshot["data"]["node"], *(add["node"] for change in changes for add in change["adds"])):
                    for element in elements(node):
                        attributes = element["attributes"]
                        if attributes.get("class") in found:
                            found[attributes["class"]].append(attributes["href"])
                self.assertEqual(self.wanted, found["first"])
                self.assertEqual(self.wanted[:1] * 3, found["in-map"] + found["in-picture"] + found["in-head"])
                self.assertEqual(sorted(self.wanted), sorted(found["added"]))
                self.assertEqual([*self.wanted, self.wanted[1]], [
                    change["attributes"]["href"] for data in changes for change in data["attributes"]
                    if "href" in change["attributes"]])
                framed = [each["attributes"] for each in elements(snapshot["data"]["node"])] + [
                    change["attributes"] for data in changes for change in data["attributes"]]
                self.assertEqual(["data:", *(row.replace("https://news.example", run["elsewhere"])
                                             for row in self.wanted[:2])],
                                 [attributes["rr_src"] for attributes in framed if "rr_src" in attributes])


if __name__ == "__main__":
    unittest.main()
