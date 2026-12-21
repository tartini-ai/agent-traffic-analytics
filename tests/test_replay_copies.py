"""What the web analytics tables copied of a record or an address that the cleaning of stored data changes: the path of
each page view (web_paths) and the campaign values of the entry source (session_web) become what the collector copies
of the same visit from a page with this version's cake.js (agentcake/web_props.py: cleaned and addresses_cleaned,
web_time.py), once. The cleaning run again changes nothing, and a batch that a page with the earlier cake.js sends after
the upgrade has its copies changed too, when the session is read again.

    python3 -I -m unittest discover -s tests -p test_replay_copies.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake import replay_cleanup, streams, upload, web_props  # noqa: E402
from agentcake.storage_config import SETTINGS, now_ms  # noqa: E402
from web_uploads import MINUTE_MS, T0, WebCase  # noqa: E402
from web_uploads import upload as an_upload  # noqa: E402

SITE = "https://shop.example:8443"
SIGNED = SITE.replace("://", "://name:pw@")  # the site's address with a name and a password in front of its host
SECRET = "zqTOKENzq"
OTHER = f"https://other.example/welcome?token={SECRET}"  # another site's address with a secret, in a campaign value
OLD, NEW = "a1" * 16, "b2" * 16  # the same visit: recorded by cake.js 0.6.8, and as cake.js 0.6.9 sends it
REFERRER = "https://www.example.org/private/path?q=secret-search-term"


def page(signed=True, t=T0):
    site = SIGNED if signed else SITE
    utm = {"utm_source": "mail", "utm_content": f"{site}/welcome",
           "utm_term": OTHER if signed else OTHER.replace(SECRET, "*" * len(SECRET))}
    return {"t": t, "ty": "page", "n": 1, "p": f"/go/{site}/x", "rd": "news.example", "utm": utm, "ck": [],
            "lang": "en-US", "tzo": 480}


def path(signed=True, t=T0 + 10, to="x"):
    return {"t": t, "ty": "path", "p": f"/go/{SIGNED if signed else SITE}/{to}"}


class Copies(WebCase):
    def visit(self, tab, signals, seq=0, address=f"{SITE}/go/{SIGNED}/x", t=T0):
        body = an_upload(seq, t, tab=tab, pv=tab[::-1], url=address, visitor=tab)  # each visit its own
        body["x"] = signals
        self.post(body)

    def two(self):
        """The visit as cake.js 0.6.8 recorded it, its campaign values copied as 0.6.8 copied them; and as 0.6.9 sends
        it."""
        self.visit(OLD, [page(), path(signed=False)])
        self.con.execute("UPDATE session_web SET utm_term=? WHERE session_id=?", (OTHER, OLD))
        self.con.commit()
        self.visit(NEW, [page(signed=False), path(signed=False)])

    def copies(self, tab):
        self.con.commit()
        return (self.rows("SELECT path, views FROM web_paths WHERE session_id=? ORDER BY path", tab),
                self.one("SELECT entry_t, referring_domain, utm_source, utm_medium, utm_campaign, utm_content, "
                         "utm_term, gad_source, click_ids, channel FROM session_web WHERE session_id=?", tab))

    def stored(self, tab):
        return [text for _, _, text in streams.read_events(self.con, tab, ["env"])]

    def clean(self):
        """A round of the cleaning, once the sessions uploaded so far are quiet."""
        streams.seal(self.con, force=True)
        self.con.commit()
        return replay_cleanup.Cleanup().step(now_ms() + SETTINGS["mask_quiet_ms"] + MINUTE_MS)

    def test_the_copies_become_what_the_visit_from_this_version_s_cake_js_has(self):
        self.two()
        self.assertNotEqual(self.copies(NEW), self.copies(OLD))
        self.assertEqual(1, self.clean()["masked"])
        self.assertEqual(self.copies(NEW), self.copies(OLD))
        self.assertEqual([(f"/go/{SITE}/x", 2)], self.copies(OLD)[0], "two paths that became one add up")

    def test_the_cleaning_again_changes_nothing(self):
        self.two()
        self.clean()
        cleaned = self.copies(OLD), self.stored(OLD)
        self.con.execute("DELETE FROM replays_read WHERE session_id=?", (OLD,))
        self.con.commit()
        self.assertEqual(1, self.clean()["masked"], "read again, and nothing more masked")
        self.assertEqual(cleaned, (self.copies(OLD), self.stored(OLD)))

    def test_a_copy_changes_once_however_often_it_is_told(self):
        self.two()
        changed = [(upload.record_text(page()), upload.record_text(page(signed=False)))]
        for _ in range(3):
            web_props.cleaned(self.con, OLD, changed)
        self.assertEqual(self.copies(NEW), self.copies(OLD))

    def test_a_batch_that_a_page_with_the_earlier_cake_js_sends_after_the_upgrade(self):
        self.two()
        self.clean()
        self.visit(OLD, [path(to="y")], seq=1, t=T0 + MINUTE_MS)
        self.visit(NEW, [path(signed=False, to="y")], seq=1, t=T0 + MINUTE_MS)
        self.assertNotEqual(self.copies(NEW), self.copies(OLD), "the collector copies what the page sent")
        self.clean()
        self.assertEqual(self.copies(NEW), self.copies(OLD))

    def test_a_copy_that_another_record_made_stays(self):
        """The entry source comes from the earliest page record; a later one's values aren't its."""
        self.visit(OLD, [page(signed=False), page(t=T0 + MINUTE_MS)])
        self.con.commit()
        before = self.copies(OLD)[1]
        web_props.cleaned(self.con, OLD, [(upload.record_text(page(t=T0 + MINUTE_MS)),
                                           upload.record_text(page(signed=False, t=T0 + MINUTE_MS)))])
        self.assertEqual(before, self.copies(OLD)[1])

    def intent_bases(self):
        return dict(self.rows("SELECT w.session_id, v.intent_basis FROM session_web w "
                              "JOIN visits v ON v.id = w.visit_id"))

    def keep_intents(self):
        self.con.execute("UPDATE visits SET intent_basis=?", ("kept",))
        self.con.commit()

    def test_the_likely_intent_is_worked_out_again_where_a_record_s_path_changed(self):
        """Its reasons name a page by its path (intent.py)."""
        self.two()
        self.keep_intents()
        self.clean()
        self.assertEqual({OLD: None, NEW: "kept"}, self.intent_bases())

    def test_and_where_the_path_of_an_address_changed(self):
        """An address of a batch that an older AgentCake kept as it came (that of the session itself makes the intent
        stale on its own: schema.sql)."""
        address = f"{SITE}/go/{SIGNED}/x"
        for tab in (OLD, NEW):
            self.visit(tab, [{"t": T0, "ty": "page", "n": 1, "ref": ""}], address=address)
        self.con.execute("UPDATE batches SET url=? WHERE session_id=?", (address, OLD))
        self.keep_intents()
        self.clean()
        self.assertEqual({OLD: None, NEW: "kept"}, self.intent_bases())

    def test_what_was_copied_of_an_address_changes_with_it(self):
        """A session of cake.js 0.4.0 or 0.4.1: no path and no campaign values in its page record, so a later version
        described it from the addresses that AgentCake kept as they came."""
        address = f"{SITE}/go/{SIGNED}/x?utm_source=mail&utm_content={OTHER}"
        for tab in (OLD, NEW):
            self.visit(tab, [{"t": T0, "ty": "page", "n": 1, "ref": REFERRER}], address=address)
        self.con.execute("UPDATE sessions SET url=? WHERE id=?", (address, OLD))
        self.con.execute("UPDATE batches SET url=? WHERE session_id=?", (address, OLD))
        self.con.execute("DELETE FROM session_web")
        self.con.execute("DELETE FROM web_paths")
        web_props.fill(self.con, [OLD, NEW])
        self.con.execute("UPDATE session_web SET utm_content=? WHERE session_id=?", (OTHER, OLD))
        self.assertNotEqual(self.copies(NEW), self.copies(OLD))
        self.clean()
        self.assertEqual(self.copies(NEW), self.copies(OLD))
        self.assertEqual([(f"/go/{SITE}/x", 1)], self.copies(OLD)[0])


if __name__ == "__main__":
    unittest.main()
