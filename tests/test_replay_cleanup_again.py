"""The cleanup of the stored replays past its first look at each (agentcake/replay_cleanup.py): a replay read twice is
counted once, and what an older version records after the cleanup ended is masked too.

    python3 -I -m unittest discover -s tests -p test_replay_cleanup_again.py -v      (from the AgentCake folder)
"""
import errno
import os
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path[:0] = [ROOT, TESTS]
from agentcake import delete, replay_cleanup, replay_mask, store  # noqa: E402
from agentcake.storage_config import SETTINGS, ms_from_days  # noqa: E402
from test_replay_cleanup import DAY, LOOK_AGAIN, NOW, T0, TOKEN, Store, form  # noqa: E402
from test_replay_mask import snapshot, word  # noqa: E402

LATER = NOW + SETTINGS["mask_quiet_ms"] + LOOK_AGAIN  # a replay that got more at NOW is quiet again
ENDED = NOW + ms_from_days(SETTINGS["mask_days"])
NOT_READ = mock.patch.object(replay_mask, "Masker", side_effect=AssertionError("read"))


def plain(at):
    """A snapshot of a page with nothing to mask."""
    return dict(snapshot(word(2, "public")), timestamp=at)


class CountedOnce(Store):
    def counts(self):
        state = self.state()
        return state["sessions"], state["masked"], state["places"]

    def test_a_replay_that_got_more_is_read_twice(self):
        self.visit("s", [form(T0)])
        self.visit("plain", [plain(T0)])
        replay_cleanup.Cleanup().step(NOW)
        self.assertEqual((2, 1, 1), self.counts())
        self.visit("s", [form(NOW)])
        self.visit("plain", [plain(NOW)])
        replay_cleanup.Cleanup().step(LATER)
        self.assert_cleaned("s")
        self.assertEqual((2, 1, 2), self.counts())

    def test_one_that_has_something_to_mask_only_in_what_it_got(self):
        self.visit("s", [plain(T0)])
        cleanup = replay_cleanup.Cleanup()
        cleanup.step(NOW)
        self.visit("s", [form(NOW)])
        cleanup.step(LATER)
        self.assertEqual((1, 1, 1), self.counts())

    def test_one_that_was_read_without_a_change_in_between(self):
        for at, private in ((T0, True), (NOW, False), (LATER, True)):
            self.visit("s", [form(at) if private else plain(at)])
            replay_cleanup.Cleanup().step(at + DAY)
        self.assert_cleaned("s")
        self.assertEqual((1, 1, 2), self.counts())

    def test_one_whose_round_was_cut_short(self):
        self.visit("plain", [plain(T0)])
        self.visit("s", [form(T0 + 1)])
        cleanup, full = replay_cleanup.Cleanup(), OSError(errno.ENOSPC, "No space left on device")
        with mock.patch("agentcake.replay_chunks.os.fsync", side_effect=full), self.assertRaises(OSError):
            cleanup.step(NOW)
        self.assertEqual((0, 0, 0), self.counts())
        cleanup.step(NOW)
        self.assertEqual((2, 1, 1), self.counts())


    def test_a_session_deleted_leaves_no_id_behind(self):
        """One before the round, read, and one while the round goes on."""
        for n, sid in enumerate(("first", "second", "third")):
            self.visit(sid, [plain(T0 + n)])
        cleanup, read = replay_cleanup.Cleanup(), replay_cleanup._masked

        def deleting(con, session_id, *rest):
            if session_id == "third":
                delete.delete_sessions(["second"], NOW)
            return read(con, session_id, *rest)

        with mock.patch.object(replay_cleanup, "_masked", deleting):
            cleanup.step(NOW)
        delete.delete_sessions(["first"], NOW)
        self.assertEqual([("third",)], self.con.execute("SELECT session_id FROM replays_read").fetchall())
        kept = self.con.execute("SELECT value FROM settings").fetchall()
        self.assertEqual([], [value for value in kept if "first" in value or "second" in value or "third" in value])


    def test_one_deleted_before_it_is_read_again_counts_no_more_than_once(self):
        self.visit("s", [form(T0)])
        self.visit("s", [form(T0 + DAY // 2)], sealed=False)  # it waits for this one to be in a file
        cleanup = replay_cleanup.Cleanup()
        self.assertEqual(["s"], cleanup.step(NOW)["failed"])
        delete.delete_sessions(["s"], NOW)
        cleanup.step(NOW + LOOK_AGAIN)
        self.assertEqual((1, 0, 0), self.counts())
        self.assertEqual([], self.state()["failed"])


class AnOlderVersionAgain(Store):
    """The cleanup has ended; AgentCake 0.6.8 runs on the same data for a while, then this version again."""

    def setUp(self):
        super().setUp()
        self.visit("before", [form(T0)])
        cleanup = replay_cleanup.Cleanup()
        for at in range(NOW, ENDED + 1, DAY):
            cleanup.step(at)
        self.assertEqual(ENDED, self.state()["ended_ms"])

    def test_what_it_recorded_is_masked_and_pages_still_open_have_their_time_again(self):
        self.visit("own", [form(ENDED + 1)])  # this version's: it would hold nothing to mask
        replay_cleanup.Cleanup().step(ENDED + DAY)
        self.visit("between", [form(ENDED + 3 * DAY)])
        back = ENDED + 4 * DAY
        state = replay_cleanup.Cleanup().step(back)
        self.assert_cleaned("between")
        self.assert_untouched("own")
        self.assertEqual((None, back + ms_from_days(SETTINGS["mask_days"])), (state["ended_ms"], state["until_ms"]))
        self.assertEqual((2, 2), (state["sessions"], state["masked"]))

    def test_this_versions_own_visits_are_not_read(self):
        cleanup = replay_cleanup.Cleanup()
        with NOT_READ:
            for day in range(1, 5):
                self.visit(f"own-{day}", [form(ENDED + day * DAY)])
                cleanup.step(ENDED + day * DAY + LOOK_AGAIN)
            replay_cleanup.Cleanup().step(ENDED + 5 * DAY)  # started again
        self.assertEqual(ENDED, self.state()["ended_ms"])

    def test_nor_after_cake_was_stopped_for_days(self):
        with NOT_READ:
            replay_cleanup.Cleanup().step(ENDED + 20 * DAY)
        self.assertEqual(ENDED, self.state()["ended_ms"])

    def test_nor_one_that_came_after_the_start_and_before_the_first_round(self):
        start = ENDED + 20 * DAY
        cleanup = replay_cleanup.Cleanup(started_ms=start)
        self.visit("early", [form(start + 1)])
        with NOT_READ:
            cleanup.step(start + SETTINGS["maintenance_tick_ms"])
        self.assertEqual(ENDED, self.state()["ended_ms"])

    def test_nor_after_the_computer_slept_for_days_while_cake_ran(self):
        cleanup = replay_cleanup.Cleanup()
        cleanup.step(ENDED + DAY)
        self.visit("awake", [form(ENDED + 5 * DAY)])  # it comes before the first round after the sleep
        with NOT_READ:
            cleanup.step(ENDED + 5 * DAY + 1)
        self.assertEqual(ENDED, self.state()["ended_ms"])

    def test_the_settings_are_written_once_a_day_at_most(self):
        cleanup = replay_cleanup.Cleanup()
        cleanup.step(ENDED + DAY)
        with mock.patch.object(store, "set_setting", side_effect=AssertionError("written")):
            cleanup.step(ENDED + 2 * DAY - 1)


class AnOlderVersionBeforeTheEnd(Store):
    def test_nothing_is_passed_over(self):
        for n, sid in enumerate(("read", "left")):
            self.visit(sid, [form(T0 + n)])
        replay_cleanup.Cleanup().step(NOW, deadline=0)
        self.assert_untouched("left")
        self.visit("between", [form(NOW + 3 * DAY)])
        state = replay_cleanup.Cleanup().step(NOW + 4 * DAY)
        self.assert_cleaned("read", "left", "between")
        self.assertEqual((3, 3, 3), (state["sessions"], state["masked"], state["places"]))


if __name__ == "__main__":
    unittest.main()
