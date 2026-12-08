"""What the database keeps of a deletion until every backup and cake.log have lost it (agentcake/delete.py, the
deletions table), when two deletions overlap.

    CAKE_HOME="$(mktemp -d)" python3 -I -X warn_default_encoding -W default -W error::EncodingWarning \\
        -m unittest discover -s tests -p test_delete_records.py -v

The steps after the database (the backups, the log) run without store.LOCK, so a second deletion can run in between.
Each deletion keeps a record of its own and forgets only its own and the ones it found and finished: one that finishes
never takes away what another, still unfinished, keeps. A forgotten record is deleted with secure_delete on, and its
old page leaves cake.db when a checkpoint copies the new one in: a reader still in the write-ahead log stops that
checkpoint, the answer says so, and the next maintenance round makes it; so it does when the process dies before the
checkpoint.
"""
import os
import sqlite3
import sys
import unittest
from contextlib import closing
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from delete_fixtures import NOW, Planted, raw_bytes  # noqa: E402
from test_maintenance import Probes  # noqa: E402
from agentcake import config, delete, delete_backups, delete_rows, maintenance, paths, store  # noqa: E402

SHORT_TIMEOUT_S = 0.1  # db_timeout_s while a reader holds the write-ahead log: the checkpoint gives up at once


class Killed(BaseException):
    """The process ends here, as when it is killed: nothing after this line runs."""


class Overlapping(Planted):
    def test_a_deletion_that_finishes_keeps_what_an_unfinished_one_merged_from_it(self):
        """The first deletion's backups step runs a second deletion, of both visits, whose backup cannot be cleaned;
        then the first finishes. The second deletion must still be kept, for a run again to finish it."""
        real_reports, calls = delete_backups.reports, []

        def reports(ids, visits, cfg, dry_run=False, now_ms=None):
            calls.append(list(ids))
            if len(calls) == 1:  # the first deletion, between its database step and its backups
                delete.delete_sessions([self.gone, self.kept], now_ms=NOW)
                return real_reports(ids, visits, cfg, dry_run, now_ms)
            return [{"file": "backups/refused.db", "rows": 1, "cleaned": False, "error": "refused for the test"}]

        with mock.patch.object(delete_backups, "reports", reports):
            delete.delete_sessions([self.gone], now_ms=NOW)
        self.assertEqual(len(calls), 2, "both deletions ran")
        with closing(store.db()) as con:
            self.assertTrue(delete_rows.kept(con, [self.kept]), "the second deletion is still kept: its backup was "
                                                                  "never cleaned")

    def test_a_reader_in_the_log_when_the_deletion_is_forgotten_leaves_the_checkpoint_to_the_next_round(self):
        """The record is deleted with secure_delete on, but cake.db keeps its old page until a checkpoint copies the
        new one in; a reader still at an older snapshot stops that checkpoint, and the answer says the log still holds
        old pages. The next maintenance round, once the reader has finished, empties the log: nothing of the visit is
        left in the files."""
        config.save_user(db_timeout_s=SHORT_TIMEOUT_S)
        reader = sqlite3.connect(paths.db_file())
        self.addCleanup(reader.close)
        real_scrub = delete.scrub_log

        def scrub_log(path, ids):  # the last step before the deletion is forgotten: a reader starts reading
            reader.execute("BEGIN")
            reader.execute("SELECT COUNT(*) FROM sessions").fetchone()
            return real_scrub(path, ids)

        with mock.patch.object(delete, "scrub_log", scrub_log):
            result = delete.delete_sessions([self.gone], now_ms=NOW)
        with closing(store.db()) as con:
            self.assertEqual(delete_rows.kept_ids(con), [], "forgotten")
        self.assertIn(self.gone.encode(), raw_bytes(paths.db_file()), "the reader kept the old page in cake.db")
        self.assertFalse(result["database"]["log_cleared"], "the answer says cake.db still holds old pages")
        reader.rollback()  # the reader has finished; its connection stays open, so no close checkpoints for it
        maintenance.Upkeep(probes=Probes(ac=False)).tick(NOW)
        self.assertNotIn(self.gone.encode(), raw_bytes(paths.db_file()), "the round emptied the log")


    def test_a_deletion_killed_before_its_last_checkpoint_leaves_that_checkpoint_to_the_next_round(self):
        """The record is deleted and committed, and the process dies before the checkpoint that takes the old page out
        of cake.db: the next maintenance round makes that checkpoint."""
        idle = sqlite3.connect(paths.db_file())  # open, reading nothing: no other close is the last, which checkpoints
        self.addCleanup(idle.close)
        idle.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        with mock.patch.object(store, "empty_log", side_effect=Killed):
            with self.assertRaises(Killed):
                delete.delete_sessions([self.gone], now_ms=NOW)
        with closing(store.db()) as con:
            self.assertEqual(delete_rows.kept_ids(con), [], "forgotten")
        self.assertTrue(self.gone.encode() in raw_bytes(paths.db_file()), "cake.db keeps the old page")
        maintenance.Upkeep(probes=Probes(ac=False)).tick(NOW)
        self.assertFalse(self.gone.encode() in raw_bytes(paths.db_file()), "the round left the old page in cake.db")


if __name__ == "__main__":
    unittest.main()
