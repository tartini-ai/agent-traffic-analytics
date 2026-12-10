"""`agentcake stop` and `start` as on Windows: agentcake/daemon.py's Windows branch, run on every system.

    python3 -I -m unittest discover -s tests -p test_daemon_windows.py -v      (from the AgentCake folder)

paths.windows() is stood in True, and Windows' process calls by tests/winapi_stand_in.py over this computer's real
processes, so stop() asks a real background cake at POST /api/stop as on Windows, and the stand-in watches it exit.
No signal is sent: os.kill is stood in by one that fails the test. Checks: stop asks this data folder's cake and returns
once it has exited, its pid file removed; a pid file whose process has ended is removed without asking anyone; a live
process the pid file names is left alone, unasked, when the cake answering on the port is another process or keeps its
data elsewhere (named, with its folder), and when the server refuses because it is another process;
the health check and the request go to one address; a cake that has not exited in time is reported, with taskkill, as
it is still held, though its page has gone; one this user may not open is waited for until no process has its id, and
if it stays, or its id passes on, stop says it cannot tell whether it has exited and names no id to end, only a stop
run as administrator; an answer cut short still waits for the exit; a refusal is reported; a sandbox that forbids the
connection to the local page is named, and nothing is asked; the server's id, held from before stop asks, cannot pass
to another program as it ends; the pid file is removed only while it names the server stopped, and one Windows will
not remove (another process has it open) is left. start says when the server could not leave the job of the program
that ran it, whether it came up in time or not, with the launcher Windows names.
"""
import contextlib
import errno
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from cake_server import AGENTCAKE, free_port, this_checkouts_server  # noqa: E402
from test_processes import NO_SUCH_PID, STAYS, WAIT_S, command_of, kill, launched  # noqa: E402
from test_processes_start import SHARING_VIOLATION  # noqa: E402
from winapi_stand_in import RUNNING, Winapi, exists, windows_error  # noqa: E402
from agentcake import daemon, paths, processes, start_command  # noqa: E402
from agentcake.config import base_url, load_cfg  # noqa: E402
from agentcake.wording import text  # noqa: E402

POSIX_HERE = "stands in Windows over this computer's processes, which os.kill(pid, 0) sees on macOS and Linux"

SERVER = 4242  # a server of the stand-in's own processes (Winapi(states))
WSAEACCES = 10013  # Windows' error for a connection a sandbox or firewall forbids; Python gives it errno EACCES
WSAENETUNREACH = 10051  # Windows' ENETUNREACH (no route: a sandbox without loopback), named so by Python there


