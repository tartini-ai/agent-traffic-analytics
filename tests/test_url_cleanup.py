"""The page addresses stored with each session and each upload, without the secrets that an AgentCake before 0.6.9 kept
in them: agentcake/url_cleanup.py, which the cleanup of the stored replays (replay_cleanup.py) runs first.

    python3 -I -m unittest discover -s tests -p test_url_cleanup.py -v      (from the AgentCake folder)

The address in a replay: test_replay_links.py. The addresses that come in now: test_upload.py.
"""
import json
import os
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import addresses, replay_cleanup, store, visit_batches, web_time  # noqa: E402
from agentcake.api import pages  # noqa: E402
from agentcake.datafiles import sizes  # noqa: E402
from agentcake.storage_config import SETTINGS, ms_from_days  # noqa: E402
from test_replay_cleanup import NOW, T0, TOKEN, Store, form  # noqa: E402

SITE = "https://shop.example"
HOUR = ms_from_days(1) // 24
NOT_READ = mock.patch.object(addresses, "without_secrets", side_effect=AssertionError("read"))


def reset(secret=TOKEN):
    """The address of a page that a link in an e-mail opened."""
    return f"{SITE}/reset?token={secret}&utm_source=news&gclid=Cj0"


MASKED = reset("*" * len(TOKEN))


class Stored(Store):
    def uploaded(self, sid, *urls, at=T0, view="pv"):
        """A session and its uploads as an older version stored them: each address as the page had it."""
        self.con.execute("INSERT INTO sessions(id, start_ms, end_ms, url) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE "
                         "SET url=COALESCE(url, excluded.url)", (sid, at, at, next(filter(None, urls), None)))
        self.con.executemany("INSERT INTO batches(session_id, pv, seq, recv_ms, t, url, n_rrweb, n_raw, n_env) "
                             "VALUES(?,?,?,?,?,?,0,0,0)", [(sid, view, n, at, at, url) for n, url in enumerate(urls)])
        self.con.commit()

    def urls(self, sid):
        """[the session's address, then that of each upload]"""
        return [url for (url,) in self.con.execute("SELECT url FROM sessions WHERE id=?", (sid,)).fetchall()
                + self.con.execute("SELECT url FROM batches WHERE session_id=? ORDER BY pv, seq", (sid,)).fetchall()]

    def held(self):
        """How many stored addresses hold the token."""
        return sum(self.con.execute(f"SELECT COUNT(*) FROM {table} WHERE instr(url, ?)", (TOKEN,)).fetchone()[0]
                   for table in ("sessions", "batches"))


class Masked(Stored):
    def test_in_every_session_and_upload_with_a_replay_or_without(self):
        self.uploaded("bare", reset(), f"{SITE}/account?page=2", None, reset())
        self.visit("s", [form(T0)])
        self.uploaded("s", reset())
        self.uploaded("plain", f"{SITE}/search?q=token&utm_source=news")
        replay_cleanup.Cleanup().step(NOW)
        self.assertEqual([MASKED, MASKED, f"{SITE}/account?page=2", None, MASKED], self.urls("bare"))
        self.assertEqual([MASKED, MASKED], self.urls("s"))
        self.assertEqual([f"{SITE}/search?q=token&utm_source=news"] * 2, self.urls("plain"))
        self.assert_cleaned("s")
        self.assertEqual(5, self.state()["addresses"])

    def test_and_a_name_and_a_password_in_each_address_of_its_site_that_it_holds(self):
        """As cake.js takes them out since 0.6.9 (test_upload.py), here as a script wrote such an address there."""
        signed = f"{SITE}/login?next=https%3A%2F%2Fadmin%3AzqPASSzq%40shop.example%2Faccount"
        self.uploaded("s", signed, f"{signed}&key={TOKEN}")
        replay_cleanup.Cleanup().step(NOW)
        kept = signed.replace("admin%3AzqPASSzq%40", "")
        self.assertEqual([kept, kept, f"{kept}&key={'*' * len(TOKEN)}"], self.urls("s"))
        self.assertEqual(3, self.state()["addresses"])

    def test_the_session_page_shows_it_so(self):
        self.uploaded("s", reset(), f"{SITE}/account?key={TOKEN}")
        replay_cleanup.Cleanup().step(NOW)
        shown = pages.views(self.con, "s")
        self.assertEqual([MASKED.removeprefix(SITE), "/account?key=" + "*" * len(TOKEN)],
                         [address.path for address in shown["pv"]])

    def test_what_the_judge_and_the_statistics_read_of_an_address_stays(self):
        with open(os.path.join(TESTS, "fixtures", "link_addresses.json"), encoding="utf-8") as f:
            rows = [row.replace("{}", TOKEN) for row in json.load(f)["addresses"]]
        cap = sizes()["max_chars"]["url"]
        rows.append((reset() + "&next=" + "a" * cap)[:cap])  # one the collector cut
        for n, row in enumerate(rows):
            self.uploaded(f"s{n}", row)

        def read():
            found = []
            for n in range(len(rows)):
                (parts, whole), = visit_batches.first_urls(self.con, f"s{n}").values()
                paths = [(view, web_time._path(url)) for view, url, _ in web_time.batch_rows(self.con, f"s{n}")]
                found.append((visit_batches.page_mark(parts), parts.path, whole, paths))
            return found
        before, in_path = read(), sum(TOKEN in row.partition("?")[0].partition("#")[0] for row in rows)
        replay_cleanup.Cleanup().step(NOW)
        self.assertEqual((2 * in_path, before), (self.held(), read()))  # the path stays whole, as it is what tells

    def test_nothing_is_written_where_no_address_holds_a_secret(self):
        self.uploaded("s", f"{SITE}/search?q=roses", None)
        with mock.patch.object(store, "in_turn", side_effect=AssertionError("written")):
            replay_cleanup.Cleanup().step(NOW)
        self.assertEqual(0, self.state()["addresses"])


