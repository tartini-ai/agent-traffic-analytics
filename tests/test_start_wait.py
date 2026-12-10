"""`agentcake start` waits for the server it started as long as pg_ctl does by default (60 seconds), and says what it
found. Until 0.6.5 it waited 6 seconds and then said the server did not come up, which a slow or busy disk made untrue:
on GitHub's Windows machines, whose file system stalls now and then, servers answered after 9.4 and 12.6 seconds, after
start had said so; a virus scan, or the first start of a release that sets up a big database, can do the same on a
person's computer. Now start says once that the server is taking longer than usual (after data/start.json's slow_s, the
6 seconds it waited until then), and at the end of the wait tells a server that still runs (still starting: `status`
shows when it is up) from one that ended (did not come up: its log says why), as pg_ctl tells "server did not start in
time" from "could not start server". A server that ends stops the wait at once, as before. Where no connection to the
local page is allowed here (an AI tool's sandbox), nothing can see the server answer: start says so after slow_s, or
at the end of a shorter wait, ends the server it started, which would hold the data folder against the next start, and
waits no longer, as stop and delete do (doctor.connect's BLOCKED). On Windows the note that the server may end with
the command that ran start comes at once, not after the wait, which that command may not outlast. Ctrl+C leaves the
server starting, and start says so. The clock is start_command's own, moved on by each sleep: a wait of a minute takes
no time.

    python3 -I -m unittest discover -s tests -p test_start_wait.py -v      (from the AgentCake folder)
"""
import contextlib
import errno
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from cake_server import free_port  # noqa: E402
from test_next_steps import BLOCKED_ON_WINDOWS, LAUNCHERS, MAX_SENTENCES, MAX_WORDS, VALUES, sentences  # noqa: E402
from agentcake import daemon, doctor, paths, processes, start_command  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from agentcake.config import base_url, load_cfg  # noqa: E402
from agentcake.wording import text  # noqa: E402

OURS, OTHER = 4242, 4343  # the server this start starts, and another start's server of the same folder
SLOW, LONGEST = 6, 60  # when start says the server is slow, and how long it waits in all: pg_ctl's default wait
ENTRIES = ("start_slow", "start_still_starting", "start_blocked")


class Out(io.StringIO):
    """start's stdout: what had been written at each flush, and when (seconds into the wait)."""

    def __init__(self, clock):
        super().__init__()
        self.clock, self.flushed = clock, []

    def flush(self):
        self.flushed.append((self.clock.waited(), self.getvalue()))
        super().flush()


class Clock:
    """time for start_command: monotonic() reads this clock, and sleep() moves it on at once."""

    def __init__(self):
        self.now = 1000.0
        self.began = self.now

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def waited(self):
        return self.now - self.began


