"""The page's address in what cake.js sends: in every batch (agentcake/static/src/transport.js) and where the replay
names the page (util.js, C.push), the parts alone in Node (tests/browser/batch_address_logic.mjs).

A page opened with a name and a password in its address (https://name:password@example.com/, as a test site behind
HTTP authentication may be) can carry an address of its site with them in its own: a script that sends the visitor to
the sign-in page with the address they came from writes it from document.URL or a link's href, which the browser made
whole with them. The replay named such a page without them, as PRIVACY.md says of the page's address, but every batch
also carries the address, and there they stayed, in its query string: cake stored them with the session and the upload
(sessions.url, batches.url), and the dashboard showed them.

Each way a batch goes is checked: when it is due, as the page is left (with keepalive), and kept in sessionStorage while
cake doesn't take it (it answers 503), then sent again by the tab's next page, as it was kept. A page that broke what
the cleaning of an address uses names itself without its query string. As each record asks for the address, it is
cleaned once for each address the page has, and again each time where that failed.

Skipped without node.
"""
import json
import os
import shutil
import subprocess
import unittest

from . import harness

DRIVER = os.path.join(harness.HERE, "batch_address_logic.mjs")
PASSWORD = "zqPASSzq"
TOKEN = "zqTOKENzq"
META = 4  # rrweb's event with the page's address


class BatchAddressLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise unittest.SkipTest("needs node")
        out = subprocess.run(["node", DRIVER], check=True, capture_output=True, text=True, encoding="utf-8",
                             timeout=60).stdout
        found = json.loads(out)
        cls.cases, cls.remembered = found["cases"], found["remembered"]

    def batches(self, case, way):
        sent = self.cases[case][way]
        self.assertTrue(sent, f"{case}: nothing went {way}")
        return [json.loads(upload["body"]) for upload in sent]

    def test_no_name_and_password_in_any_batch(self):
        for case in self.cases:
            for way in ("due", "left", "busy", "again"):
                for batch in self.batches(case, way):
                    text = json.dumps(batch)
                    with self.subTest(case=case, way=way, address=batch["u"]):
                        self.assertNotIn(PASSWORD, text)
                        self.assertNotIn(TOKEN, text)

    def test_the_batch_names_the_page_as_the_replay_does(self):
        for case in self.cases:
            for way in ("due", "left", "busy", "again"):
                for batch in self.batches(case, way):
                    meta = [event["data"]["href"] for event in batch["e"] if event["type"] == META]
                    with self.subTest(case=case, way=way):
                        self.assertEqual(meta, [batch["u"]])
                        self.assertTrue(batch["u"].startswith("https://shop.example/login?next=https"), batch["u"])

    def test_a_page_that_broke_the_cleaning_names_itself_without_its_query_string(self):
        for case in self.cases:
            with self.subTest(case=case):
                self.assertEqual(["https://shop.example/login"], [batch["u"] for batch in self.batches(case, "broken")])

    def test_the_address_is_cleaned_once_for_each_address_but_again_when_that_failed(self):
        (first, other, failed, again), sent = self.remembered["asked"], self.remembered["u"]
        self.assertEqual((1, 1), (first, other - first))  # however many records and batches asked for it
        self.assertGreaterEqual(failed - other, 2)  # each record and the batch: a failure is not remembered
        self.assertEqual(1, again - failed)
        self.assertNotIn(PASSWORD, json.dumps(sent))
        self.assertEqual(["https://shop.example/login?page=2", "https://shop.example/login",
                          "https://shop.example/login?page=3"], sent[1:])

    def test_what_was_kept_goes_again_as_it_was_kept(self):
        for case in self.cases:
            kept = self.cases[case]["parked"]
            with self.subTest(case=case):
                self.assertEqual(len(kept), 1)
                self.assertNotIn(PASSWORD, kept[0])
                self.assertEqual([upload["body"] for upload in self.cases[case]["again"]], kept)
                self.assertTrue(all(upload["keepalive"] for upload in self.cases[case]["left"]))


if __name__ == "__main__":
    unittest.main()
