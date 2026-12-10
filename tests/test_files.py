"""agentcake/files.py: replacing, deleting and reading files that another process may have open.

    python3 -I -m unittest discover -s tests -p test_files.py -v      (from the AgentCake folder)

On Windows a file another process has open cannot be replaced or deleted (PermissionError) until it lets go, and a
file a save is swapping in cannot be opened at that moment. The Windows branch runs here with files.WINDOWS set, a
stand-in for the system call that refuses as Windows does, and a clock that only moves when the code waits.
"""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agentcake import config, files, paths  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from windows_fixtures import in_use, refused  # noqa: E402

RETRY = load("data/files.json")["busy_retry_s"]
SAVES = 200  # settings saved while another thread reads them
HALFWAY = SAVES // 2  # the save the others wait at until the reader has read it
READ_WAIT_S = 10  # how long they wait
# between two reads, as between two requests: a reader that never pauses has the file open nearly all the time, and on
# Windows a save can then meet it at each of its tries (data/files.json busy_retry_s), which no server's requests do
READ_PAUSE_S = 0.01


class Clock:
    """monotonic() and sleep() for files.py: time passes only when it sleeps."""

    def __init__(self):
        self.now, self.slept = 0.0, []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class Scratch(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="agentcake-files-")
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.clock = Clock()
        for patch in (mock.patch.object(files, "monotonic", self.clock.monotonic),
                      mock.patch.object(files, "sleep", self.clock.sleep)):
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, name, text):
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()


class OnThisSystem(Scratch):
    def test_replace_puts_the_new_file_in_place_of_the_old(self):
        new, old = self.write("config.json.tmp", "new"), self.write("config.json", "old")
        files.replace(new, old)
        self.assertEqual(self.read(old), "new")
        self.assertFalse(os.path.exists(new))

    def test_remove_and_remove_tree_delete(self):
        path, tree = self.write("chunk.bin", "x"), os.path.join(self.folder, "snapshot")
        os.makedirs(os.path.join(tree, "inside"))
        files.remove(path)
        files.remove_tree(tree)
        self.assertEqual(os.listdir(self.folder), [])

    def test_removed_now_says_it_removed(self):
        self.assertTrue(files.removed_now(self.write("chunk.bin", "x")))
        self.assertEqual(os.listdir(self.folder), [])

    def test_read_text_gives_the_files_text(self):
        self.assertEqual(files.read_text(self.write("config.json", '{"port": 7878}')), '{"port": 7878}')


@unittest.skipIf(files.WINDOWS, "on Windows, WindowsBranch is this system's own")
class ElsewhereThanWindows(Scratch):
    """On Linux and macOS a refusal is real: no reader lets go of it, so it is raised at once."""

    def test_a_refused_replace_is_raised_at_once(self):
        with mock.patch("os.replace", refused(1, os.replace)) as replace:
            with self.assertRaises(PermissionError):
                files.replace(self.write("a", "a"), os.path.join(self.folder, "b"))
        self.assertEqual((replace.calls, self.clock.slept), (1, []))

    def test_a_refused_remove_now_is_raised(self):
        with mock.patch("os.remove", refused(1, os.remove)):
            with self.assertRaises(PermissionError):
                files.removed_now(self.write("chunk.bin", "x"))

    def test_a_refused_read_is_raised_at_once(self):
        path = self.write("config.json", "{}")
        with mock.patch.object(files, "open", refused(1, open), create=True) as opened:
            with self.assertRaises(PermissionError):
                files.read_text(path)
        self.assertEqual((opened.calls, self.clock.slept), (1, []))


