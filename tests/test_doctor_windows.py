"""`agentcake doctor` on Windows, run here with paths.windows() stood in (and Windows' errors as Python gives them).

    python3 -I -m unittest discover -s tests -p test_doctor_windows.py -v      (from the AgentCake folder)

Windows folders have access lists, not owner, group and mode bits, and os.access says any folder can be written: the
replay storage line makes a folder there and a file in it, as storing replays does (where only folders may be made, as
at the root of the system drive, that works), removes them, and goes on when it may not; a write refused in the user's
own folder, where the user can write unless something stops them, is a sandbox's doing (SKIP, saying so), and a link in
it that leads elsewhere is not that folder; elsewhere it fails with its words, and doctor never asks for the uid and
groups Windows does not have. A connection a sandbox forbids is said to be the sandbox's doing in the
shapes Python on Windows gives those errors, to AgentCake and to the website's page: EACCES (Python turns Windows'
WSAEACCES into it) and ENETUNREACH, whose number there is Windows' own, named WSAENETUNREACH. Windows takes about 2 s
to refuse a connection to a port nothing listens on, so doctor waits longer for it there. `agentcake` on PATH is
agentcake.exe, found by PATHEXT's endings without an execute bit, never in the current folder for an empty entry, and
the one this doctor was started with is this installation; paths are shown with the home folder as ~. The same lines
elsewhere: test_doctor.py and test_doctor_machine.py.
"""
import errno
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from agentcake import config, doctor, doctor_lines, doctor_live, doctor_machine, paths, wording  # noqa: E402
from cake_server import free_port  # noqa: E402

WINDOWS_NAMES = {10051: "WSAENETUNREACH"}  # ENETUNREACH's number on Windows, as Python's errno names it there
# A forbidden connection and an unreachable network, as Python on Windows raises them.
WINDOWS_REFUSALS = (PermissionError(errno.EACCES, "made-up words"), OSError(10051, "made-up words"))


def windows_errno_names():
    """errno.errorcode as Python on Windows has it: the real one there (nothing stood in), WINDOWS_NAMES added
    elsewhere."""
    return mock.patch.dict(errno.errorcode, {} if os.name == "nt" else WINDOWS_NAMES)


