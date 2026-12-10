"""`agentcake doctor`: agentcake/doctor.py's replay storage line.

    python3 -I -m unittest discover -s tests -p test_doctor_storage.py -v      (from the cake folder)

A fresh data folder passes, and so does one not made yet whose nearest existing folder above can be written (doctor
before the first start), but not one below a file or a read-only folder, and the line says why. A write refused with
EPERM or EACCES in a folder whose permissions allow it is a sandbox's doing (Codex's sandbox once showed replay storage
as FAIL and the user was told to look into the storage): that line is a SKIP that says so and asks for doctor in the
user's own terminal, also under a real macOS sandbox (sandbox-exec, where it can run). New replays are lzma, and a
Python built without lzma still passes but says they go to zlib; lzma replays on such a Python fail, and the line says
what reads them. zstd chunks and stylesheets an older AgentCake stored fail on a Python without compression.zstd, and
`agentcake start` says the same, while on a Python with it the line passes and says how many are left for the night to
convert. A database it cannot read is said so, never taken for none left: a WARN. The Python a line sends the person to
reads every replay stored, and a line that says who reads the night's codec names only those who do.
"""
import contextlib
import errno
import io
import os
import platform
import sqlite3
import stat
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from agentcake import codecs, daemon, doctor, doctor_lines, paths, processes, store, streams  # noqa: E402
from agentcake import start_command, wording  # noqa: E402
from test_doctor import ScratchHome  # noqa: E402
from zstd_frames import needs_lzma, without_zstd, writing_zstd  # noqa: E402


BASE = 1794517500000


SANDBOX_EXEC = "/usr/bin/sandbox-exec"  # macOS's command-line sandbox, the mechanism under Codex's and Claude Code's


# A sandbox profile that allows everything but writing in one folder, as an AI tool's allows writing only in its own.
DENY_WRITING_IN = '(version 1)(allow default)(deny file-write* (subpath "{folder}"))'