class Wait(unittest.TestCase):
    """A scratch CAKE_HOME with the default settings, and CAKE_PORT where nothing listens."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-start-wait-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)
        self.clock = Clock()

    def start(self, answers_after=None, ends_after=None, reach=None, in_job=False, held=False, other_after=None,
              interrupt_after=None, slow_s=SLOW):
        """(exit code, the lines start printed, the server): the server answers as itself answers_after seconds into
        the wait, or never; it ends ends_after seconds in, or never; another process holds the data folder (held), and
        another start's server of this folder answers other_after seconds in, or never; Ctrl+C comes interrupt_after
        seconds in, or never; doctor.connect gives reach (else: refused, as nothing listens yet), each call kept in
        self.connected (seconds into the wait); data/start.json's slow_s is slow_s. Nothing answers start's look before
        it starts the server. What start wrote, flush by flush, is kept in self.out."""
        server, started, self.connected = mock.Mock(pid=OURS), [], []
        server.poll.side_effect = lambda: 1 if ends_after is not None and self.clock.waited() >= ends_after else None
        ours, theirs = ({"ok": True, "home": self.home, "pid": pid} for pid in (OURS, OTHER))

        def detached(*_):
            started.append(True)
            return server, in_job

        def health(*_):
            if interrupt_after is not None and self.clock.waited() >= interrupt_after:
                raise KeyboardInterrupt
            if started and answers_after is not None and self.clock.waited() >= answers_after:
                return ours
            return theirs if started and other_after is not None and self.clock.waited() >= other_after else None

        def connect(*_):
            self.connected.append(self.clock.waited())
            return reach or doctor.Reach(None, doctor.REFUSED, os.strerror(errno.ECONNREFUSED))
        self.out = Out(self.clock)
        with mock.patch.object(start_command, "time", self.clock), \
                mock.patch.object(start_command, "load", return_value={"slow_s": slow_s}), \
                mock.patch.object(processes, "start_detached", side_effect=detached), \
                mock.patch.object(daemon, "running", side_effect=health), \
                mock.patch.object(daemon, "held_elsewhere", return_value=held), \
                mock.patch.object(doctor, "connect", side_effect=connect), contextlib.redirect_stdout(self.out):
            code = start_command.start()
        return code, self.out.getvalue().splitlines(), server

    def settings(self, **values):
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump(values, f)

    def pid_file(self):
        with open(paths.pid_file(), encoding="utf-8") as f:
            return f.read()

    def slow(self):
        return text("start_slow", seconds=load_cfg()["start_wait_s"])

    def blocked(self, error):
        return text("start_blocked", base=base_url(load_cfg()), error=error, launcher=paths.launcher())

    def started(self):
        return text("started", pid=OURS, base=base_url(load_cfg()))

    def still_starting(self, seconds=None):
        c = load_cfg()
        return text("start_still_starting", pid=OURS, seconds=c["start_wait_s"] if seconds is None else seconds,
                    base=base_url(c), launcher=paths.launcher(), log=paths.log_file())

    def did_not_start(self):
        return text("did_not_start", log=paths.log_file())


class SlowServer(Wait):
    def test_a_server_that_answers_within_a_minute_has_started(self):
        """The two starts on GitHub's Windows machine (9.4 and 12.6 seconds), and one just inside the wait."""
        for answers_after in (9.4, 12.6, LONGEST - 1):
            with self.subTest(answers_after=answers_after):
                self.clock = Clock()
                code, said, server = self.start(answers_after=answers_after)
                self.assertEqual((code, said), (0, [self.slow(), self.started()]))
                self.assertLess(self.clock.waited(), answers_after + 1)
                server.terminate.assert_not_called()

    def test_a_usual_start_says_nothing_of_waiting(self):
        for answers_after in (0, 1, SLOW - 0.5):
            with self.subTest(answers_after=answers_after):
                self.clock = Clock()
                self.assertEqual(self.start(answers_after=answers_after)[:2], (0, [self.started()]))

    def test_a_server_still_running_at_the_end_of_the_wait_is_still_starting_not_failed(self):
        """It runs on, cake.pid names it, and status shows when it is up: start says so, and fails (it has not seen
        it up), as pg_ctl's "server did not start in time" does."""
        code, said, server = self.start()
        self.assertEqual((code, said), (1, [self.slow(), self.still_starting()]))
        self.assertEqual(len(self.connected), 1)  # each look may take seconds: one, once the server is slow
        self.assertAlmostEqual(self.connected[0], SLOW, delta=1)
        self.assertIn(self.slow() + "\n", [written for when, written in self.out.flushed if when < SLOW + 1])
        self.assertGreaterEqual(self.clock.waited(), LONGEST)
        self.assertLess(self.clock.waited(), LONGEST + 1)
        server.terminate.assert_not_called()
        server.kill.assert_not_called()
        self.assertEqual(self.pid_file(), str(OURS))

    def test_a_server_that_ends_did_not_come_up_and_the_wait_stops_then(self):
        code, said, _ = self.start(ends_after=SLOW + 2)
        self.assertEqual((code, said), (1, [self.slow(), self.did_not_start()]))
        self.assertLess(self.clock.waited(), SLOW + 3)

    def test_the_note_on_a_job_comes_at_once(self):
        """On Windows, a server that could not leave the job of the program that ran start may end with it, and an
        AI tool may end that command before the wait does: the note comes first, flushed before the wait."""
        note = text("start_in_job", launcher=paths.launcher())
        code, said, _ = self.start(in_job=True)
        self.assertEqual((code, said), (1, [note, self.slow(), self.still_starting()]))
        self.assertEqual(self.out.flushed[0], (0, note + "\n"))

    def test_the_settings_say_how_long(self):
        """start_wait_s is the person's to set, and data/start.json's slow_s says when start speaks up."""
        self.settings(start_wait_s=20)
        code, said, _ = self.start(slow_s=3)  # no fraction of start_wait_s: a slow_s made of it would not pass
        self.assertEqual((code, said), (1, [self.slow(), self.still_starting()]))
        self.assertIn("20 seconds", said[0])
        self.assertAlmostEqual(self.connected[0], 3, delta=0.5)
        self.assertAlmostEqual(self.clock.waited(), 20, delta=1)

    def test_a_config_from_before_0_6_5_waits_the_new_default(self):
        """0.6.4 kept only what the person set in config.json (its site key, say): the new default applies."""
        self.settings(site_key="ck_" + "0" * 32, port=int(os.environ["CAKE_PORT"]))
        self.assertEqual(load_cfg()["start_wait_s"], LONGEST)

    def test_ctrl_c_leaves_the_server_starting_and_says_so(self):
        """The server runs apart from the terminal (processes.py), so Ctrl+C reaches start alone."""
        try:
            code, said, server = self.start(interrupt_after=12)
        except KeyboardInterrupt:  # as a traceback, and it would stop this test run too
            self.fail("Ctrl+C left start as a traceback")
        self.assertEqual((code, said), (1, [self.slow(), self.still_starting(seconds=12)]))
        server.terminate.assert_not_called()
        self.assertEqual(self.pid_file(), str(OURS))