class ScratchHome(unittest.TestCase):
    """A scratch CAKE_HOME, and a $CAKE_PORT nothing listens on (doctor finds no running cake)."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        env.start()
        self.addCleanup(env.stop)


class ReplayStorage(ScratchHome):
    """replay_storage() with paths.windows() stood in, the scratch CAKE_HOME in the user's folder (USERPROFILE)."""

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(paths, "windows", return_value=True),
                      mock.patch.dict(os.environ, {"USERPROFILE": self.home}),
                      *(mock.patch.object(os, name, side_effect=AssertionError(f"Windows has no os.{name}"),
                                          create=True) for name in ("geteuid", "getegid", "getgroups"))):
            patch.start()
            self.addCleanup(patch.stop)
        os.makedirs(os.path.join(self.home, "replays"))

    def refused(self, error_number):
        """replay_storage() while os.access says yes, as on Windows, and making a folder fails with error_number."""
        refusal = OSError(error_number, os.strerror(error_number))
        with mock.patch("os.access", return_value=True), mock.patch("os.mkdir", side_effect=refusal) as made:
            line = doctor.replay_storage()
        self.assertEqual(made.call_count, 1)  # no other names tried, as tempfile on Windows does, hiding the refusal
        return line

    def test_a_folder_os_access_calls_writable_is_still_tried(self):
        _, verdict, _ = self.refused(errno.EROFS)
        self.assertIs(verdict, False)

    def test_a_write_refused_in_the_users_folder_is_skipped_not_failed(self):
        _, verdict, info = self.refused(errno.EACCES)
        self.assertEqual(verdict, doctor_lines.SKIP)
        replays = paths.tilde(os.path.join(self.home, "replays"))
        self.assertEqual(info, wording.text("doctor_replays_blocked", folder=replays, error=os.strerror(errno.EACCES),
                                            launcher=paths.launcher()))
        self.assertIn("in the user's own folder", info)
        self.assertNotIn("permissions", info)  # Windows has access lists, which doctor does not read

    def test_a_write_refused_outside_the_users_folder_fails_with_its_words(self):
        with mock.patch.dict(os.environ, {"USERPROFILE": os.path.join(self.home, "someone else")}):
            _, verdict, info = self.refused(errno.EACCES)
        self.assertIs(verdict, False)
        self.assertIn(wording.text("doctor_replays_not_writable", error=os.strerror(errno.EACCES)), info)

    def test_a_link_in_the_users_folder_that_leads_elsewhere_is_not_the_users_folder(self):
        elsewhere = tempfile.mkdtemp(prefix="cake-test-elsewhere-")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        replays = os.path.join(self.home, "replays")
        os.rmdir(replays)
        try:
            os.symlink(elsewhere, replays, target_is_directory=True)
        except OSError:  # on Windows only an administrator, or developer mode, may make one
            self.skipTest("this account may not make links")
        _, verdict, _ = self.refused(errno.EACCES)
        self.assertIs(verdict, False)

    def test_a_folder_that_can_be_written_passes_and_keeps_nothing_of_the_check(self):
        _, ok, info = doctor.replay_storage()
        self.assertIs(ok, True, info)
        self.assertEqual(os.listdir(os.path.join(self.home, "replays")), [])

    def test_where_folders_may_be_made_and_files_may_not_as_at_the_root_of_the_system_drive_it_passes(self):
        """Replays are stored in folders made there (one for each day), where the files may be made."""
        replays, real_open = os.path.join(self.home, "replays"), os.open

        def no_file_right_in_replays(path, *args, **kwargs):
            if os.path.dirname(path) == replays:
                raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)
            return real_open(path, *args, **kwargs)

        with mock.patch("os.open", side_effect=no_file_right_in_replays):
            _, ok, info = doctor.replay_storage()
        self.assertIs(ok, True, info)
        self.assertEqual(os.listdir(replays), [])

    def test_a_file_refused_in_the_folder_it_made_fails_and_the_folder_goes(self):
        """Storing writes files in the folders it makes, so the file is tried there too."""
        replays, real_open = os.path.join(self.home, "replays"), os.open

        def no_file_in_a_new_folder(path, *args, **kwargs):
            if os.path.dirname(os.path.dirname(path)) == replays:
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), path)
            return real_open(path, *args, **kwargs)

        with mock.patch("os.open", side_effect=no_file_in_a_new_folder):
            _, ok, info = doctor.replay_storage()
        self.assertIs(ok, False, info)
        self.assertIn(wording.text("doctor_replays_not_writable", error=os.strerror(errno.ENOSPC)), info)
        self.assertEqual(os.listdir(replays), [])

    def test_what_the_check_did_not_make_it_leaves_alone(self):
        replays = os.path.join(self.home, "replays")
        taken = os.path.join(replays, doctor.PROBE_PREFIX + uuid.UUID(int=0).hex)
        os.mkdir(taken)
        open(os.path.join(taken, doctor.PROBE_FILE), "wb").close()
        with mock.patch("uuid.uuid4", return_value=uuid.UUID(int=0)):
            self.assertIsInstance(doctor.write_refusal(replays), FileExistsError)
        self.assertTrue(os.path.isfile(os.path.join(taken, doctor.PROBE_FILE)))

    def test_a_check_that_may_not_be_removed_is_left_and_the_line_passes(self):
        """An access list may let files in and not out: the storage works, and doctor goes on."""
        refusal = PermissionError(errno.EACCES, os.strerror(errno.EACCES))
        with mock.patch("os.remove", side_effect=refusal), mock.patch("os.rmdir", side_effect=refusal):
            _, ok, info = doctor.replay_storage()
        self.assertIs(ok, True, info)


