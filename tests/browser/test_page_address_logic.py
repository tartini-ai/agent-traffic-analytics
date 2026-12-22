"""The secrets in the address of a page or a frame, wherever a record names it: what cake.js masks there
(agentcake/static/src/util.js, C.withoutOwnSecrets) on its own in Node (tests/browser/page_address_logic.mjs). The same
in the real browsers is tests/browser/test_own_site_page_address.py.

A page with a secret in its address is told by what its address begins with, decoded: to its first ? or #. Wherever a
record has an address that begins so, the secrets in it are masked. Before, the record's text was compared with each
address that the page had had, as far as they were the same, and these stayed:
  - the rest of a token after a view of a single-page app with another one that begins as the first does, as JWTs do;
  - a ticket where the page's address holds its own, as a sign-in page that comes back to itself has it;
  - the page's address in that of a picture that tells an ad network of the visit, where it is written by escape(), by
    URLSearchParams, encoded twice, or not encoded;
  - the address that the page was opened with, once a visitor had gone through 20 more with a token in each.
And each ? or # of a text was looked at, in an address or not: a page with a token in its address stood still for
200 ms when its snapshot had 3 MB of them.

Skipped without node.
"""
import json
import os
import shutil
import subprocess
import unittest

from . import harness

DRIVER = os.path.join(harness.HERE, "page_address_logic.mjs")
MOST_MS = 1000  # loose, for a busy computer: each takes a few milliseconds


class PageAddressLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise unittest.SkipTest("needs node")
        out = subprocess.run(["node", DRIVER], check=True, capture_output=True, text=True, encoding="utf-8",
                             timeout=60).stdout
        cls.cases = json.loads(out)

    def masked(self, case, secrets, kept=()):
        record = self.cases[case]
        for secret in secrets:
            self.assertIn(secret, record["text"])
            self.assertNotIn(secret, record["kept"])
        for each in kept:
            self.assertIn(each, record["kept"])
        self.assertEqual(len(record["text"]), len(record["kept"]), "a secret is masked by as many characters")

    def test_another_token_that_begins_as_the_first_one_does(self):
        self.masked("another_token_that_begins_as_the_first", ["SECONDsecond", "eyJ"],
                    ['"https://shop.example/app?token=*'])

    def test_the_pages_own_address_in_its_own(self):
        self.masked("its_own_address_in_its_own", ["zqTICKETzq"],
                    ["?return=https://shop.example/sso?ticket=*", "&lang"])

    def test_another_address_that_carries_it_however_it_is_written(self):
        self.masked("carried_by_another_address", ["zqCARTzq"], ["&size=1x1", "&w=one", "&sz=two", "&z=3"])
        record = json.loads(self.cases["carried_by_another_address"]["kept"])
        for way, address in record.items():
            with self.subTest(way):
                self.assertIn("*" * len("zqCARTzq"), address)

    def test_what_follows_it_stays_and_so_do_other_addresses(self):
        self.masked("what_stays", ["zqHEREzq"], ["&back=/c/paper.png) no-repeat", "&back=/c/#one 1x,", "#two 2x",
                                                 "&back=/c/#colors", "/a/c?token=zqOTHERzq", "?q=(1)&token=*",
                                                 ') \\"https://shop.example/a/b?q=f(x)&token=*'])

    def test_a_frames_address(self):
        self.masked("in_a_frame", ["zqFRAMEzq"], ["https://shop.example/embed?ticket=*"])

    def test_the_address_that_the_page_was_opened_with_after_many_more(self):
        self.masked("after_many_views", ["zqOPENEDzq"], ["https://shop.example/start?token=*", "&ref=mail"])

    def test_its_address_written_decoded_where_its_path_is_not_ascii(self):
        """A browser percent-encodes such a path as UTF-8 (location.href), as the stored-replay cleaning decodes it."""
        self.masked("written_decoded", ["zqWORDSzq"], ["/商品/café?token=*", "&lang=en"])

    def test_a_page_without_a_secret_in_its_address_keeps_its_records_as_they_are(self):
        self.assertEqual(self.cases["no_secret"]["text"], self.cases["no_secret"]["kept"])

    def test_a_big_text_takes_no_longer_than_it_is_long(self):
        """Only the first ? or # after an address's beginning is looked at: 30 MB of them took seconds before, and are
        read in milliseconds now. A list of 30,000 links to parts of the page takes some tens: the page stands still
        meanwhile."""
        marks, links = self.cases["time"]["marks"], self.cases["time"]["list"]
        self.assertEqual((True, 0), (marks["same"], marks["left"]))
        self.assertEqual((False, 0), (links["same"], links["left"]))
        self.assertLess(marks["ms"], MOST_MS, marks)
        self.assertLess(links["ms"], MOST_MS, links)


if __name__ == "__main__":
    unittest.main()
