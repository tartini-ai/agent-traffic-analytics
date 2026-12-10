"""agentcake/locks.py owner(): one process at a time owns a data folder, by holding its owner.lock.

    CAKE_HOME="$(mktemp -d)" python3 -I -m unittest discover -s tests -p test_owner_lock.py -v

The process that owns the data folder (CAKE_HOME) holds owner.lock: serve while it runs, and a command that writes
cake.db or the replay chunks in its own process (delete, migrate) while it does. Inside a hold, owner() goes on at
once, in any thread of the process. Another process waits for it, trying every lock_poll_s for up to owner_wait_s
(data/files.json), and is then refused with the folder and the holder's process id, which the lock file keeps after
its first byte (the byte Windows locks; another process can read the rest). A program the holder started does not
keep the lock: once the holder is killed, the folder is free while that program still runs. The checks run with this
system's lock and, on other systems, with the Windows branch (test_locks.py's stand-in for msvcrt).

Setting a database up (store.db(): a new one, or one an older cake made) writes it, so the process doing it owns the
folder meanwhile; it waits for another owner as above, but for db_timeout_s (a set-up is a write), and opens the
database owning nothing once the owner has set it up meanwhile (another process that opened it first). A database
already set up is opened without owning the folder, so a command that only reads it goes on at once while the server
runs.
"""
import contextlib
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_locks import ROOT, StandInMsvcrt  # noqa: E402
from agentcake import config, locks, paths, store  # noqa: E402
from agentcake.datafiles import load  # noqa: E402

# Owns the data folder of CAKE_HOME until its input ends; says "held" first. With "child", it first starts a program
# that runs for a minute and says that program's process id instead. That program is given every file the holder may
# pass on (close_fds=False), so only how Python opens the lock file keeps the lock from it, not how it was started.
HOLDER = ("import subprocess, sys; sys.path.insert(0, sys.argv[1]); from agentcake import locks\n"
          "with locks.owner():\n"
          "    if sys.argv[2:] == ['child']:\n"
          "        child = subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(60)'],\n"
          "                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, close_fds=False)\n"
          "        print(child.pid, flush=True)\n"
          "    else:\n"
          "        print('held', flush=True)\n"
          "    sys.stdin.read()\n")

SETS_UP = ("import sys; sys.path.insert(0, sys.argv[1]); from agentcake import locks, store\n"
           "with locks.owner():\n"
           "    print('held', flush=True)\n"
           "    sys.stdin.readline()\n"
           "    store.db().close()\n"
           "    print('set up', flush=True)\n"
           "    sys.stdin.read()\n")  # a process that opened the new database first: it sets it up, and goes on


def start_owner(*args):
    """A process that owns the data folder of this process's CAKE_HOME (HOLDER)."""
    return subprocess.Popen([sys.executable, "-I", "-c", HOLDER, ROOT, *args], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, encoding="utf-8")


@contextlib.contextmanager
def owned_elsewhere():
    """Another process owns the data folder of CAKE_HOME while inside; yields that process."""
    holder = start_owner()
    try:
        if holder.stdout.readline().strip() != "held":
            raise AssertionError("the other process does not own the data folder")
        yield holder
    finally:
        holder.communicate()


def ask_elsewhere(wait=True):
    """What another process is told when it asks to own the folder of CAKE_HOME now: "held" (it lets go at once),
    or the refusal, "Owned <pid>", without a wait."""
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from agentcake import locks\n"
            "try:\n"
            "    with locks.owner(wait_s=None if sys.argv[2] == 'wait' else 0):\n"
            "        print('held')\n"
            "except locks.Owned as e:\n"
            "    print('Owned', e.pid)\n")
    out = subprocess.run([sys.executable, "-I", "-c", code, ROOT, "wait" if wait else "now"], capture_output=True,
                         text=True, encoding="utf-8")
    return out.stdout.strip() or out.stderr


@contextlib.contextmanager
def waits_in_no_time():
    """locks' clock and sleep stood in, so a wait takes no time; yields the list of the waits."""
    waits = []
    with mock.patch.multiple(locks, monotonic=lambda: sum(waits), sleep=waits.append):
        yield waits


