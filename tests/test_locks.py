"""agentcake/locks.py: an exclusive lock on a file, shared by every process, on Linux, macOS and Windows.

    python3 -I -m unittest discover -s tests -p test_locks.py -v      (from the AgentCake folder)

The same behaviour is checked twice: with this system's own lock (flock here, msvcrt.locking on Windows), and on
other systems with the Windows branch, where a stand-in for msvcrt locks the way Windows does. The package must import
where there is no fcntl, as on Windows.
"""
import errno
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agentcake import locks  # noqa: E402
from agentcake.datafiles import load  # noqa: E402

PACKAGE = os.path.join(ROOT, "agentcake")
# Holds the lock of argv[2] until its input ends; says "held" or "refused" first.
HOLDER = ("import sys; sys.path.insert(0, sys.argv[1]); from agentcake import locks\n"
          "with locks.exclusive(sys.argv[2], wait=False) as held:\n"
          "    print('held' if held else 'refused', flush=True); sys.stdin.read()\n")
MSVCRT_MODES = {"LK_UNLCK": 0, "LK_LOCK": 1, "LK_NBLCK": 2, "LK_RLCK": 3, "LK_NBRLCK": 4}  # protocol: msvcrt's values


class StandInMsvcrt:
    """msvcrt.locking() as Windows has it: the lock belongs to the open file (flock does too, so it does the
    locking here), a byte another open file holds raises PermissionError (EACCES), and each call's mode, the file's
    position and the byte count are noted."""

    def __init__(self):
        import fcntl

        self.fcntl, self.calls = fcntl, []
        for name, value in MSVCRT_MODES.items():
            setattr(self, name, value)

    def locking(self, fd, mode, nbytes):
        self.calls.append((mode, os.lseek(fd, 0, os.SEEK_CUR), nbytes))
        if mode == self.LK_UNLCK:
            self.fcntl.flock(fd, self.fcntl.LOCK_UN)
        elif mode == self.LK_NBLCK:
            try:
                self.fcntl.flock(fd, self.fcntl.LOCK_EX | self.fcntl.LOCK_NB)
            except BlockingIOError:
                raise PermissionError(errno.EACCES, os.strerror(errno.EACCES)) from None
        else:
            raise AssertionError(f"locks.py uses only the non-blocking lock and the unlock, not mode {mode}")


class Behaviour:
    """What exclusive() does, whichever lock runs it."""

    def setUp(self):
        folder = tempfile.mkdtemp(prefix="agentcake-locks-")
        self.addCleanup(shutil.rmtree, folder, True)
        self.path = os.path.join(folder, "updates.lock")

    def test_the_lock_is_held_and_its_file_made(self):
        with locks.exclusive(self.path, wait=False) as held:
            self.assertTrue(held)
        self.assertTrue(os.path.isfile(self.path))

    def test_an_existing_lock_file_keeps_what_it_holds(self):
        """Made when missing, never emptied: a lock file another version wrote stays as it was."""
        with open(self.path, "wb") as f:
            f.write(b"written by an older version")
        with locks.exclusive(self.path, wait=False) as held:
            self.assertTrue(held)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), b"written by an older version")

    def test_a_second_open_in_the_same_process_is_refused_while_the_first_holds_it(self):
        with locks.exclusive(self.path, wait=False) as first:
            with locks.exclusive(self.path, wait=False) as second:
                self.assertEqual((first, second), (True, False))

    def test_it_is_free_again_once_let_go(self):
        with locks.exclusive(self.path, wait=False):
            pass
        with locks.exclusive(self.path, wait=True) as held:
            self.assertTrue(held)

    def test_another_process_is_refused_while_this_one_holds_it(self):
        with locks.exclusive(self.path, wait=False) as held:
            self.assertTrue(held)
            self.assertEqual(self.hold_elsewhere(), "refused")

    def test_this_process_is_refused_while_another_one_holds_it(self):
        holder = self.start_holder()
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            with locks.exclusive(self.path, wait=False) as held:
                self.assertFalse(held)
        finally:
            holder.communicate()
        with locks.exclusive(self.path, wait=False) as held:
            self.assertTrue(held, "the other process has ended, and its lock with it")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root may write any file")
    def test_a_lock_file_this_user_may_not_write_still_locks(self):
        """Another user's lock file: root ran `agentcake lists update` on the data folder."""
        with open(self.path, "wb"):
            pass
        os.chmod(self.path, 0o444)  # protocol: readable by all, writable by none
        self.addCleanup(os.chmod, self.path, 0o644)  # protocol: so that the folder can be removed on Windows too
        with locks.exclusive(self.path, wait=False) as first:
            with locks.exclusive(self.path, wait=False) as second:
                self.assertEqual((first, second), (True, False))

    def test_a_lock_file_that_cannot_be_made_raises_the_refusal(self):
        """The folder refuses the new file (another user's data folder: config.lock, owner.lock): the refusal is
        raised, not the missing file the read-only open after it finds."""
        refusal, real_open = PermissionError(errno.EACCES, os.strerror(errno.EACCES), self.path), open

        def opening(file, mode="r", *args, **kwargs):
            if file == self.path and "a" in mode:
                raise refusal
            return real_open(file, mode, *args, **kwargs)
        with mock.patch.object(locks, "open", opening, create=True), self.assertRaises(PermissionError) as raised:
            with locks.exclusive(self.path, wait=False):
                pass
        self.assertIs(raised.exception, refusal)

    @unittest.skipIf(os.name == "nt", "Windows keeps no write bit for a folder: the test above stands in")
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root may write in any folder")
    def test_in_a_folder_this_user_may_not_write_the_refusal_is_raised(self):
        folder = os.path.dirname(self.path)
        os.chmod(folder, 0o555)  # protocol: readable and searchable by all, writable by none
        self.addCleanup(os.chmod, folder, 0o755)  # protocol: so that the folder can be removed
        with self.assertRaises(PermissionError) as raised:
            with locks.exclusive(self.path, wait=False):
                pass
        self.assertEqual(raised.exception.filename, self.path)

    def start_holder(self):
        return subprocess.Popen([sys.executable, "-I", "-c", HOLDER, ROOT, self.path], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True, encoding="utf-8")

    def hold_elsewhere(self):
        """What another process is told when it asks for the lock now (it lets go at once)."""
        holder = self.start_holder()
        said, _ = holder.communicate()
        return said.strip()


