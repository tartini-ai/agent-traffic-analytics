"""The address of the page a visitor came from, which cake.js 0.4.0 and 0.4.1 kept whole in each page record (`ref`):
PRIVACY.md says AgentCake keeps only its domain, and cake.js has sent only that since 0.4.2 (`rd`). The cleaning of
stored data keeps only the origin of such an address, which the referring domain is read from (web_props.py):
agentcake/replay_mask.py.

    python3 -I -m unittest discover -s tests -p test_replay_referrer.py -v      (from the AgentCake folder)
"""
import json
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake import replay_cleanup, streams, upload, web_props  # noqa: E402
from agentcake.replay_mask import Masker  # noqa: E402
from test_replay_cleanup import NOW, T0, Store  # noqa: E402
from test_replay_own_address import SECRET, SITE, environment, own  # noqa: E402

SEARCH = f"https://search.example/results?q=tea+for+two&token={SECRET}"  # another site's, with its query
OPENED = own(SECRET, "/reset")  # a page of the site itself, in another tab: not one of the session's own pages
CUT = "\ud83d"  # the first half of an emoji, which has the record stored with every character beyond ASCII escaped


def page_record(referrer, at=4, **more):
    """A page record as cake.js 0.4.0 and 0.4.1 sent it."""
    return environment("page", at, n=1, build="0.4.1", ref=referrer, nav="navigate", t0=1763100000000, ran=812,
                       prerendering=False, vis="visible", hf=True, hist=2, hook_dom=False, consent="load", **more)


class Referrer(unittest.TestCase):
    """What the cleaning keeps of the referring page's address in one stored page record."""

    def kept(self, record):
        """(the record as the cleaning keeps it, its stored text before and after, how many places changed)"""
        text, masker = upload.record_text(record), Masker(addresses=[own(SECRET, "/home")])
        kept = masker.signals(text, "pv")
        return json.loads(kept), text, kept, masker.places

    def test_another_site_s_address_keeps_only_its_origin(self):
        record, _, _, places = self.kept(page_record(SEARCH))
        self.assertEqual(("https://search.example/", 1), (record["ref"], places))
        self.assertEqual(dict(page_record(SEARCH), ref="https://search.example/"), record, "the rest stays")

    def test_so_does_a_page_of_the_site_opened_in_another_tab(self):
        record, _, kept, _ = self.kept(page_record(OPENED))
        self.assertEqual(f"{SITE}/", record["ref"])
        self.assertNotIn(SECRET, kept)

    def test_the_referring_domain_stays_what_it_was(self):
        """web_props.fill reads an older session's referring domain from it, as the dashboard shows it."""
        for referrer, domain in ((SEARCH, "search.example"), (OPENED, "shop.example:8443")):
            record, _, _, _ = self.kept(page_record(referrer))
            self.assertEqual((domain, domain), (web_props._domain(referrer), web_props._domain(record["ref"])))

    def test_an_origin_or_none_stays_as_it_is(self):
        """As a browser sends a referrer under the default policy (strict-origin-when-cross-origin), or none."""
        for referrer in ("https://www.google.com/", ""):
            _, text, kept, places = self.kept(page_record(referrer))
            self.assertEqual((text, 0), (kept, places), referrer)

    def test_only_a_page_record_holds_one(self):
        record = environment("auto", ref=SEARCH, globalsAtLoad={})
        _, text, kept, _ = self.kept(record)
        self.assertEqual(text, kept)

    def test_one_stored_with_every_character_beyond_ascii_escaped_keeps_only_its_origin_too(self):
        record, text, kept, _ = self.kept(page_record(SEARCH, note=f"tea{CUT}"))
        self.assertTrue(text.isascii() and kept.isascii(), "stored escaped, and kept so")
        self.assertEqual(("https://search.example/", f"tea{CUT}"), (record["ref"], record["note"]))


class Cleaned(Store):
    def test_the_stored_record_keeps_only_the_origin(self):
        self.con.execute("INSERT INTO sessions(id, start_ms, end_ms) VALUES('s', ?, ?)", (T0, T0 + 2))
        streams.append(self.con, "s", "env", [(T0 + 2, page_record(SEARCH, T0 + 2), "pv")], T0 + 2)
        streams.seal(self.con, T0 + 2, force=True)
        self.con.commit()
        state = replay_cleanup.Cleanup().step(NOW)
        self.assertEqual((1, 1, []), (state["sessions"], state["masked"], state["failed"]))
        stored = [json.loads(text) for _, _, text in streams.read_events(self.con, "s", ["env"])]
        self.assertEqual(["https://search.example/"], [record["ref"] for record in stored])


if __name__ == "__main__":
    unittest.main()