@unittest.skipIf(os.name == "nt", POSIX_HERE)
class WindowsStop(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-daemon-windows-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.port = free_port()
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(self.port)})
        patch.start()
        self.addCleanup(patch.stop)

    def start_cake(self, home=None):
        """A real background cake on this port, started by `agentcake start` as on any system (its parent exits, so
        it is not this test's child); its data folder this test's, or home. Its pid; killed after the test, also when
        it did not come up in time."""
        env = dict(os.environ, CAKE_HOME=home or self.home)
        configured = subprocess.run(AGENTCAKE + ["config", "set", "lists_auto_update", "false"], env=env,
                                    capture_output=True, encoding="utf-8", timeout=WAIT_S)  # a test never goes online
        self.assertEqual(configured.returncode, 0, configured.stdout + configured.stderr)
        pid_file = os.path.join(env["CAKE_HOME"], os.path.basename(paths.pid_file()))
        self.addCleanup(self.kill_named, pid_file)  # first: a start that times out may have started its server
        started = subprocess.run(AGENTCAKE + ["start"], env=env, capture_output=True, encoding="utf-8", timeout=WAIT_S)
        pid = processes.read_pid(pid_file)
        command = command_of(pid)
        if this_checkouts_server(command):  # by the end, the pid file may be gone (a stop) and the server not
            self.addCleanup(kill, pid, command)
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        return pid

    @staticmethod
    def kill_named(pid_file):
        """Ends the server a pid file names, if it still names one that runs this checkout's server, as start runs it:
        never another checkout's, nor the person's own AgentCake of another checkout."""
        with contextlib.suppress(OSError, ValueError):
            pid = processes.read_pid(pid_file)
            command = command_of(pid)
            if this_checkouts_server(command):
                kill(pid, command)

    def as_on_windows(self, calls=None):
        self.calls = calls or Winapi()
        for stand_in in (mock.patch.object(paths, "windows", return_value=True),
                         mock.patch.object(processes, "_windows_calls", return_value=self.calls),
                         mock.patch("os.kill", side_effect=AssertionError("a signal on Windows"))):
            stand_in.start()
            self.addCleanup(stand_in.stop)

    def answering_as(self, pid, home=None):
        """A health answer from a cake with this data folder (or home) and this process id."""
        return mock.patch.object(daemon, "running", return_value={"ok": True, "home": home or self.home, "pid": pid})

    def answering_once_as(self, pid):
        """Health answers as this folder's cake with this id once, before stop asks it to end; then its page is gone,
        as a server's listeners close before its process exits: only that exit says it has stopped."""
        answers = iter([{"ok": True, "home": self.home, "pid": pid}])
        return mock.patch.object(daemon, "running", side_effect=lambda *_: next(answers, None))

    def write_pid_file(self, pid):
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(pid))

    def stop(self):
        """stop()'s exit code and printed text."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = daemon.stop()
        return code, out.getvalue().strip()

    def waited(self):
        """The waits on a process, without alive()'s looks (a wait of 0 ms)."""
        return [wait for wait in self.calls.waits if wait[1]]

    def unsure(self, pid):
        return text("stop_unsure_running_windows", pid=pid, pid_file=paths.tilde(paths.pid_file()), port=self.port)

    def did_not_stop(self, pid, seconds):
        return text("did_not_stop_windows", pid=pid, seconds=seconds, log=paths.tilde(paths.log_file()))

    def unconfirmed(self, said, pid):
        """Asserts that said is stop_unconfirmed: no command to end the process, nor its id, which may be another
        program's by now; a stop of the person's own as administrator, which may hold the process, comes next."""
        self.assertEqual(said, text("stop_unconfirmed", log=paths.tilde(paths.log_file()), launcher=paths.launcher()))
        self.assertIn(f"{paths.launcher()} stop  again, in a terminal run as administrator", said)
        self.assertNotIn("taskkill", said)
        self.assertNotRegex(said, rf"\b{pid}\b")

    def wait_at_most(self, seconds):
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"stop_wait_s": seconds}, f)

    def test_stop_asks_this_folders_cake_and_returns_once_it_has_exited(self):
        pid = self.start_cake()
        self.as_on_windows()
        self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(exists(pid), "stop said stopped while the process still ran")
        self.assertFalse(os.path.exists(paths.pid_file()))
        self.assertTrue(self.calls.all_closed())
        with open(paths.log_file(), encoding="utf-8") as f:
            self.assertEqual(f.read().splitlines()[-1], text("serve_stopped"), "it ended as on SIGTERM")

    def test_a_pid_file_whose_process_has_ended_is_removed_without_asking(self):
        self.as_on_windows()
        self.write_pid_file(NO_SUCH_PID)
        with mock.patch.object(daemon, "ask") as asked:
            self.assertEqual(self.stop(), (0, text("was_not_running")))
        asked.assert_not_called()
        self.assertFalse(os.path.exists(paths.pid_file()))

    def test_a_live_process_that_no_cake_answers_for_is_left_alone(self):
        """After a restart the id in cake.pid may be another program's; on Windows os.kill would end it at once."""
        other = launched(self, STAYS)
        self.as_on_windows()
        self.write_pid_file(other)
        code, said = self.stop()
        self.assertEqual((code, said), (1, self.unsure(other)))
        look = f'(Get-CimInstance Win32_Process -Filter "ProcessId={other}").CommandLine'
        self.assertLess(said.index(look), said.index("taskkill"), "taskkill only for what the look shows")
        self.assertTrue(exists(other))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_a_sandbox_that_forbids_the_local_connection_is_named_and_nothing_is_asked(self):
        """An AI tool's sandbox may let no connection reach a local port: stop cannot check the process there, and what
        to do is to run it in a terminal of your own, not to look for another program or port. Windows refuses with
        WSAEACCES, which Python gives errno EACCES, or with WSAENETUNREACH, which only Windows' Python names."""
        other = launched(self, STAYS)
        self.as_on_windows()
        self.write_pid_file(other)
        asked = AssertionError("stop asked a page it could not check")
        names = {} if os.name == "nt" else {WSAENETUNREACH: "WSAENETUNREACH"}  # as Python on Windows names it
        for refusal in (windows_error(PermissionError, errno.EACCES, WSAEACCES), OSError(WSAENETUNREACH, "no route")):
            with self.subTest(refusal=refusal):
                with mock.patch.dict(errno.errorcode, names), mock.patch.object(daemon, "ask", side_effect=asked), \
                        mock.patch("socket.create_connection", side_effect=refusal):
                    code, said = self.stop()
                self.assertEqual((code, said), (1, text("stop_blocked", pid=other, base=base_url(load_cfg()),
                                                        error=refusal.strerror, launcher=paths.launcher())))
                self.assertNotIn("taskkill", said)
                self.assertTrue(exists(other))
                self.assertTrue(os.path.exists(paths.pid_file()))

    def test_a_cake_that_answers_as_another_process_is_not_asked(self):
        cake = self.start_cake()
        other = launched(self, STAYS)
        self.as_on_windows()
        self.write_pid_file(other)
        with mock.patch.object(daemon, "ask", wraps=daemon.ask) as asked:
            self.assertEqual(self.stop(), (1, self.unsure(other)))
        asked.assert_not_called()
        self.assertTrue(daemon.running_here(), "the cake still answers")
        self.assertTrue(exists(cake) and exists(other))

    def test_a_cake_that_is_another_process_refuses_and_nothing_stops(self):
        """Its health named the pid file's id (it changed hands between the two requests, say): the server checks
        the id again, refuses with 409, and stop leaves everything running."""
        cake = self.start_cake()
        other = launched(self, STAYS)
        self.as_on_windows()
        self.write_pid_file(other)
        with self.answering_as(other):
            self.assertEqual(self.stop(), (1, self.unsure(other)))
        self.assertTrue(exists(cake) and exists(other))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_another_folders_cake_is_not_stopped_even_with_its_id(self):
        elsewhere = tempfile.mkdtemp(prefix="agentcake-daemon-windows-elsewhere-")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        cake = self.start_cake(home=elsewhere)
        self.as_on_windows()
        self.write_pid_file(cake)
        self.assertEqual(self.stop(), (1, text("stop_other_folder", pid=cake, pid_file=paths.tilde(paths.pid_file()),
                                               other=paths.tilde(elsewhere), folder=paths.tilde(self.home),
                                               launcher=paths.launcher())))
        self.assertTrue(exists(cake))
        self.assertIsNotNone(daemon.running())

    def test_the_cake_checked_is_the_cake_asked(self):
        """The settings are read once: a port changed meanwhile sends neither request elsewhere."""
        pid = self.start_cake()
        self.as_on_windows()
        moved = dict(load_cfg(), port=free_port())  # nothing answers there
        with mock.patch.object(daemon, "load_cfg", side_effect=[load_cfg(), moved, moved]):
            self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(exists(pid))

    def test_a_cake_that_has_not_exited_in_time_is_reported_with_taskkill_and_keeps_its_pid_file(self):
        """Held all along, the process is still the server when stop gives up on it, its page gone: taskkill ends
        that one. A second stop would find no page to ask, so none is offered."""
        self.wait_at_most(0.2)
        other = launched(self, STAYS)  # asked, it stays
        self.as_on_windows()
        self.write_pid_file(other)
        with self.answering_once_as(other), mock.patch.object(daemon, "ask", return_value={"pid": other}):
            code, said = self.stop()
        self.assertEqual((code, said), (1, self.did_not_stop(other, 0.2)))
        self.assertIn(f"taskkill /PID {other} /F", said)
        self.assertNotIn(f"{paths.launcher()} stop", said)
        self.assertEqual(self.waited(), [(other, 200)])
        self.assertTrue(exists(other))
        self.assertTrue(os.path.exists(paths.pid_file()), "kept: the server it names still runs")

    def test_a_cake_this_user_may_not_open_is_waited_for_until_no_process_has_its_id(self):
        """Another user's process, or an elevated one: Windows refuses a handle until the process is gone."""
        cake = self.start_cake()
        self.as_on_windows(Winapi(denied={cake}))
        self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(exists(cake), "stop said stopped while the process still ran")
        self.assertFalse(os.path.exists(paths.pid_file()))

    def test_a_cake_this_user_may_not_open_that_stays_is_reported_without_an_id_to_end(self):
        """Its page stops answering before it has exited: only the process's end says it has stopped. Not held, its
        id may be another program's by the time stop gives up, so stop says it cannot tell and names no id to end."""
        self.wait_at_most(0.2)
        other = launched(self, STAYS)
        self.as_on_windows(Winapi(denied={other}))
        self.write_pid_file(other)
        with self.answering_once_as(other), mock.patch.object(daemon, "ask", return_value={"pid": other}):
            code, said = self.stop()
        self.assertEqual(code, 1)
        self.unconfirmed(said, other)
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_the_id_of_a_server_not_held_that_passes_on_is_never_named_to_end(self):
        """This user may not open the server, which ends when asked; its id goes to another program at once, which
        stop cannot tell from the server: it says it cannot tell whether the server has exited, and names no id."""
        self.wait_at_most(0.2)
        calls = Winapi(states={SERVER: RUNNING}, denied={SERVER})
        self.as_on_windows(calls)
        self.write_pid_file(SERVER)
        def asked(*_):  # it answers with its id, as the server does, and ends
            calls.end(SERVER)
            return {"pid": SERVER}

        with self.answering_once_as(SERVER), mock.patch.object(daemon, "ask", side_effect=asked):
            code, said = self.stop()
        self.assertEqual(code, 1)
        self.unconfirmed(said, SERVER)

    def test_an_answer_cut_short_still_waits_for_the_exit(self):
        """serve() may end before its answer is out: the request was taken, and the exit says it was."""
        cake = self.start_cake()
        self.as_on_windows()
        really_ask = daemon.ask

        def ask_and_lose_the_answer(*args):
            really_ask(*args)
            raise http.client.RemoteDisconnected("Remote end closed connection without response")

        with mock.patch.object(daemon, "ask", side_effect=ask_and_lose_the_answer):
            self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(exists(cake))

    def test_a_refusal_is_reported_and_nothing_is_waited_for(self):
        other = launched(self, STAYS)
        self.as_on_windows()
        self.write_pid_file(other)
        refusal = daemon.ErrorAnswer(403, "not this computer's page")
        with self.answering_as(other), mock.patch.object(daemon, "ask", side_effect=refusal):
            code, said = self.stop()
        log = paths.tilde(paths.log_file())
        self.assertEqual((code, said), (1, text("stop_refused", pid=other, error=refusal, log=log)))
        self.assertIn(f"Run this command again. If it refuses again, see {log}", said)
        self.assertIn(f"run  taskkill /PID {other} /F . If that says Access is denied", said)  # it answered: asked
        self.assertEqual(self.waited(), [])
        self.assertTrue(os.path.exists(paths.pid_file()))

    def stop_the_server(self, meanwhile=lambda: None):
        """stop() of SERVER, a process of the stand-in that ends when asked, after meanwhile() runs."""
        calls = Winapi(states={SERVER: RUNNING})
        self.as_on_windows(calls)
        self.write_pid_file(SERVER)

        def asked(*_):  # it answers with its id, as the server does, and ends
            calls.end(SERVER)
            meanwhile()
            return {"pid": SERVER}

        with self.answering_as(SERVER), mock.patch.object(daemon, "ask", side_effect=asked):
            return self.stop()

    def test_the_servers_id_cannot_pass_to_another_program_as_it_ends(self):
        """Windows gives an ended process's id to the next program once nothing holds that process: stop holds it from
        before it asks, so that it sees the end, never the next program's run."""
        self.assertEqual(self.stop_the_server(), (0, text("stopped")))
        self.assertTrue(self.calls.all_closed())

    def test_a_pid_file_a_new_start_wrote_meanwhile_is_kept(self):
        self.assertEqual(self.stop_the_server(lambda: self.write_pid_file(SERVER + 1)), (0, text("stopped")))
        self.assertEqual(processes.read_pid(paths.pid_file()), SERVER + 1)

    def test_a_pid_file_another_stop_removed_meanwhile_is_no_error(self):
        self.assertEqual(self.stop_the_server(lambda: os.remove(paths.pid_file())), (0, text("stopped")))

    def test_a_pid_file_windows_will_not_remove_is_left_and_the_stop_still_said(self):
        """Windows refuses to remove a file another process has open (a status reading it, say): the server has
        stopped all the same, and the next stop finds that no process has the id the file names."""
        refused = windows_error(PermissionError, errno.EACCES, SHARING_VIOLATION)
        with mock.patch("os.remove", side_effect=refused):
            self.assertEqual(self.stop_the_server(), (0, text("stopped")))
        self.assertEqual(processes.read_pid(paths.pid_file()), SERVER)