class ThisSystemsLock(Behaviour, unittest.TestCase):
    """flock here; msvcrt.locking on Windows."""


@unittest.skipIf(locks.WINDOWS, "on Windows, ThisSystemsLock runs the real msvcrt")
class WindowsBranch(Behaviour, unittest.TestCase):
    """The Windows branch on this system, with the stand-in msvcrt. Another process runs this system's own lock,
    which holds the same file against it as Windows' does: both belong to the open file."""

    def setUp(self):
        super().setUp()
        self.msvcrt = StandInMsvcrt()
        for patch in (mock.patch.object(locks, "WINDOWS", True), mock.patch.dict(sys.modules, {"msvcrt": self.msvcrt})):
            patch.start()
            self.addCleanup(patch.stop)

    def test_fcntl_is_never_imported(self):
        with mock.patch.dict(sys.modules, {"fcntl": None}):  # an import of fcntl now raises ImportError
            with locks.exclusive(self.path, wait=True) as held:
                self.assertTrue(held)

    def test_it_locks_and_unlocks_the_first_byte_whatever_the_files_position(self):
        with open(self.path, "wb") as f:
            f.write(b"written by an older version")  # the file opened to append is at its end
        with locks.exclusive(self.path, wait=False):
            pass
        self.assertEqual(self.msvcrt.calls, [(self.msvcrt.LK_NBLCK, 0, 1), (self.msvcrt.LK_UNLCK, 0, 1)])

    def test_a_waiting_process_tries_again_every_poll_until_the_holder_lets_go(self):
        holder = self.start_holder()
        self.assertEqual(holder.stdout.readline().strip(), "held")
        waits = []

        def wait_once(seconds):  # the holder lets go during the first wait
            waits.append(seconds)
            holder.communicate()

        with mock.patch.object(locks, "sleep", wait_once):
            with locks.exclusive(self.path, wait=True) as held:
                self.assertTrue(held)
        self.assertEqual(waits, [load("data/files.json")["lock_poll_s"]])
        self.assertEqual([mode for mode, _, _ in self.msvcrt.calls],
                         [self.msvcrt.LK_NBLCK, self.msvcrt.LK_NBLCK, self.msvcrt.LK_UNLCK])

    def test_without_wait_it_does_not_try_again(self):
        with locks.exclusive(self.path, wait=False):
            with mock.patch.object(locks, "sleep", side_effect=AssertionError("waited")):
                with locks.exclusive(self.path, wait=False) as held:
                    self.assertFalse(held)

    def test_any_other_error_of_the_lock_is_raised(self):
        with mock.patch.object(self.msvcrt, "locking", side_effect=OSError(errno.EBADF, "Bad file descriptor")):
            with self.assertRaises(OSError) as raised:
                with locks.exclusive(self.path, wait=True):
                    self.fail("held a lock it never got")
        self.assertEqual(raised.exception.errno, errno.EBADF)


class WithoutFcntl(unittest.TestCase):
    """Windows has no fcntl: every module of the package must import without it (updates.py imported it at the top,
    and the server, doctor and the settings page all import updates)."""

    def test_every_module_of_the_package_imports(self):
        code = ("import importlib, sys; sys.modules['fcntl'] = None; sys.path.insert(0, sys.argv[1])\n"
                "for name in sys.argv[2:]:\n"
                "    importlib.import_module(name)\n")
        out = subprocess.run([sys.executable, "-I", "-c", code, ROOT, *package_modules()], capture_output=True,
                             text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)


def package_modules():
    """The dotted name of every module of the package, but __main__, which runs the command line."""
    names = []
    for folder, folders, files in os.walk(PACKAGE):
        folders[:] = sorted(name for name in folders if os.path.isfile(os.path.join(folder, name, "__init__.py")))
        for name in sorted(files):
            if name.endswith(".py") and name != "__main__.py":
                relative = os.path.relpath(os.path.join(folder, name[:-len(".py")]), ROOT)
                names.append(relative.replace(os.sep, ".").removesuffix(".__init__"))
    return names


if __name__ == "__main__":
    unittest.main()
