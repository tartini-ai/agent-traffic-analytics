"""cake.db written anew in the first night after the stored replays were masked, and once more at the end of the
cleanup's days for the pages that were still open then: agentcake/replay_rewrite.py.

    python3 -I -m unittest discover -s tests -p test_replay_rewrite.py -v      (from the AgentCake folder)

A visit's last seconds wait in the database until they go to a file, and their place there isn't wiped: what 0.6.8's
cake.js sent stays in the file, where no row points, though the replay is masked. That is SQLite as it comes, and the
tests have it so; Debian and Ubuntu build theirs to wipe what is deleted.
"""
import contextlib
import io
import os
import sys
import unittest
from collections import namedtuple
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import delete_rows, maintenance, paths, replay_cleanup, replay_rewrite, space, store  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402
from test_maintenance import Probes  # noqa: E402
from test_replay_cleanup import DAY, NOW, T0, TOKEN, Store, form  # noqa: E402
from test_replay_mask import snapshot, word  # noqa: E402

HALF = SETTINGS["rewrite_again_ms"]
Usage = namedtuple("Usage", "total used free")


def unwiped(opened=store.db):
    con = opened()
    con.execute("PRAGMA secure_delete = OFF")
    return con


class Rewritten(Store):
    def setUp(self):
        database = mock.patch.object(store, "db", unwiped)
        database.start()
        self.addCleanup(database.stop)
        super().setUp()
        rewrite = mock.patch.object(delete_rows, "rewrite", side_effect=delete_rows.rewrite)
        self.rewrites = rewrite.start()
        self.addCleanup(rewrite.stop)

    def in_file(self):
        self.con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        with open(paths.db_file(), "rb") as f:
            return TOKEN.encode() in f.read()

    def round(self, now_ms, night=True):
        with mock.patch("agentcake.judging.tick"), mock.patch.object(maintenance, "is_night", lambda *_: night):
            maintenance.Upkeep(probes=Probes()).tick(now_ms)

    def test_in_the_first_night_and_never_again(self):
        self.visit("s", [form(T0)])
        self.round(NOW, night=False)
        self.assert_cleaned("s")
        self.assertTrue(self.in_file())
        self.round(NOW + HALF)
        self.assertFalse(self.in_file())
        for night in range(1, 4):
            self.round(NOW + HALF + night * DAY)
        self.assertEqual(1, self.rewrites.call_count)
        self.assert_cleaned("s")

    def test_once_more_for_a_page_that_stayed_open_through_the_upgrade(self):
        """It goes on with the old cake.js, so what it sends after the first rewrite leaves its traces too."""
        self.visit("s", [form(T0)])
        self.round(NOW)
        self.assertFalse(self.in_file())
        self.visit("open since before", [form(NOW + HALF)])
        self.round(NOW + DAY)
        self.assert_cleaned("open since before")
        self.assertEqual((1, True), (self.rewrites.call_count, self.in_file()))
        for night in range(2, SETTINGS["mask_days"] + 4):
            self.round(NOW + night * DAY)
        self.assertEqual((2, False), (self.rewrites.call_count, self.in_file()))

    def test_where_the_settings_do_not_say_when_the_last_one_was_masked(self):
        """A test version of 0.6.9 kept them so: the cleanup goes on, and the file is written anew at its end."""
        self.visit("s", [form(T0)])
        self.round(NOW)
        state = store.setting(self.con, replay_cleanup.KEY)
        del state["masked_ms"]
        store.set_setting(self.con, replay_cleanup.KEY, state, NOW)
        self.con.commit()
        self.assertIsNone(replay_rewrite.once(self.con, NOW + 1))
        self.visit("later", [form(NOW + HALF)])
        for night in range(1, SETTINGS["mask_days"] + 4):
            self.round(NOW + night * DAY)
        self.assert_cleaned("later")
        self.assertEqual((2, False), (self.rewrites.call_count, self.in_file()))

    def test_not_before_every_replay_was_read(self):
        for n in range(2):
            self.visit(f"s{n}", [form(T0 + n)])
        replay_cleanup.Cleanup().step(NOW, deadline=0)
        replay_rewrite.once(self.con, NOW)
        self.assertEqual(0, self.rewrites.call_count)
        replay_cleanup.Cleanup().step(NOW, deadline=0)
        self.visit("today", [form(NOW + 1)])  # this version's, which nothing waits for
        replay_rewrite.once(self.con, NOW + 2)
        self.assertEqual(1, self.rewrites.call_count)

    def test_where_only_the_address_of_a_page_was_masked(self):
        """An upload's address can be in a part of the file that nothing uses any more too."""
        address = f"https://shop.example/reset?token={TOKEN}"
        self.con.execute("INSERT INTO sessions(id, start_ms, end_ms, url) VALUES('s',?,?,?)", (T0, T0, address))
        self.con.commit()
        self.assertTrue(self.in_file())
        for night in range(3):
            self.round(NOW + night * DAY)
        self.assertEqual((1, False), (self.rewrites.call_count, self.in_file()))

    def test_not_where_nothing_was_masked(self):
        self.round(NOW)
        self.visit("s", [dict(snapshot(word(2, "public")), timestamp=T0)])
        self.round(NOW + DAY)
        self.assertEqual(0, self.rewrites.call_count)

    def test_once_more_after_an_older_version_ran_again(self):
        self.visit("s", [form(T0)])
        self.round(NOW)
        self.visit("between", [form(NOW + 3 * DAY)])
        self.round(NOW + 4 * DAY)
        self.assertEqual(2, self.rewrites.call_count)
        self.assertFalse(self.in_file())

    def test_not_without_the_room_for_its_copies(self):
        self.visit("s", [form(T0)])
        replay_cleanup.Cleanup().step(NOW)
        size = os.path.getsize(paths.db_file())
        for free, rewrites in ((replay_rewrite.COPIES * size - 1, 0), (replay_rewrite.COPIES * size, 1)):
            with mock.patch.object(space.shutil, "disk_usage", lambda _, free=free: Usage(10 * size, 0, free)):
                replay_rewrite.once(self.con, NOW)
            self.assertEqual(rewrites, self.rewrites.call_count)

    def test_an_error_is_said_and_a_later_night_tries_again(self):
        self.visit("s", [form(T0)])
        log, failed = io.StringIO(), {"error": "database or disk is full", "log_cleared": True}
        with mock.patch.object(delete_rows, "rewrite", return_value=failed) as rewrite, contextlib.redirect_stderr(log):
            for later in (0, SETTINGS["maintenance_recompress_every_ms"]):
                self.round(NOW + later)
        self.assertEqual((1, 1), (rewrite.call_count, log.getvalue().count("database or disk is full")))
        self.assertTrue(self.in_file())
        self.round(NOW + HALF)
        self.assertFalse(self.in_file())

    def test_a_reader_still_in_the_log_leaves_it_to_the_next_round(self):
        self.visit("s", [form(T0)])
        replay_cleanup.Cleanup().step(NOW)
        reader = store.db()
        self.addCleanup(reader.close)
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM sessions").fetchone()
        self.con.execute("PRAGMA busy_timeout = 0")  # the reader stays: no use waiting for it
        replay_rewrite.once(self.con, NOW)
        self.assertIsNotNone(store.setting(self.con, store.CHECKPOINT_DUE))
        reader.rollback()
        self.round(NOW + 1)
        self.assertIsNone(store.setting(self.con, store.CHECKPOINT_DUE))
        self.assertFalse(self.in_file())


if __name__ == "__main__":
    unittest.main()
