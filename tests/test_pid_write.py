"""cake.pid is written whole or not at all (processes.write_pid): beside it first, in a file of the writing process's
own, flushed to the disk, then put in its place. Written in place, a write that a full disk refused left the file empty
or naming the server that had ended, and start said all was well: when two starts run at once and the server of one
cannot listen, that start hands cake.pid to the other's server (start_command._hand_over), and stop found no server to
stop and called the cake that runs not running. A hand-over that cannot be written now says so and what to do, with exit
code 1; a start that cannot write the file stops the server it started, as before, killing one still there after
stop_wait_s, and leaves the file as it was; both say to free disk space. A write cut short (Ctrl-C) leaves nothing
beside the file either. A full disk is stood in by os.fsync refusing with ENOSPC.

From Claude's review of job W1: since the server takes owner.lock before it listens, the server of the second of two
starts at once waits for the folder (up to owner_wait_s) instead of failing at once. Start waited out start_wait_s,
said its server did not start while the other ran, and could leave cake.pid naming the server about to end. Once
another server of this folder answers, start ends its own and hands cake.pid over; a server that ended stops the wait,
unless another process holds the folder (a check of that review): the other start's server took it first and is slow to
listen (setting up a big database), and this one's waited owner_wait_s for it in vain. Start said its server did not
start, and cake.pid could name the server that ended; it waits on, to start_wait_s, and hands cake.pid over.

    python3 -I -m unittest discover -s tests -p test_pid_write.py -v      (from the AgentCake folder)
"""
import contextlib
import errno
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from cake_server import free_port  # noqa: E402
from test_owner_lock import owned_elsewhere  # noqa: E402
from test_next_steps import MAX_SENTENCES, MAX_WORDS, VALUES, sentences  # noqa: E402
from agentcake import daemon, locks, paths, processes, start_command  # noqa: E402
from agentcake.config import base_url, load_cfg  # noqa: E402
from agentcake.wording import text  # noqa: E402

FULL = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))  # a full disk, as the flush to it says
OURS, THEIRS = 4242, 555  # this start's server, which could not listen, and the other start's, which listens
THIRD = 777  # a third start's server


def disk_full():
    return mock.patch("os.fsync", side_effect=FULL)


class Folder(unittest.TestCase):
    """A scratch CAKE_HOME whose start waits briefly, and CAKE_PORT where nothing listens."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-pid-write-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"start_wait_s": 0.2, "start_poll_s": 0.05}, f)

    def write_pid_file(self, content):
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(content)

    def pid_file(self):
        with open(paths.pid_file(), encoding="utf-8") as f:
            return f.read()

    def assert_nothing_beside(self):
        """No file of a write is left beside cake.pid in the data folder."""
        name = os.path.basename(paths.pid_file())
        self.assertEqual([other for other in os.listdir(self.home) if other.startswith(name) and other != name], [])


class WritePid(Folder):
    def test_the_id_is_all_the_file_holds(self):
        self.write_pid_file("4194304\n")
        processes.write_pid(paths.pid_file(), THEIRS)
        self.assertEqual(self.pid_file(), str(THEIRS))
        self.assert_nothing_beside()

    def test_a_write_the_disk_refuses_raises_and_leaves_the_file_as_it_was(self):
        self.write_pid_file(str(OURS))
        with disk_full(), self.assertRaises(OSError) as refused:
            processes.write_pid(paths.pid_file(), THEIRS)
        self.assertEqual(refused.exception.errno, errno.ENOSPC)
        self.assertEqual(self.pid_file(), str(OURS))
        self.assert_nothing_beside()

    def test_a_write_cut_short_leaves_nothing_beside(self):
        """Only an OSError was cleaned up: Ctrl-C between the write and the swap left the staged file."""
        self.write_pid_file(str(OURS))
        with mock.patch("os.fsync", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            processes.write_pid(paths.pid_file(), THEIRS)
        self.assertEqual(self.pid_file(), str(OURS))
        self.assert_nothing_beside()


class HandOver(Folder):
    """Two starts at once: this one's server (OURS) could not listen, the other's (THEIRS) answers."""

    def start(self):
        answers = iter([None])  # nothing runs yet; then the other start's server answers
        theirs = {"ok": True, "home": self.home, "pid": THEIRS}
        ended = mock.Mock(pid=OURS, **{"poll.return_value": 1})
        out = io.StringIO()
        with mock.patch.object(processes, "start_detached", return_value=(ended, False)), \
                mock.patch.object(daemon, "running", side_effect=lambda *_: next(answers, theirs)), \
                contextlib.redirect_stdout(out):
            code = start_command.start()
        return code, out.getvalue().strip()

    def test_the_pid_file_names_the_server_that_runs(self):
        self.assertEqual(self.start(), (0, text("already_running", base=base_url(load_cfg()))))
        self.assertEqual(self.pid_file(), str(THEIRS))
        self.assert_nothing_beside()

    def test_a_hand_over_the_disk_refuses_says_which_id_to_write_and_fails(self):
        """The file still names this start's server, which ended: stop would call the cake that runs not running."""
        really_write = processes.write_pid

        def written_then_full(path, pid):  # this start's own id goes in; the hand-over meets a full disk
            if pid == THEIRS:
                with disk_full():
                    return really_write(path, pid)
            return really_write(path, pid)
        with mock.patch.object(processes, "write_pid", side_effect=written_then_full):
            code, said = self.start()
        self.assertEqual((code, said), (1, text("start_pid_not_handed_over", base=base_url(load_cfg()), pid=THEIRS,
                                                file=paths.tilde(paths.pid_file()), error=FULL.strerror)))
        self.assertIn(f"free some space first. Then write {THEIRS} alone in {paths.tilde(paths.pid_file())}", said)
        self.assertEqual(self.pid_file(), str(OURS))
        self.assert_nothing_beside()

    def test_a_server_still_waiting_for_the_folder_is_ended_and_the_file_handed_over(self):
        """The other start's server holds owner.lock, which this one's waits for: this one's cannot come up. Start
        hands over once that server answers, not after start_wait_s."""
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"start_wait_s": 5, "start_poll_s": 0.05}, f)
        theirs = {"ok": True, "home": self.home, "pid": THEIRS, "version": "0.6.5"}
        answers, waiting, out = iter([None]), mock.Mock(pid=OURS, **{"poll.return_value": None}), io.StringIO()
        began = time.monotonic()
        with mock.patch.object(processes, "start_detached", return_value=(waiting, False)), \
                mock.patch.object(daemon, "running", side_effect=lambda *_: next(answers, theirs)), \
                contextlib.redirect_stdout(out):
            code = start_command.start()
        self.assertLess(time.monotonic() - began, 2.5)
        waiting.terminate.assert_called_once_with()
        self.assertEqual((code, out.getvalue().strip()), (0, text("already_running", base=base_url(load_cfg()))))
        self.assertEqual(self.pid_file(), str(THEIRS))
        self.assert_nothing_beside()