class ReplayStorage(ScratchHome):
    def test_a_fresh_data_folder_passes(self):
        name, ok, info = doctor.replay_storage()
        self.assertEqual(name, "Replay storage")
        self.assertTrue(ok, info)
        self.assertIn(codecs.writer_codec(), info)

    def test_before_the_data_folder_exists_it_passes_when_it_can_be_made(self):
        # doctor before the first start, or after the data folder was deleted: start makes it in the folder above
        with mock.patch.dict(os.environ, {"CAKE_HOME": os.path.join(self.home, "not", "there")}):
            _, ok, info = doctor.replay_storage()
        self.assertTrue(ok, info)
        self.assertFalse(os.path.exists(os.path.join(self.home, "not")), "doctor makes no folder")

    def test_a_file_where_the_data_folder_would_go_fails(self):
        blocker = os.path.join(self.home, "file")
        open(blocker, "w", encoding="utf-8").close()
        with mock.patch.dict(os.environ, {"CAKE_HOME": os.path.join(blocker, "cake")}):
            _, ok, info = doctor.replay_storage()
        self.assertFalse(ok, info)

    @unittest.skipIf(os.name == "nt", "Windows keeps no write bit for a folder (os.chmod sets only the read-only flag, "
                                      "which does not stop folders being made in it): test_doctor_windows.py's "
                                      "ReplayStorage")
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root may write in any folder")
    def test_a_data_folder_that_cannot_be_made_fails(self):
        locked = os.path.join(self.home, "locked")
        os.mkdir(locked)
        os.chmod(locked, stat.S_IRUSR | stat.S_IXUSR)  # readable, not writable
        self.addCleanup(os.chmod, locked, stat.S_IRWXU)
        with mock.patch.dict(os.environ, {"CAKE_HOME": os.path.join(locked, "cake")}):
            _, ok, info = doctor.replay_storage()
        self.assertIs(ok, False, info)
        self.assertIn(wording.text("doctor_replays_not_writable", error=os.strerror(errno.EACCES)), info)

    def refused(self, error_number):
        """replay_storage() while every write in the data folder is refused with error_number."""
        refusal = OSError(error_number, os.strerror(error_number))
        with mock.patch.object(doctor, "write_refusal", return_value=refusal):
            return doctor.replay_storage()

    def test_a_write_a_sandbox_refuses_is_skipped_not_failed(self):
        # the folder's permissions allow writing (a fresh data folder), yet the write is refused: a sandbox's doing. On
        # Windows such a folder is in the user's own folder, as ~/.cake is, wherever TEMP is (tests.yml puts it on the
        # runner's other disk there)
        self.enterContext(mock.patch.dict(os.environ, {"USERPROFILE": self.home}))
        os.makedirs(os.path.join(self.home, "replays"))
        for error_number in (errno.EPERM, errno.EACCES):
            with self.subTest(error=errno.errorcode[error_number]):
                _, verdict, info = self.refused(error_number)
                self.assertEqual(verdict, doctor_lines.SKIP)
                self.assertEqual(info, wording.text(
                    "doctor_replays_blocked", folder=paths.tilde(os.path.join(self.home, "replays")),
                    error=os.strerror(error_number), launcher=paths.launcher()))

    def test_another_refused_write_fails_with_its_words(self):
        _, verdict, info = self.refused(errno.EROFS)
        self.assertIs(verdict, False)
        self.assertIn(wording.text("doctor_replays_not_writable", error=os.strerror(errno.EROFS)), info)

    @unittest.skipIf(os.name == "nt", "Windows has no mode bits: there a write refused in the user's own folder is a "
                                      "sandbox's (test_doctor_windows.py's ReplayStorage)")
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root may write in any folder")
    def test_a_refused_write_where_the_permissions_forbid_it_fails(self):
        replays = os.path.join(self.home, "replays")
        os.mkdir(replays, stat.S_IRUSR | stat.S_IXUSR)
        self.addCleanup(os.chmod, replays, stat.S_IRWXU)
        _, verdict, info = self.refused(errno.EACCES)
        self.assertIs(verdict, False, info)

    def test_under_a_real_sandbox_that_forbids_writing_the_line_is_a_skip(self):
        if not os.access(SANDBOX_EXEC, os.X_OK):
            self.skipTest("needs macOS's sandbox-exec")
        allowed = subprocess.run([SANDBOX_EXEC, "-p", "(version 1)(allow default)", sys.executable, "-c", ""],
                                 capture_output=True)
        if allowed.returncode:  # already inside a sandbox, which cannot start another
            self.skipTest("sandbox-exec cannot start a sandbox here")
        home = os.path.realpath(self.home)  # the profile matches real paths (/var is /private/var)
        os.makedirs(os.path.join(home, "replays"))
        profile = DENY_WRITING_IN.format(folder=home)
        main = os.path.join(HERE, "agentcake", "__main__.py")
        done = subprocess.run([SANDBOX_EXEC, "-p", profile, sys.executable, "-I", main, "doctor"],
                              env=dict(os.environ, CAKE_HOME=home), capture_output=True, text=True, encoding="utf-8")
        line = next(line for line in done.stdout.splitlines() if f"] {wording.text('doctor_replays')}: " in line)
        self.assertEqual(line, wording.text(
            "doctor_line", verdict=wording.text("doctor_skip"), check=wording.text("doctor_replays"),
            info=wording.text("doctor_replays_blocked", folder=paths.tilde(os.path.join(home, "replays")),
                              error=os.strerror(errno.EPERM), launcher=paths.launcher())))

    def test_without_lzma_it_passes_and_says_zlib(self):
        with mock.patch.object(codecs, "LZMA", None):
            _, ok, info = doctor.replay_storage()
        self.assertTrue(ok)
        self.assertIn(wording.text("doctor_replays_zlib", version=platform.python_version()), info)

    @needs_lzma
    def test_without_zstd_new_replays_are_lzma_and_it_passes(self):
        with without_zstd():
            _, ok, info = doctor.replay_storage()
        self.assertTrue(ok, info)
        self.assertIn("lzma", info)
        self.assertNotIn("zlib", info)

    def older_zstd(self):
        """A chunk and a stylesheet an AgentCake before 0.6.5 stored with zstd, and a chunk stored with the codec new
        replays get (lzma; zlib on a Python built without it)."""
        con = store.db()
        with writing_zstd():
            streams.append(con, "s1", "rrweb", [(BASE, '{"type":3}')], BASE)
            streams.seal(con, BASE, force=True)
            con.execute("INSERT INTO styles(hash, body, codec, raw_bytes, created_ms) "
                        "VALUES('ab', x'00', 'zstd', 1, ?)", (BASE,))
        streams.append(con, "s2", "rrweb", [(BASE, '{"type":3}')], BASE)
        streams.seal(con, BASE, force=True)
        con.commit()
        con.close()

    def unreadable_zstd(self):
        """What is said of older_zstd()'s zstd chunk and stylesheet on a Python without compression.zstd. On one built
        without lzma too, the words that name both codecs: the night's lzma could not be read there either (its other
        chunk is zlib there, so the counts stay those of the zstd ones)."""
        key = "doctor_replays_unreadable" if codecs.LZMA else "doctor_replays_unreadable_both"
        return wording.text(key, chunks=1, styles=1, version=platform.python_version())

    def test_zstd_chunks_and_stylesheets_on_a_python_without_zstd_fail(self):
        self.older_zstd()
        with without_zstd():
            _, ok, info = doctor.replay_storage()
        self.assertFalse(ok)
        self.assertIn(self.unreadable_zstd(), info)

    @needs_lzma
    def test_with_zstd_it_passes_and_says_how_many_are_left_for_the_night_to_convert(self):
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        self.older_zstd()
        _, ok, info = doctor.replay_storage()
        self.assertTrue(ok, info)
        self.assertIn(wording.text("doctor_replays_zstd_left", chunks=1, styles=1), info)

    def test_start_says_what_doctor_says_of_them_on_a_python_without_zstd(self):
        self.older_zstd()
        out = io.StringIO()
        with without_zstd(), contextlib.redirect_stdout(out), \
                mock.patch.object(processes, "start_detached", return_value=(mock.Mock(pid=4242), False)), \
                mock.patch.object(daemon, "running", side_effect=[None, {"ok": True, "pid": 4242}]):
            self.assertEqual(start_command.start(), 0)
        self.assertEqual(out.getvalue().splitlines()[1:], [self.unreadable_zstd()])

    def test_lzma_replays_on_a_python_built_without_lzma_fail_and_say_what_reads_them(self):
        """A data folder a Python with lzma wrote, moved to one built without it (a pyenv build without liblzma): its
        replays cannot be read there, whatever the version. The line says so, not that it is an older AgentCake's."""
        if codecs.LZMA is None:
            self.skipTest("this Python has no lzma module to store the replay with")
        con = store.db()
        streams.append(con, "s1", "rrweb", [(BASE, '{"type":3}')], BASE)
        streams.seal(con, BASE, force=True)
        con.execute("INSERT INTO styles(hash, body, codec, raw_bytes, created_ms) VALUES('cd', x'00', 'lzma', 1, ?)",
                    (BASE,))
        con.commit()
        con.close()
        with mock.patch.object(codecs, "LZMA", None):
            _, ok, info = doctor.replay_storage()
        self.assertFalse(ok)
        self.assertIn(wording.text("doctor_replays_no_lzma", chunks=1, styles=1, version=platform.python_version()),
                      info)

    @needs_lzma
    def test_on_a_python_without_zstd_or_lzma_it_says_both(self):
        """A Python built without libzstd and liblzma (pyenv on a computer without their headers), replays in both: a
        line about zstd alone would send it to a Python 3.14 built the same way, and only there tell of lzma."""
        self.older_zstd()
        with without_zstd(), mock.patch.object(codecs, "LZMA", None):
            _, ok, info = doctor.replay_storage()
        self.assertFalse(ok)
        self.assertIn(wording.text("doctor_replays_unreadable_both", chunks=2, styles=1,
                                   version=platform.python_version()), info)

    def test_a_database_it_cannot_read_is_said_not_taken_for_none_left(self):
        """cake.db locked by a long write, a read error, or one that cannot be opened at all: the count failed, which
        is no all-clear. The line says it could not check, and `agentcake start`, which asks the same after starting
        the server, goes on."""
        self.older_zstd()
        locked = mock.Mock()
        locked.execute.side_effect = sqlite3.OperationalError("database is locked")
        cases = (("locked", {"return_value": locked}),
                 ("not opened", {"side_effect": sqlite3.OperationalError("unable to open database file")}))
        for name, failing in cases:
            with self.subTest(name):
                with mock.patch("sqlite3.connect", **failing), without_zstd():
                    words, unreadable = doctor.unreadable_words()
                error = "database is locked" if name == "locked" else "unable to open database file"
                self.assertEqual((words, unreadable), (wording.text("doctor_replays_not_counted", error=error), None))