class Reach(ScratchHome):
    def test_a_sandbox_is_told_by_the_errors_python_on_windows_gives(self):
        """A socket error on Windows comes with Windows' number (WSAGetLastError), which Python keeps as errno, except
        for a few it turns into the C library's: WSAEACCES (10013) is EACCES (13)."""
        for refusal in WINDOWS_REFUSALS:
            with self.subTest(errno=refusal.errno), windows_errno_names(), \
                    mock.patch("socket.create_connection", side_effect=refusal):
                self.assertEqual(doctor.reach(config.load_cfg()).problem, doctor.BLOCKED)

    def test_no_route_to_the_websites_page_is_told_apart_from_a_refusal(self):
        """WSAENETUNREACH (10051) is no route to the website; WSAEACCES, which Python gives as EACCES, a refusal. Each
        says the error in its own words."""
        for refusal, entry in zip(WINDOWS_REFUSALS, ("doctor_live_blocked", "doctor_live_no_route")):
            with self.subTest(errno=refusal.errno), windows_errno_names():
                said = doctor_live.why_not_opened(urllib.error.URLError(refusal), "https://example.com/")
                self.assertEqual(said, wording.text(entry, error=refusal.strerror))

    def test_the_connection_waits_long_enough_for_windows_to_refuse_it(self):
        """Windows tries a refused connection again for about 2 s, as long as health_timeout_s: waiting http_timeout_s
        there, doctor hears the refusal and says "not running", not "timed out". macOS and Linux refuse at once."""
        c = config.load_cfg()
        refusal = ConnectionRefusedError(errno.ECONNREFUSED, "refused")
        for on_windows, wait in ((True, c["http_timeout_s"]), (False, c["health_timeout_s"])):
            with self.subTest(windows=on_windows), mock.patch.object(paths, "windows", return_value=on_windows), \
                    mock.patch("socket.create_connection", side_effect=refusal) as connect:
                self.assertEqual(doctor.reach(c).problem, doctor.REFUSED)
            self.assertEqual(connect.call_args.kwargs["timeout"], wait)
        self.assertGreater(c["http_timeout_s"], c["health_timeout_s"])


class OnPath(unittest.TestCase):
    """`agentcake` on PATH on Windows (paths.windows() stood in): a command is a file whose name ends in one of
    PATHEXT's endings, agentcake.exe as pip and uv install it, and Windows has no execute bit to check."""

    def setUp(self):
        self.folders = [tempfile.mkdtemp(prefix="cake-test-path-") for _ in range(2)]
        for folder in self.folders:
            self.addCleanup(shutil.rmtree, folder, True)
        for patch in (mock.patch.object(paths, "windows", return_value=True),
                      mock.patch.dict(os.environ, {"PATHEXT": ".COM;.EXE;.BAT;.CMD"})):
            patch.start()
            self.addCleanup(patch.stop)

    def file_in(self, folder, name):
        path = os.path.join(folder, name)
        open(path, "wb").close()  # no execute bit, as on Windows
        return path

    def check(self, ours=None):
        return doctor_machine.path_check(path=os.pathsep.join(self.folders), ours=ours)

    def test_the_exe_is_found_by_its_pathext_ending(self):
        mine = self.file_in(self.folders[1], "agentcake.exe")
        _, ok, info = self.check(ours=[mine])
        self.assertIs(ok, True)
        self.assertIn(paths.tilde(mine), info)  # Windows keeps its temporary files in the user's folder

    def test_a_file_without_such_an_ending_is_no_command(self):
        self.file_in(self.folders[0], "agentcake")  # bin/agentcake, an sh script Windows does not run
        _, ok, info = self.check(ours=[])
        self.assertIs(ok, True)
        self.assertIn(wording.text("doctor_path_none", launcher=paths.launcher()), info)

    def test_another_one_first_warns_and_names_it(self):
        other, mine = self.file_in(self.folders[0], "agentcake.cmd"), self.file_in(self.folders[1], "agentcake.exe")
        _, verdict, info = self.check(ours=[mine])
        self.assertEqual(verdict, doctor_lines.WARN)
        self.assertIn(paths.tilde(other), info)

    def test_an_empty_entry_is_not_the_current_folder(self):
        self.file_in(self.folders[0], "agentcake.exe")
        previous = os.getcwd()
        os.chdir(self.folders[0])
        self.addCleanup(os.chdir, previous)
        self.assertEqual(doctor_machine.commands_on_path("agentcake", os.pathsep + self.folders[1]), [])

    def test_the_exe_this_doctor_was_started_with_is_this_installation(self):
        mine = self.file_in(self.folders[0], "agentcake.exe")
        with mock.patch.object(sys, "argv", [mine[:-len(".exe")], "doctor"]):
            _, ok, info = self.check()
        self.assertIs(ok, True, info)
        self.assertIn(wording.text("doctor_path_this", path=paths.tilde(mine)), info)


if __name__ == "__main__":
    unittest.main()
