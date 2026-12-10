"""The names on the lists: an entry's display name is its own, so that a row of docs/agents.md, the Confirms cell of
a range or a session's label says which entry it means; and NotebookLM is one entry, the one Google's range confirms.

    python3 -I -m unittest discover -s tests -p test_lists_display_names.py -v      (from the repository's folder)

ai.robots.txt listed NotebookLM's token twice, with "Google-" and without, and the lists held both as entries named
NotebookLM: Google's user-triggered fetcher range confirmed one, and the other stayed self-reported from the same
address. sources.json's aliases now join the token without "Google-" to Google's entry. Other display names that
PostHog gives to more than one of its patterns (a product's crawler and its user agent, or two programs of one
product) are SHARED: each still names its own entry, and they are left for a later list update.
"""
import collections
import json
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path[:0] = [ROOT, TESTS]
from agentcake.detect import lists, verdict_identity  # noqa: E402
from verdict_cases import CHROME_MAC, evidence, first_address  # noqa: E402

# PostHog gives one product's name to several of its patterns: a product's crawler and its user agent (ShapBot and
# Shap-User, KimiBot and Kimi-User), or two programs of one product (claude-code/ and claude-code-mcp-client). Each
# pattern still names its own entry, the page's kinds (Script bot or Agent) tell a crawler from an agent, and
# docs/agents.md shows each such name with the User-Agent text that tells it apart. Renaming them would change the
# labels people see, so they are left for a later list update, which decides them together.
SHARED = {"Awario", "Claude Code", "Cloudflare AI Search", "FirecrawlAgent", "Internet Archive", "Kimi", "OpenCode",
          "Shap", "img2dataset"}


class DisplayNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(lists.BUNDLED_DIR, "names.json"), encoding="utf-8") as f:
            cls.entries = json.load(f)["names"]

    def test_no_two_entries_share_a_display_name_but_those_left_for_a_later_list_update(self):
        shared = {name for name, count in collections.Counter(e["name"] for e in self.entries).items() if count > 1}
        self.assertEqual(shared - SHARED, set())

    def test_notebooklm_without_google_is_googles_notebooklm_which_its_range_confirms(self):
        self.assertEqual([e["id"] for e in self.entries if e["name"] == "NotebookLM"], ["google-notebooklm"])
        inside = first_address("google-user-triggered-fetchers")
        for token in ("Google-NotebookLM", "NotebookLM"):
            with self.subTest(token=token):
                found = verdict_identity.identify(evidence(uas=f"{CHROME_MAC} {token}", address=inside))
                self.assertEqual((found.entry["id"], found.status, found.via), ("google-notebooklm", "verified", "ip"))


if __name__ == "__main__":
    unittest.main()
