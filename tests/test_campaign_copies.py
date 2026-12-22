"""The campaign values that the web analytics tables copied of a visit recorded before 0.6.9 (session_web,
agentcake/web_props.py), once the cleaning of stored data has masked them: each value on its own, as this version's
cake.js sends it (campaign.py), whichever the cleaning reads first, the page record that holds the values or the landing
address that they came from; and alike for a visit that only its landing address described (cake.js before 0.4.2).

An AgentCake before 0.6.9 kept the landing address as it came, and the cleaning masks the secrets in its query string
whole (url_cleanup.py): there a secret counts its characters as they were percent-encoded, and runs on past an encoded
& or #. Read from that address, ?utm_term=https://other.example/?token=ab%2Bcd would give token=******* where the value
masked on its own, as the page record holds it, gives token=*****.

    python3 -I -m unittest discover -s tests -p test_campaign_copies.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake import replay_cleanup, replay_rules, streams, upload, web_props  # noqa: E402
from agentcake.storage_config import SETTINGS, now_ms  # noqa: E402
from web_uploads import MINUTE_MS, T0, WebCase, page_record  # noqa: E402
from web_uploads import upload as an_upload  # noqa: E402

SITE = "https://shop.example"
LANDING = (f"{SITE}/landing?utm_source=mail&utm_term=https://other.example/?token=ab%2Bcd"
           "&utm_content=news%26token%3Dabc%26next%3D%2Forders")
RAW = {"utm_source": "mail", "utm_term": "https://other.example/?token=ab+cd",
       "utm_content": "news&token=abc&next=/orders"}  # as the page record of cake.js 0.6.8 holds them, and 0.6.8 copied
SENT = {"utm_source": "mail", "utm_term": "https://other.example/?token=*****",
        "utm_content": "news&token=***&next=/orders"}  # as cake.js 0.6.9 sends them: each value masked on its own
SIGNED = ("&utm_medium=https://name:pw@shop.example/welcome", {"utm_medium": "https://name:pw@shop.example/welcome"},
          {"utm_medium": "https://shop.example/welcome"})  # a value with a name and a password in front of the site
NEW, FIRST, SECOND, EARLY = "b2" * 16, "c3" * 16, "d4" * 16, "e5" * 16
NAMES = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "gad_source")
SOURCE = {"rd": "news.example"}


class CampaignCopies(WebCase):
    def visit(self, tab, signals, url):
        body = an_upload(0, T0, tab=tab, pv=tab[::-1], visitor=tab, url=url)  # each visit its own
        body["x"] = signals
        self.post(body)

    def kept_by_0_6_8(self, tab, copied, landing=LANDING):
        """The visit as AgentCake 0.6.8 kept it: its landing address as it came, and the campaign values it copied."""
        self.con.execute("UPDATE sessions SET url=? WHERE id=?", (landing, tab))
        self.con.execute("UPDATE batches SET url=? WHERE session_id=?", (landing, tab))
        self.con.execute(f"UPDATE session_web SET {', '.join(f'{name}=?' for name in copied)} WHERE session_id=?",
                         (*copied.values(), tab))
        self.con.commit()

    def recorded_by_0_6_8(self, tab):
        self.visit(tab, [page_record(T0, utm=RAW, **SOURCE)], LANDING)
        self.kept_by_0_6_8(tab, RAW)

    def copied(self, tab, columns=(*NAMES, "channel")):
        self.con.commit()
        return dict(zip(columns, self.one(f"SELECT {', '.join(columns)} FROM session_web WHERE session_id=?", tab)))

    def clean(self):
        """A round of the cleaning, once the sessions uploaded so far are quiet."""
        streams.seal(self.con, force=True)
        self.con.commit()
        return replay_cleanup.Cleanup().step(now_ms() + SETTINGS["mask_quiet_ms"] + MINUTE_MS)

    def address_cleaned(self, tab, landing=LANDING):
        """What url_cleanup.py tells the web tables of the landing address it changed."""
        web_props.addresses_cleaned(self.con, web_props.LANDING, [(replay_rules.page_as_sent(landing), tab, landing)])

    def test_each_value_masked_on_its_own_whichever_the_cleaning_reads_first(self):
        self.visit(NEW, [page_record(T0, utm=SENT, **SOURCE)], LANDING)
        self.assertEqual(SENT, {name: value for name, value in self.copied(NEW, NAMES).items() if value})
        record, masked = (upload.record_text(page_record(T0, utm=utm, **SOURCE)) for utm in (RAW, SENT))
        for tab, order in ((FIRST, "the page record first"), (SECOND, "the landing address first")):
            with self.subTest(order):
                self.recorded_by_0_6_8(tab)
                steps = [lambda: web_props.cleaned(self.con, tab, [(record, masked)]),
                         lambda: self.address_cleaned(tab)]
                for step in steps if tab == FIRST else reversed(steps):
                    step()
                self.assertEqual(self.copied(NEW), self.copied(tab))

    def test_so_after_a_round_of_the_cleaning(self):
        self.visit(NEW, [page_record(T0, utm=SENT, **SOURCE)], LANDING)
        self.recorded_by_0_6_8(FIRST)
        self.assertNotEqual(self.copied(NEW), self.copied(FIRST))
        self.clean()
        self.assertEqual(self.copied(NEW), self.copied(FIRST))

    def test_so_for_a_visit_that_only_its_landing_address_described(self):
        """cake.js before 0.4.2 sent no campaign values: AgentCake took them from the landing address (fill). The
        environment record gave the session its language and time zone offset all the same."""
        landing, raw, sent = LANDING + SIGNED[0], {**RAW, **SIGNED[1]}, {**SENT, **SIGNED[2]}
        self.visit(EARLY, [{"t": T0, "ty": "page", "n": 1, "ref": ""},
                           {"t": T0 + 2, "ty": "env", "env": {"language": "en-US", "tzOffset": 480}}], landing)
        self.con.execute("UPDATE sessions SET url=? WHERE id=?", (landing, EARLY))
        self.con.execute("DELETE FROM session_web WHERE session_id=?", (EARLY,))
        self.con.execute("DELETE FROM web_paths WHERE session_id=?", (EARLY,))
        web_props.fill(self.con, [EARLY])
        self.kept_by_0_6_8(EARLY, raw, landing)
        self.assertEqual(("en-US", 480), self.one("SELECT language, tz_offset FROM session_web WHERE session_id=?",
                                                  EARLY))
        self.clean()
        self.assertEqual(sent, {name: value for name, value in self.copied(EARLY, NAMES).items() if value})

    def test_the_cleaning_again_changes_nothing(self):
        self.recorded_by_0_6_8(FIRST)
        self.clean()
        once = self.copied(FIRST)
        self.con.execute("DELETE FROM replays_read WHERE session_id=?", (FIRST,))
        self.con.commit()
        self.clean()
        self.address_cleaned(FIRST)
        self.assertEqual(once, self.copied(FIRST))


if __name__ == "__main__":
    unittest.main()