class WhenItRuns(Stored):
    def test_before_the_replays_a_few_addresses_at_a_time(self):
        for n in range(3):
            self.uploaded(f"s{n}", reset(), reset())
        self.visit("replay", [form(T0)])
        cleanup = replay_cleanup.Cleanup(dict(SETTINGS, mask_batch_addresses=2))
        left = [self.held()]
        while left[-1] and len(left) < 10:
            cleanup.step(NOW, deadline=0)
            left.append(self.held())
            self.assertLessEqual(left[-2] - left[-1], 2)
        self.assertEqual((9, 0), (left[0], left[-1]))
        self.assert_untouched("replay")
        for _ in range(2):
            cleanup.step(NOW, deadline=0)
        self.assert_cleaned("replay")
        self.assertEqual(9, self.state()["addresses"])

    def test_once_after_a_start(self):
        self.uploaded("s", reset())
        cleanup = replay_cleanup.Cleanup()
        cleanup.step(NOW)
        with NOT_READ:
            cleanup.step(NOW + HOUR)
        replay_cleanup.Cleanup().step(NOW + 2 * HOUR)
        self.assertEqual(2, self.state()["addresses"], "each counts once")

    def test_what_it_masked_is_counted_with_it_also_when_agentcake_stops_right_after(self):
        """So cake.db is written anew then too (replay_rewrite.py)."""
        self.uploaded("s", reset())
        turn = store.in_turn

        def stopped(work):
            turn(work)
            raise SystemExit
        with mock.patch.object(store, "in_turn", stopped), self.assertRaises(SystemExit):
            replay_cleanup.Cleanup().step(NOW)
        state = self.state()
        self.assertEqual((1, 1, NOW), (self.held(), state["addresses"], state["masked_ms"]), "the session's is masked")

    def test_again_where_an_older_version_ran_in_between_the_same_day(self):
        self.uploaded("s", reset())
        replay_cleanup.Cleanup().step(NOW)
        self.uploaded("between", reset(), at=NOW + HOUR)
        replay_cleanup.Cleanup().step(NOW + 2 * HOUR)
        self.assertEqual(0, self.held())

    def test_again_where_an_older_version_ran_after_its_end(self):
        self.uploaded("s", reset())
        end = NOW + ms_from_days(SETTINGS["mask_days"])
        replay_cleanup.Cleanup(started_ms=NOW).step(NOW)
        replay_cleanup.Cleanup(started_ms=end).step(end)
        self.assertEqual(end, self.state()["ended_ms"])
        with NOT_READ:
            replay_cleanup.Cleanup(started_ms=end + 1).step(end + 1)
        later = end + ms_from_days(3)
        self.uploaded("between", reset(), at=later)
        replay_cleanup.Cleanup(started_ms=later + 1).step(later + 1)
        self.assertEqual(0, self.held())

    def test_an_address_that_changed_or_went_meanwhile_is_left(self):
        self.uploaded("s", reset(), reset())
        self.uploaded("gone", reset())
        turn = store.in_turn

        def meanwhile(work):
            self.con.execute("UPDATE batches SET url='https://shop.example/' WHERE session_id='s' AND seq=1")
            for table, key in (("sessions", "id"), ("batches", "session_id")):
                self.con.execute(f"DELETE FROM {table} WHERE {key}='gone'")
            self.con.commit()
            return turn(work)
        with mock.patch.object(store, "in_turn", meanwhile):
            replay_cleanup.Cleanup().step(NOW)
        self.assertEqual([MASKED, MASKED, "https://shop.example/"], self.urls("s"))
        self.assertEqual(([], 2), (self.urls("gone"), self.state()["addresses"]))

    def test_after_a_test_version_of_0_6_9_that_did_not_do_it(self):
        self.uploaded("s", reset())
        cleanup = replay_cleanup.Cleanup()
        cleanup.step(NOW)
        state = store.setting(self.con, replay_cleanup.KEY)
        del state["addresses"]
        store.set_setting(self.con, replay_cleanup.KEY, state, NOW)
        self.con.execute("UPDATE batches SET url=?", (reset(),))
        self.con.commit()
        replay_cleanup.Cleanup().step(NOW + HOUR)
        self.assertEqual((0, 1), (self.held(), self.state()["addresses"]))


if __name__ == "__main__":
    unittest.main()
