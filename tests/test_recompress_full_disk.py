"""Night work on replay chunks on a full disk: agentcake/recompress.py.
    python3 -I -m unittest discover -s tests -p test_recompress_full_disk.py -v      (from the cake folder)

cake.log (stderr under `agentcake start`) is on the same disk, so it cannot take the line about what failed either:
the night passes over that line too. A session it fails on holds back none of the others, and a chunk its file does not
hold whole holds back none of the files reclaim deletes after it, as when the line is written (test_recompress.py).
"""
import errno
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from agentcake import recompress, replay_chunks, streams  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402
from test_recompress import BASE, DAY, OLD, fresh_db, record  # noqa: E402


def full_disk():
    """sys.stderr on a full disk: every write to it fails."""
    stderr = mock.Mock()
    stderr.write.side_effect = OSError(errno.ENOSPC, "No space left on device")
    return mock.patch("sys.stderr", stderr)


class Recompress(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db(self.addCleanup)
        self.addCleanup(self.con.close)

    def test_a_session_it_fails_on_holds_back_none_of_the_rest(self):
        """The disk full: cake.log (stderr under `agentcake start`) cannot take the failure's traceback either. The
        night passes over that too and goes on to the next session."""
        record(self.con, "cut", OLD - DAY)  # the oldest: first in the night's order
        record(self.con, "old", OLD)
        self.con.execute("UPDATE chunks SET byte_length=byte_length-1 WHERE id=(SELECT MIN(id) FROM chunks "
                         "WHERE session_id='cut')")
        self.con.commit()
        with full_disk():
            self.assertEqual(recompress.run(BASE), 1)
        self.assertEqual(set(self.con.execute("SELECT archived FROM chunks WHERE session_id='old'")), {(1,)})


class Reclaim(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db(self.addCleanup)
        self.addCleanup(self.con.close)
        self.root = replay_chunks.replay_dir()

    def files(self):
        """The chunk files, as replay_chunks.file_for() names them (with / on any system)."""
        return sorted(os.path.relpath(os.path.join(d, f), self.root).replace(os.sep, "/")
                      for d, _, fs in os.walk(self.root) for f in fs)

    def test_a_chunk_that_stays_in_its_file_holds_back_none_of_the_files_after_it(self):
        """The disk full, so space is reclaimed (space.py), and cake.log (stderr under `agentcake start`) cannot take
        the line that names a chunk its file does not hold whole: the files listed after that one are still done."""
        hour = DAY // 24
        record(self.con, "keep", OLD, seconds=20)
        record(self.con, "drop", OLD, seconds=120)
        record(self.con, "cut", OLD, seconds=20)
        record(self.con, "gone", OLD + hour, seconds=20)  # the next hour's file, listed after the first
        rel, later = replay_chunks.file_for(OLD), replay_chunks.file_for(OLD + hour)
        end = self.con.execute("SELECT MAX(byte_offset + byte_length) FROM chunks WHERE file=?", (rel,)).fetchone()[0]
        os.truncate(os.path.join(self.root, rel), end - 1)  # the file ends one byte inside its last chunk
        for sid in ("drop", "gone"):
            streams.drop_replay(self.con, sid, SETTINGS["streams"])
        self.con.commit()
        with full_disk():
            result = recompress.reclaim(self.con, BASE)
        self.assertEqual(result["deleted"], 1)
        self.assertNotIn(later, self.files())
        self.assertIn(rel, self.files(), "kept for the chunk it does not hold whole")


if __name__ == "__main__":
    unittest.main()
