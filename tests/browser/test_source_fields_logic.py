"""The campaign parameters of the page's address in what cake.js sends (agentcake/static/src/source.js), alone in Node
(tests/browser/source_fields_logic.mjs), for the addresses of tests/fixtures/campaign_queries.json.

A campaign parameter's value can carry another address with a secret in it, as a link in an e-mail may:
?utm_content=https://other.example/welcome?token=… The address that every batch carries had the secret masked
(transport.js), but each page record and each record that begins a session sent the value as it was, and cake kept it
with the session (session_web) and showed it. Each value is now masked on its own once it is cut, as the collector and
the cleaning of what an older version stored mask it (tests/test_campaign.py, with the same addresses): those see each
value alone, decoded and cut, not the query string that it came from. Masking the query string whole and then decoding
it would count a secret's characters as they were percent-encoded, and run on past an encoded & or #.

Skipped without node.
"""
import json
import os
import shutil
import subprocess
import unittest
from urllib.parse import parse_qsl, urlsplit

from agentcake import addresses
from . import harness

DRIVER = os.path.join(harness.HERE, "source_fields_logic.mjs")
with open(os.path.join(harness.ROOT, "agentcake", "data", "cakejs.json"), encoding="utf-8") as config:
    SOURCE = json.load(config)["script"]["source"]
SECRET = "zqTOKENzq"  # what stands for a secret in the addresses
LANDING = "https://shop.example/landing"


def sent_before(query):
    """{name: value} of an address's campaign values as cake.js before 0.6.9 sent them, worked out here as Python reads
    the address: the first value of each name, decoded, cut to as many units of UTF-16 as String.slice counts; an empty
    one left out."""
    found = {}
    for name, value in parse_qsl(urlsplit(LANDING + query).query, keep_blank_values=True):
        found.setdefault(name, value)
    units = 2 * SOURCE["max_chars"]
    return {name: value.encode("utf-16-le", "surrogatepass")[:units].decode("utf-16-le", "surrogatepass")
            for name, value in found.items() if name in SOURCE["campaign"] and value}


class SourceFieldsLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise unittest.SkipTest("needs node")
        out = subprocess.run(["node", DRIVER], check=True, capture_output=True, text=True, encoding="utf-8",
                             timeout=60).stdout
        cls.cases = json.loads(out)

    def test_cake_js_reads_each_value_as_python_does(self):
        for case in self.cases:
            with self.subTest(query=case["query"]):
                self.assertEqual(sent_before(case["query"]), case["before"])

    def test_each_value_is_masked_as_the_collector_and_the_cleaning_of_stored_ones_mask_it(self):
        for case in self.cases:
            with self.subTest(query=case["query"]):
                self.assertEqual({name: addresses.without_secrets(value)
                                  for name, value in sent_before(case["query"]).items()}, case["utm"])

    def test_no_value_keeps_a_secret(self):
        for case in self.cases:
            with self.subTest(query=case["query"]):
                self.assertNotIn(SECRET, json.dumps(case["utm"]))

    def test_values_without_a_secret_stay(self):
        plain = self.cases[-1]
        self.assertEqual({"utm_source": "newsletter", "utm_medium": "email", "utm_campaign": "spring"}, plain["utm"])


if __name__ == "__main__":
    unittest.main()