class WindowsStart(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-daemon-windows-start-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)

    def start(self, in_job, answers):
        """start()'s exit code and printed lines, with a server stood in that starts (in a job, or not) and answers
        as given, one after another (the first: whether one already runs)."""
        out = io.StringIO()
        with mock.patch.object(paths, "windows", return_value=True), \
                mock.patch.object(processes, "start_detached", return_value=(mock.Mock(pid=SERVER), in_job)), \
                mock.patch.object(daemon, "running", side_effect=answers), \
                contextlib.redirect_stdout(out):
            code = start_command.start()
        return code, out.getvalue().splitlines()

    @staticmethod
    def in_job_words():
        """start_in_job as start prints it on Windows: with the launcher Windows names (paths.launcher() with
        paths.windows() stood in, as for start)."""
        with mock.patch.object(paths, "windows", return_value=True):
            return text("start_in_job", launcher=paths.launcher())

    def test_a_server_that_could_not_leave_the_job_may_stop_with_the_command_and_start_says_so(self):
        """At once, before start waits: an AI tool may end the command that ran start before the wait ends."""
        code, said = self.start(in_job=True, answers=[None, {"ok": True, "pid": SERVER}])
        self.assertEqual(code, 0)
        self.assertEqual(said, [self.in_job_words(), text("started", pid=SERVER, base=base_url(load_cfg()))])

    def test_one_in_the_job_that_did_not_come_up_in_time_is_said_so_too(self):
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"start_wait_s": 0.2, "start_poll_s": 0.05}, f)
        code, said = self.start(in_job=True, answers=lambda *_: None)
        self.assertEqual(code, 1)
        self.assertEqual(said, [self.in_job_words(), text("did_not_start", log=paths.log_file())])

    def test_a_server_out_of_the_job_needs_no_word_more(self):
        self.assertEqual(self.start(in_job=False, answers=[None, {"ok": True, "pid": SERVER}]),
                         (0, [text("started", pid=SERVER, base=base_url(load_cfg()))]))


if __name__ == "__main__":
    unittest.main()