class ThirdStart(Folder):
    def test_a_pid_file_a_third_start_wrote_meanwhile_is_left_as_it_is(self):
        """Only a file that still names this start's server is handed over: one that names a third start's server
        is that start's to hand over."""
        theirs, answers = {"ok": True, "home": self.home, "pid": THEIRS}, iter([None])

        def answer(*_):  # nothing before the start; then, as this start polls, a third start writes its server's id
            if next(answers, theirs) is None:
                return None
            processes.write_pid(paths.pid_file(), THIRD)
            return theirs
        ended, out = mock.Mock(pid=OURS, **{"poll.return_value": 1}), io.StringIO()
        with mock.patch.object(processes, "start_detached", return_value=(ended, False)), \
                mock.patch.object(daemon, "running", side_effect=answer), contextlib.redirect_stdout(out):
            code = start_command.start()
        self.assertEqual((code, out.getvalue().strip()), (0, text("already_running", base=base_url(load_cfg()))))
        self.assertEqual(self.pid_file(), str(THIRD))


class EndedWaitingForTheFolder(Folder):
    """This start's server waited owner_wait_s for the folder, which the other start's server took first, and ended."""

    def start(self, answers):
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"start_wait_s": 1, "start_poll_s": 0.05}, f)
        ended, out, began = mock.Mock(pid=OURS, **{"poll.return_value": 1}), io.StringIO(), time.monotonic()
        with contextlib.ExitStack() as stack:
            def started(*_):  # the other start's server takes the folder as this one's starts
                stack.enter_context(owned_elsewhere())
                return ended, False
            stack.enter_context(mock.patch.object(processes, "start_detached", side_effect=started))
            stack.enter_context(mock.patch.object(daemon, "running", side_effect=lambda *_: next(answers)))
            stack.enter_context(contextlib.redirect_stdout(out))
            code = start_command.start()
        return code, out.getvalue().strip(), time.monotonic() - began

    def test_the_other_server_is_waited_for_and_handed_the_pid_file(self):
        theirs = {"ok": True, "home": self.home, "pid": THEIRS, "version": "0.6.5"}
        code, said, _ = self.start(iter([None, None, None, theirs]))  # the check before it, then two polls, then it
        self.assertEqual((code, said), (0, text("already_running", base=base_url(load_cfg()))))
        self.assertEqual(self.pid_file(), str(THEIRS))

    def test_the_wait_still_ends_at_start_wait_s(self):
        code, said, waited = self.start(itertools.repeat(None))
        self.assertEqual((code, said), (1, text("did_not_start", log=paths.log_file())))
        self.assertGreaterEqual(waited, 1)