class Owner:
    """What owner() does, whichever lock runs it."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-owner-")
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"CAKE_HOME": self.home})
        env.start()
        self.addCleanup(env.stop)
        self.limit = load("data/files.json")["owner_wait_s"]

    def test_this_process_holds_it_and_the_lock_file_names_it_after_its_first_byte(self):
        with locks.owner():
            with open(paths.owner_lock_file(), "rb") as f:
                f.seek(1)
                self.assertEqual(f.read(), f"{os.getpid()}\n".encode())

    def test_inside_a_hold_owner_goes_on_at_once_in_any_thread(self):
        """The running cake owns the folder, and its deletion (POST /api/delete) runs in a thread of it."""
        done = []
        with mock.patch.object(locks, "sleep", side_effect=AssertionError("waited")):
            with locks.owner():
                with locks.owner():
                    done.append("nested")
                thread = threading.Thread(target=lambda: self.hold(done))
                thread.start()
                thread.join()
        self.assertEqual(done, ["nested", "thread"])
        self.assertEqual(ask_elsewhere(), "held", "let go once the last hold ended")

    def test_another_process_is_refused_while_this_one_holds_it(self):
        with locks.owner():
            self.assertIn(f"Owned {os.getpid()}", ask_elsewhere(wait=False))

    def test_this_process_waits_up_to_the_limit_then_is_told_which_process_holds_it(self):
        with owned_elsewhere() as holder, waits_in_no_time() as waits:
            with self.assertRaises(locks.Owned) as raised:
                with locks.owner():
                    self.fail("owned a folder another process holds")
        self.assertAlmostEqual(sum(waits), self.limit, msg="it waited for the holder, up to the limit")
        poll = load("data/files.json")["lock_poll_s"]
        self.assertTrue(all(wait == poll for wait in waits[:-1]) and 0 < waits[-1] <= poll, "every lock_poll_s")
        error = raised.exception
        self.assertEqual((error.folder, error.pid), (self.home, holder.pid))
        self.assertIn(str(holder.pid), str(error))
        self.assertIn(paths.tilde(self.home), str(error))

    def test_a_holder_that_lets_go_while_it_waits_hands_the_folder_over(self):
        """stop has just said the server stopped, and Windows lets go of its lock a little later."""
        holder = start_owner()
        self.assertEqual(holder.stdout.readline().strip(), "held")
        waits = []

        def wait_once(seconds):
            waits.append(seconds)
            holder.communicate()

        with mock.patch.object(locks, "sleep", wait_once):
            with locks.owner():
                pass
        self.assertEqual(waits, [load("data/files.json")["lock_poll_s"]])

    def test_without_a_process_id_in_the_lock_file_it_names_the_folder(self):
        with owned_elsewhere():
            with open(paths.owner_lock_file(), "r+b") as f:  # as a holder that may not write the file leaves it
                f.seek(1)
                f.truncate()
            with self.assertRaises(locks.Owned) as raised:
                with locks.owner(wait_s=0):
                    self.fail("owned a folder another process holds")
        self.assertIsNone(raised.exception.pid)
        self.assertIn(paths.tilde(self.home), str(raised.exception))

    @unittest.skipUnless(hasattr(signal, "SIGKILL"), "Windows: TerminateProcess is kill() there, and the test below")
    def test_a_program_the_holder_started_does_not_keep_the_folder_once_the_holder_is_killed(self):
        """serve starts the monthly update in a program of its own, which can run for minutes: killed, serve must
        not leave its lock to that program (flock belongs to the open file, which a program it starts would share if
        the file were passed on: Python opens files so that it is not, PEP 446)."""
        holder = start_owner("child")
        child = int(holder.stdout.readline())
        self.addCleanup(self.end, child)
        holder.kill()
        holder.communicate()
        os.kill(child, 0)  # still running
        with locks.owner():
            pass

    def hold(self, done):
        with locks.owner():
            done.append("thread")

    def end(self, pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


class DatabaseSetUp(unittest.TestCase):
    """store.db() owns the folder while it sets a database up, and only then."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-owner-")
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"CAKE_HOME": self.home})
        env.start()
        self.addCleanup(env.stop)

    def test_a_set_up_owns_the_folder_while_it_writes(self):
        told, set_up = [], store._set_up

        def asking_first(con):
            told.append(ask_elsewhere(wait=False))
            set_up(con)

        with mock.patch.object(store, "_set_up", asking_first):
            store.db().close()
        self.assertEqual(told, [f"Owned {os.getpid()}"])
        self.assertEqual(ask_elsewhere(wait=False), "held", "let go once it is set up")

    def test_a_set_up_waits_for_another_owner_then_is_refused_and_writes_nothing(self):
        """A database an older cake made, opened while another process owns the folder."""
        store.db().close()
        self.set_version(0)
        with owned_elsewhere() as holder, waits_in_no_time() as waits:
            with self.assertRaises(locks.Owned) as raised:
                store.db()
        self.assertAlmostEqual(sum(waits), config.load_cfg()["db_timeout_s"])
        self.assertEqual(raised.exception.pid, holder.pid)
        self.assertEqual(self.set_version(), 0, "not set up")

    def test_a_database_the_owner_sets_up_meanwhile_is_opened_owning_nothing(self):
        """Two processes open a new database at once: the first owns the folder and sets it up while the other
        waits to set it up itself. The other opens it once it is set up, not when the first lets go of the folder
        (perhaps much later), as a database set up already is opened."""
        holder = subprocess.Popen([sys.executable, "-I", "-c", SETS_UP, ROOT], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.addCleanup(holder.communicate)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        asked, sleep = [], locks.sleep

        def set_up_there(seconds):
            if not asked:  # it waits for the folder now: the server sets the database up meanwhile
                asked.append(seconds)
                holder.stdin.write("go\n")
                holder.stdin.flush()
                self.assertEqual(holder.stdout.readline().strip(), "set up")
            sleep(seconds)

        with mock.patch.object(locks, "sleep", set_up_there):
            con = store.db()
        try:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], store.SCHEMA_VERSION)
        finally:
            con.close()
        self.assertEqual(len(asked), 1)
        self.assertEqual(ask_elsewhere(wait=False), f"Owned {holder.pid}", "the first keeps the folder")

    def test_a_database_set_up_already_is_opened_at_once_while_another_process_owns_the_folder(self):
        """The running server owns the folder: a command that only reads the database does not wait for it."""
        store.db().close()
        with owned_elsewhere(), mock.patch.object(locks, "sleep", side_effect=AssertionError("waited")):
            store.db().close()

    def set_version(self, version=None):
        """The database's user_version, after setting it to version when one is given."""
        con = sqlite3.connect(paths.db_file())
        try:
            if version is not None:
                con.execute(f"PRAGMA user_version = {int(version)}")
            return con.execute("PRAGMA user_version").fetchone()[0]
        finally:
            con.close()


class ThisSystemsLock(Owner, unittest.TestCase):
    """flock here; msvcrt.locking on Windows."""


@unittest.skipIf(locks.WINDOWS, "on Windows, ThisSystemsLock runs the real msvcrt")
class WindowsBranch(Owner, unittest.TestCase):
    """The Windows branch on this system, with test_locks.py's stand-in msvcrt; other processes run this system's own
    lock."""

    def setUp(self):
        super().setUp()
        self.msvcrt = StandInMsvcrt()
        for patch in (mock.patch.object(locks, "WINDOWS", True), mock.patch.dict(sys.modules, {"msvcrt": self.msvcrt})):
            patch.start()
            self.addCleanup(patch.stop)

    def test_it_locks_the_first_byte_and_writes_after_it(self):
        with locks.owner():
            pass
        self.assertEqual(self.msvcrt.calls, [(self.msvcrt.LK_NBLCK, 0, 1), (self.msvcrt.LK_UNLCK, 0, 1)])


if __name__ == "__main__":
    unittest.main()