class HeldFolder(Wait):
    """The server started ends at once while another process holds the data folder: another start's, which may be slow
    to answer, or a deletion under way. start waits for the other server, as it may be this folder's."""

    def test_another_starts_server_that_answers_late_is_handed_the_pid_file(self):
        code, said, _ = self.start(ends_after=1, held=True, other_after=SLOW + 3)
        self.assertEqual((code, said), (0, [text("already_running", base=base_url(load_cfg()))]))
        self.assertGreaterEqual(self.clock.waited(), SLOW + 3)
        self.assertEqual(self.pid_file(), str(OTHER))

    def test_no_word_of_a_slow_start_for_a_server_that_has_ended(self):
        code, said, _ = self.start(ends_after=1, held=True)
        self.assertEqual((code, said), (1, [self.did_not_start()]))


class Blocked(Wait):
    def test_connections_blocked_here_end_the_wait_and_the_server_once_it_is_slow(self):
        """No answer can come through: start says why after slow_s, where it waited out start_wait_s. It ends the
        server it started, which nothing here can see answer, and which would hold the data folder against the start
        the person runs next: there, it starts, or says the same. "Nothing was started", so cake.pid no longer names
        it: it named the server that ended, which stop then took for whatever process had its id since."""
        for error in (os.strerror(errno.EPERM), os.strerror(errno.ENETUNREACH)):
            with self.subTest(error=error):
                self.clock = Clock()
                code, said, server = self.start(reach=doctor.Reach(None, doctor.BLOCKED, error))
                self.assertEqual((code, said), (1, [self.blocked(error)]))
                self.assertGreaterEqual(self.clock.waited(), SLOW)
                self.assertLess(self.clock.waited(), SLOW + 1)
                server.terminate.assert_called_once_with()
                self.assertFalse(os.path.exists(paths.pid_file()), "cake.pid names no server")

    def test_a_wait_shorter_than_slow_s_looks_at_its_end(self):
        self.settings(start_wait_s=3)
        error = os.strerror(errno.EPERM)
        code, said, server = self.start(reach=doctor.Reach(None, doctor.BLOCKED, error))
        self.assertEqual((code, said), (1, [self.blocked(error)]))
        self.assertEqual(len(self.connected), 1)
        self.assertAlmostEqual(self.connected[0], 3, delta=1)
        server.terminate.assert_called_once_with()

    def test_a_server_that_has_ended_did_not_come_up_blocked_or_not(self):
        """Another process holds the folder, so the wait goes on past the server's end; blocked connections then say
        nothing of the server started, which ended (its log says why), and nothing is ended."""
        code, said, server = self.start(ends_after=1, held=True, reach=doctor.Reach(None, doctor.BLOCKED, "denied"))
        self.assertEqual((code, said), (1, [self.did_not_start()]))
        server.terminate.assert_not_called()

    def test_the_step_is_the_persons_own_terminal_then_the_firewall(self):
        said = text("start_blocked", base="http://127.0.0.1:7878", error=os.strerror(errno.EPERM), launcher="agentcake")
        self.assertTrue(said.startswith("Nothing was started: "), said)  # as stop_blocked and delete_blocked begin
        self.assertIn("run  agentcake start  in your own terminal", said)
        self.assertIn("If it says the same, allow 127.0.0.1 in your firewall or security software", said)


class Words(unittest.TestCase):
    def test_each_says_what_to_do_in_at_most_5_sentences_and_54_words_as_printed(self):
        for windows, launcher in LAUNCHERS.items():
            for entry in ENTRIES:
                with self.subTest(entry=entry, windows=windows), \
                        mock.patch.object(paths, "windows", return_value=windows):
                    error = BLOCKED_ON_WINDOWS if windows else os.strerror(errno.ENETUNREACH)
                    said = text(entry, error=error, launcher=launcher, **VALUES)
                    self.assertLessEqual(sentences(said), MAX_SENTENCES, said)
                    self.assertLessEqual(len(said.split()), MAX_WORDS, said)

    def test_start_waits_as_long_as_pg_ctl_and_speaks_up_when_the_old_wait_ends(self):
        """start_wait_s is a setting, and stays one; when start speaks up is a number of its data, not another."""
        self.assertEqual((load("data/start.json")["slow_s"], load_cfg()["start_wait_s"]), (SLOW, LONGEST))
        self.assertNotIn("start_slow_s", load_cfg())


if __name__ == "__main__":
    unittest.main()