class WindowsBranch(Scratch):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(files, "WINDOWS", True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_replace_tries_again_until_the_reader_lets_go(self):
        new, old = self.write("config.json.tmp", "new"), self.write("config.json", "old")
        with mock.patch("os.replace", refused(2, os.replace)) as replace:
            files.replace(new, old)
        self.assertEqual(self.read(old), "new")
        self.assertEqual((replace.calls, self.clock.slept), (3, [RETRY["every"]] * 2))

    def test_the_settings_are_read_again_while_a_save_swaps_their_file_in(self):
        """A thread opens config.json at the moment a save replaces it, and Windows refuses the open (PermissionError,
        as GitHub's Windows machines showed in SavingWhileReading). The read is tried again, as a replace is."""
        real_open, refusals = open, []

        def opening(path, *args, **kwargs):
            if path == paths.config_file() and len(refusals) < 2:
                refusals.append(path)
                raise in_use(path)
            return real_open(path, *args, **kwargs)

        with mock.patch.dict(os.environ, {"CAKE_HOME": self.folder}):
            config.save_user(judge_quiet_s=7)
            with mock.patch("builtins.open", opening):
                self.assertEqual(config.user_settings()["judge_quiet_s"], 7)
        self.assertEqual((len(refusals), self.clock.slept), (2, [RETRY["every"]] * 2))

    def test_a_file_that_stays_busy_raises_the_last_refusal_once_the_time_is_up(self):
        new, old = self.write("config.json.tmp", "new"), self.write("config.json", "old")
        with mock.patch("os.replace", refused(sys.maxsize, os.replace)) as replace:
            with self.assertRaises(PermissionError):
                files.replace(new, old)
        self.assertEqual(sum(self.clock.slept), RETRY["for"])
        self.assertEqual(replace.calls, len(self.clock.slept) + 1)
        self.assertEqual(self.read(old), "old")

    def test_the_last_try_comes_when_the_time_is_up(self):
        """A try that itself takes most of the time (a tree half removed) is followed by a wait of what is left."""
        starts = []

        def slow_refusal(path):
            starts.append(self.clock.now)
            self.clock.now += RETRY["for"] * 7 / 8
            raise in_use(path)

        with mock.patch("shutil.rmtree", slow_refusal), self.assertRaises(PermissionError):
            files.remove_tree(os.path.join(self.folder, ".retired-1"))
        self.assertEqual(starts, [0, RETRY["for"]])

    def test_a_read_while_a_save_replaces_the_file_is_tried_again(self):
        """Windows holds a file a moment while another process's os.replace swaps it, and refuses to open it then."""
        path = self.write("config.json", '{"port": 7878}')
        with mock.patch.object(files, "open", refused(2, open), create=True) as opened:
            self.assertEqual(files.read_text(path), '{"port": 7878}')
        self.assertEqual((opened.calls, self.clock.slept), (3, [RETRY["every"]] * 2))

    def test_another_error_is_raised_at_once(self):
        with self.assertRaises(FileNotFoundError):
            files.replace(os.path.join(self.folder, "missing"), os.path.join(self.folder, "config.json"))
        self.assertEqual(self.clock.slept, [])

    def test_remove_tries_again(self):
        path = self.write("updates.json.incoming", "x")
        with mock.patch("os.remove", refused(1, os.remove)):
            files.remove(path)
        self.assertEqual((os.path.exists(path), self.clock.slept), (False, [RETRY["every"]]))

    def test_remove_tree_tries_again_and_finishes_what_the_first_try_left(self):
        tree = os.path.join(self.folder, ".retired-1")
        os.makedirs(os.path.join(tree, "old"))
        for name in ("names.json", "keys.json"):
            self.write(os.path.join(tree, "old", name), "{}")
        real_rmtree = shutil.rmtree

        def stopped_halfway(path):  # one file removed, then one a virus scanner holds
            if os.path.exists(os.path.join(path, "old", "names.json")):
                os.remove(os.path.join(path, "old", "names.json"))
                raise in_use(os.path.join(path, "old", "keys.json"))
            real_rmtree(path)

        with mock.patch("shutil.rmtree", stopped_halfway):
            files.remove_tree(tree)
        self.assertEqual((os.path.exists(tree), self.clock.slept), (False, [RETRY["every"]]))

    def test_removed_now_leaves_an_open_file_without_waiting(self):
        path = self.write("chunk.bin", "x")
        with mock.patch("os.remove", refused(1, os.remove)):
            self.assertFalse(files.removed_now(path))
        self.assertEqual((os.path.exists(path), self.clock.slept), (True, []))

    def test_removed_now_takes_another_remove(self):
        folder = os.path.join(self.folder, "2026-12-05")
        os.mkdir(folder)
        with mock.patch("os.rmdir", refused(1, os.rmdir)):
            self.assertFalse(files.removed_now(folder, os.rmdir))
        self.assertTrue(files.removed_now(folder, os.rmdir))


class SavingWhileReading(unittest.TestCase):
    """What Windows refused: config.json saved while another thread reads it, as a request reads the settings (with
    a pause after each read, READ_PAUSE_S). Here any system's own file calls run, on Windows the real refusal and
    files.py's tries; every save and read must succeed, and a read sees one whole save."""

    def test_settings_saved_again_and_again_while_another_thread_reads_them(self):
        home = tempfile.mkdtemp(prefix="agentcake-files-home-")
        self.addCleanup(shutil.rmtree, home, True)
        stop, reading, fresh, seen, failures = threading.Event(), threading.Event(), threading.Event(), set(), []

        def read_again_and_again():
            while not stop.is_set():
                try:
                    value = config.user_settings().get("judge_quiet_s")
                except Exception as error:  # noted for the test's assertion, which shows it
                    failures.append(error)
                    return
                finally:
                    reading.set()
                seen.add(value)
                if value == HALFWAY:
                    fresh.set()
                stop.wait(READ_PAUSE_S)

        with mock.patch.dict(os.environ, {"CAKE_HOME": home}):
            config.save_user(judge_quiet_s=0)
            reader = threading.Thread(target=read_again_and_again)
            reader.start()
            reading.wait()  # the saves start once the reader reads
            try:
                for value in range(SAVES):
                    config.save_user(judge_quiet_s=value)
                    if value == HALFWAY:  # reads and saves interleave: the reader reads this one before the rest
                        self.assertTrue(fresh.wait(READ_WAIT_S), failures or "no read saw the save just made")
            finally:
                stop.set()
                reader.join()
            self.assertEqual(config.user_settings()["judge_quiet_s"], SAVES - 1)
        self.assertEqual(failures, [])
        self.assertTrue(seen and seen <= set(range(SAVES)), seen)


if __name__ == "__main__":
    unittest.main()