class StartWait(Folder):
    def test_start_stops_waiting_once_its_server_has_ended(self):
        """A server that ended (one a deletion kept from the folder, one that could not listen) was waited for all
        of start_wait_s."""
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"start_wait_s": 5, "start_poll_s": 0.05}, f)
        ended, out, began = mock.Mock(pid=OURS, **{"poll.return_value": 1}), io.StringIO(), time.monotonic()
        with mock.patch.object(processes, "start_detached", return_value=(ended, False)), \
                mock.patch.object(daemon, "running", return_value=None), contextlib.redirect_stdout(out):
            code = start_command.start()
        self.assertLess(time.monotonic() - began, 2.5)
        self.assertEqual((code, out.getvalue().strip()), (1, text("did_not_start", log=paths.log_file())))

    def test_a_folder_whose_lock_cannot_be_tried_ends_the_wait_too(self):
        """owner.lock refused once the server ended (a full disk): no process is known to hold the folder, and start
        says its server did not start, where that went out as a traceback (Claude's check of job W1, round 8)."""
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"start_wait_s": 5, "start_poll_s": 0.05}, f)
        ended, out, owner = mock.Mock(pid=OURS, **{"poll.return_value": 1}), io.StringIO(), locks.owner
        tries = iter([owner])  # start's own ask before its server starts; each later one is refused

        def refused(*args):
            raise FULL
        with mock.patch.object(processes, "start_detached", return_value=(ended, False)), \
                mock.patch.object(locks, "owner", side_effect=lambda *a: next(tries, refused)(*a)), \
                mock.patch.object(daemon, "running", return_value=None), contextlib.redirect_stdout(out):
            code = start_command.start()
        self.assertEqual((code, out.getvalue().strip()), (1, text("did_not_start", log=paths.log_file())))


class StartWrite(Folder):
    def test_a_pid_file_the_disk_refuses_ends_the_server_and_stays_as_it_was(self):
        """A stale cake.pid, of a server that ended without stop, stays whole: never left empty."""
        self.write_pid_file("4141")
        server = mock.Mock(pid=OURS, **{"poll.return_value": None})
        out = io.StringIO()
        with mock.patch.object(processes, "start_detached", return_value=(server, False)), \
                mock.patch.object(daemon, "running", return_value=None), disk_full(), contextlib.redirect_stdout(out):
            code = start_command.start()
        server.terminate.assert_called_once_with()
        self.assertEqual((code, out.getvalue().strip()), (1, text("start_pid_unwritten",
                                                                  file=paths.tilde(paths.pid_file()),
                                                                  error=FULL.strerror)))
        self.assertIn("its disk has free space", out.getvalue())
        self.assertEqual(self.pid_file(), "4141")
        self.assert_nothing_beside()

    def test_an_owner_lock_this_account_cannot_open_starts_nothing_and_says_why(self):
        """owner.lock another account made (a start run with sudo once), or a disk too full for it: start says what it
        could not open and what to do, and starts nothing, where that went out as a traceback (review-065)."""
        refused, out = PermissionError(errno.EACCES, os.strerror(errno.EACCES)), io.StringIO()
        with mock.patch.object(locks, "owner", side_effect=refused), \
                mock.patch.object(processes, "start_detached") as starts, \
                mock.patch.object(daemon, "running", return_value=None), contextlib.redirect_stdout(out):
            code = start_command.start()
        starts.assert_not_called()
        self.assertEqual((code, out.getvalue().strip()), (1, text("start_owner_unopened",
                                                                  file=paths.tilde(paths.owner_lock_file()),
                                                                  error=refused.strerror)))
        self.assertFalse(os.path.exists(paths.pid_file()), "cake.pid not written")

    def test_a_server_still_there_after_the_wait_is_killed(self):
        """start says that it stopped the server: one slow to end after SIGTERM ran on without cake.pid."""
        server = mock.Mock(pid=OURS, **{"poll.return_value": None,
                                        "wait.side_effect": [subprocess.TimeoutExpired("server", 1), 0]})
        with mock.patch.object(processes, "start_detached", return_value=(server, False)), \
                mock.patch.object(daemon, "running", return_value=None), disk_full(), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(start_command.start(), 1)
        server.terminate.assert_called_once_with()
        server.kill.assert_called_once_with()


class Words(unittest.TestCase):
    def test_a_hand_over_refused_says_what_to_do_in_at_most_5_sentences_and_54_words_as_printed(self):
        said = text("start_pid_not_handed_over", error=FULL.strerror, **VALUES)
        self.assertLessEqual(sentences(said), MAX_SENTENCES, said)
        self.assertLessEqual(len(said.split()), MAX_WORDS, said)

    def test_an_owner_lock_not_opened_says_what_to_do_in_at_most_5_sentences_and_54_words_as_printed(self):
        said = text("start_owner_unopened", error=FULL.strerror, **VALUES)
        self.assertLessEqual(sentences(said), MAX_SENTENCES, said)
        self.assertLessEqual(len(said.split()), MAX_WORDS, said)


if __name__ == "__main__":
    unittest.main()