class WhatTheLineSays(ScratchHome):
    """The words for each kind of stored replay, with the counts doctor would find (doctor._kept_in) on a Python that
    reads the codecs given (codecs.readable)."""

    def line(self, readable, kept):
        """replay_storage() on a Python that reads readable, with kept ({codec: (chunks, stylesheets)}) stored."""
        def kept_in(wanted):
            return {codec: kept[codec] for codec in wanted if codec in kept}
        with mock.patch.object(codecs, "readable", lambda: readable), mock.patch.object(doctor, "_kept_in", kept_in):
            return doctor.replay_storage()

    def test_zstd_ones_on_a_python_without_zstd_need_one_with_zstd_and_lzma(self):
        """There the night converts them to lzma, which this Python reads. A Python 3.14 built without lzma would
        convert them to zlib, and could not read the lzma ones this Python stored meanwhile."""
        _, ok, info = self.line(("lzma", "zlib"), {"zstd": (1, 1)})
        self.assertIs(ok, False)
        self.assertIn("Run AgentCake on Python 3.14 or later with compression.zstd and lzma.", info)

    def test_lzma_ones_on_a_python_with_zstd_but_without_lzma_need_one_with_both_when_zstd_ones_are_kept_too(self):
        """A Python with lzma but without compression.zstd (3.11 to 3.13) would read the lzma ones and not the zstd
        ones."""
        _, ok, info = self.line(("zlib", "zstd"), {"zstd": (1, 1), "lzma": (2, 0)})
        self.assertIs(ok, False)
        self.assertIn("lzma (chunks: 2, stylesheets: 0)", info)
        self.assertIn("Run AgentCake on Python 3.14 or later with compression.zstd and lzma.", info)

    def test_zstd_ones_left_for_the_night_name_who_reads_the_codec_it_converts_them_to(self):
        for readable, says in ((("lzma", "zlib", "zstd"), "to lzma, so that Python 3.11 and later with lzma can read"),
                               (("zlib", "zstd"), "to zlib, so that Python 3.11 and later can read")):
            with self.subTest(readable=readable):
                _, ok, info = self.line(readable, {"zstd": (1, 1)})
                self.assertIs(ok, True)
                self.assertIn(f"AgentCake's nightly maintenance converts them {says} them.", info)

    def test_a_database_it_could_not_count_is_a_warning(self):
        """No count is no all-clear, and no failure either: a long write may hold cake.db for a moment."""
        def not_counted(wanted):
            raise sqlite3.OperationalError("database is locked")
        with mock.patch.object(doctor, "_kept_in", not_counted):
            _, verdict, info = doctor.replay_storage()
        self.assertEqual(verdict, doctor_lines.WARN)
        self.assertIn(wording.text("doctor_replays_not_counted", error="database is locked"), info)


if __name__ == "__main__":
    unittest.main()
