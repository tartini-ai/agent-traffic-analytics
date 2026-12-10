"""A write of the data folder that fails names its file: AgentCake writes, flushes and syncs its files, and the error
of a write, a flush or an fsync (No space left on device, an I/O error) names no file by itself, so that what a
command prints, or cake.log, would not say which file.

    python3 -I -m unittest discover -s tests -p test_write_errors.py -v      (from the AgentCake folder)

The disk is not filled here: os.fsync, json.dump or a file's write raises the error a full disk gives, with no file
named, as the system's own call does. Each place AgentCake writes a file of its data folder is tried: the replay chunks,
what a deletion overwrites (chunks, cake.log), the dead bytes the maintenance zeroes, the settings, the record and the
files of the lists update, the city database's download, records, places and text, the edge secret and cake.pid; and a
read of the settings that fails once the file is open. A secret that could not be written whole leaves no file behind,
so the next start makes one; owner.lock, whose process id a full disk refuses (a file size limit stands in), keeps
nothing back for its close to fail on. A file's name is printed as Python prints it (repr: a Windows path's
backslashes doubled).
"""
import base64
import datetime
import errno
import io
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
import geo_fixtures  # noqa: E402
from delete_fixtures import ROOT, Planted, run  # noqa: E402
from agentcake import (chunk_erase, config, delete, edge_secret, files, geoip_build, paths,  # noqa: E402
                       processes, replay_chunks, updates)
from agentcake.detect import lists_build  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402

NOW_MS = 1_765_000_000_000  # a time in December 2025: the hour's chunk file is named after it
BLOCK = 4096  # bytes chunk_erase reads at a time


def full_disk(*_args, **_kwargs):
    """What os.fsync, or a file's write, raises when the disk is full: no file named."""
    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


class FullDiskFile(io.StringIO):
    """A file opened to write whose writes fail as on a full disk."""

    def write(self, text):
        full_disk()


class FullDiskBytes(io.BytesIO):
    """A binary file opened to write whose writes fail as on a full disk."""

    def write(self, data):
        full_disk()


class FailingRead(io.StringIO):
    """A file opened that cannot be read (an I/O error names no file)."""

    def read(self, *args):
        raise OSError(errno.EIO, os.strerror(errno.EIO))


class Download(io.BytesIO):
    """The answer of the city database's address: the whole body."""

    headers = {}


class WriteErrors(unittest.TestCase):
    def setUp(self):
        self.home = cake_home.scratch(self.addCleanup, prefix="cake-write-errors-")

    def assert_names(self, path, work, *args):
        with self.assertRaises(OSError) as raised:
            work(*args)
        error = raised.exception
        self.assertEqual((error.errno, error.filename), (errno.ENOSPC, path))
        self.assertIn(repr(path), str(error))

    def write(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_a_replay_chunk_appended_to_its_hour_file(self):
        path = os.path.join(replay_chunks.replay_dir(), replay_chunks.file_for(NOW_MS))
        with mock.patch("os.fsync", full_disk):
            self.assert_names(path, replay_chunks.append_chunk, b"chunk", len(b"chunk"), NOW_MS)

    def test_chunks_a_deletion_overwrites_with_zeros(self):
        rel = replay_chunks.file_for(NOW_MS)
        path = self.write(os.path.join(replay_chunks.replay_dir(), rel), b"replay bytes")
        with mock.patch("os.fsync", full_disk):
            self.assert_names(path, delete._wipe, [(rel, 0, len(b"replay"))], SETTINGS)

    def test_cake_log_a_deletion_rewrites(self):
        path = self.write(paths.log_file(), b"serving\nchunk of abc123 failed\nend\n")
        with mock.patch("os.fsync", full_disk):
            self.assert_names(path, delete.scrub_log, path, ["abc123"])

    def test_dead_bytes_the_maintenance_zeroes(self):
        path = self.write(os.path.join(replay_chunks.replay_dir(), replay_chunks.file_for(NOW_MS)), b"dead bytes")
        with mock.patch("os.fsync", full_disk):
            self.assert_names(path, chunk_erase._zero_dead, path, [], [], BLOCK)

    def test_the_settings_saved(self):
        with mock.patch.object(config.json, "dump", full_disk):
            self.assert_names(paths.config_file() + ".tmp", config.save_cfg, {"port": 7979})

    def test_the_record_of_the_lists_update(self):
        with mock.patch.object(updates.json, "dump", full_disk):
            self.assert_names(updates._path("state_file") + ".incoming", updates._write_state, {"parts": {}})

    def test_a_file_of_the_lists_update(self):
        path = os.path.join(self.home, "lists", "names.json")
        os.makedirs(os.path.dirname(path))
        with mock.patch.object(lists_build.json, "dump", full_disk):
            self.assert_names(path, lists_build._dump, {"names": []}, path)

    def test_the_city_databases_text(self):
        path = os.path.join(self.home, "geo", "LICENSE.txt")
        with mock.patch.object(geoip_build, "open", lambda *_args, **_kwargs: FullDiskFile(), create=True):
            self.assert_names(path, geoip_build._write_text, path, "licence")

    def test_the_city_databases_download(self):
        path = os.path.join(self.home, "geo", "download.csv.gz")
        with mock.patch.object(geoip_build.downloads, "urlopen", lambda *_args, **_kwargs: Download(b"rows")), \
                mock.patch.object(geoip_build, "open", lambda *_args, **_kwargs: FullDiskBytes(), create=True):
            self.assert_names(path, geoip_build._copy, "https://geo.invalid/dbip.csv.gz", path, geoip_build.FETCH)

    def test_the_city_databases_records(self):
        folder = os.path.join(self.home, "geo")
        os.makedirs(folder)
        source = self.write(os.path.join(folder, geoip_build.FILES["download"]), geo_fixtures.csv_gz(geo_fixtures.ROWS))
        path = os.path.join(folder, geoip_build.FILES["ipv4"])  # the first row's family
        with mock.patch.object(geoip_build, "open", lambda *_args, **_kwargs: FullDiskBytes(), create=True), \
                self.assertRaises(geoip_build.BuildError) as raised:
            geoip_build.convert(source, folder, "2026-12", "https://geo.invalid/dbip.csv.gz",
                                datetime.datetime(2026, 12, 6, tzinfo=datetime.timezone.utc))
        error = raised.exception.__cause__
        self.assertEqual((error.errno, error.filename), (errno.ENOSPC, path))

    def test_the_city_databases_records_are_all_closed_when_a_close_fails(self):
        """A full disk refuses what is left in a buffer when its file is closed: the other files are closed all the
        same (on Windows an open file keeps its folder from being removed), and the first failure is raised."""
        folder = os.path.join(self.home, "geo")
        os.makedirs(folder)
        source = self.write(os.path.join(folder, geoip_build.FILES["download"]), geo_fixtures.csv_gz(geo_fixtures.ROWS))
        opened = []

        class FullAtFirstClose(io.BytesIO):
            def close(self):
                super().close()
                if self is opened[0]:
                    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

        def full_at_first_close(*_args, **_kwargs):
            opened.append(FullAtFirstClose())
            return opened[-1]
        with mock.patch.object(geoip_build, "open", full_at_first_close, create=True), \
                self.assertRaises(OSError) as raised:
            geoip_build.convert(source, folder, "2026-12", "https://geo.invalid/dbip.csv.gz",
                                datetime.datetime(2026, 12, 6, tzinfo=datetime.timezone.utc))
        self.assertEqual(raised.exception.errno, errno.ENOSPC)
        self.assertGreater(len(opened), 1)
        self.assertEqual([f.closed for f in opened], [True] * len(opened))

    def test_the_city_databases_places(self):
        path = os.path.join(self.home, "geo", geoip_build.FILES["places"])
        with mock.patch.object(geoip_build, "open", lambda *_args, **_kwargs: FullDiskBytes(), create=True):
            self.assert_names(path, geoip_build._write_places, {("NL", "Noord-Holland", "Amsterdam"): 1}, path)

    def test_the_edge_secret(self):
        with mock.patch("os.write", full_disk):
            self.assert_names(paths.secret_file(), edge_secret.create_secret)

    def test_a_secret_not_written_leaves_no_file_and_the_next_use_makes_one(self):
        with mock.patch("os.write", full_disk), self.assertRaises(OSError):
            edge_secret.create_secret()
        self.assertFalse(os.path.exists(paths.secret_file()))
        self.assertIsNotNone(edge_secret.ensure_secret())

    def test_a_secret_not_written_that_another_program_holds_a_moment_is_removed_all_the_same(self):
        """On Windows a virus scan may open the file just closed, and its removal is refused until it lets go."""
        remove, refusals = os.remove, []

        def held_once(path):
            if not refusals:
                refusals.append(path)
                raise PermissionError(errno.EACCES, "The process cannot access the file", path)
            remove(path)
        with mock.patch.object(files, "WINDOWS", True), mock.patch.object(files, "sleep"), \
                mock.patch("os.remove", held_once), mock.patch("os.write", full_disk), self.assertRaises(OSError):
            edge_secret.create_secret()
        self.assertEqual(refusals, [paths.secret_file()])
        self.assertFalse(os.path.exists(paths.secret_file()))
        self.assertIsNotNone(edge_secret.ensure_secret())

    def test_a_secret_written_in_parts_is_written_whole(self):
        write = os.write
        with mock.patch("os.write", lambda fd, data: write(fd, data[:1])):  # a byte a call: as short as a write goes
            edge_secret.create_secret()
        whole = base64.urlsafe_b64encode(bytes(edge_secret.sizes()["random_bytes"]["secret"])).rstrip(b"=")
        self.assertEqual(len(edge_secret.srv_secret() or ""), len(whole))

    def test_the_settings_read(self):
        path = self.write(paths.config_file(), b"{}")
        with mock.patch.object(files, "open", lambda *_args, **_kwargs: FailingRead(), create=True), \
                self.assertRaises(OSError) as raised:
            files.read_text(path)
        self.assertEqual((raised.exception.errno, raised.exception.filename), (errno.EIO, path))

    @unittest.skipIf(os.name == "nt", "a file size limit (RLIMIT_FSIZE, SIGXFSZ) stands in for a full disk on POSIX")
    def test_owner_lock_whose_process_id_a_full_disk_refuses(self):
        code = ("import resource, signal, sys; sys.path.insert(0, sys.argv[1]); from agentcake import locks\n"
                "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
                "resource.setrlimit(resource.RLIMIT_FSIZE, (locks.LOCKED_BYTES, resource.RLIM_INFINITY))\n"
                "with locks.owner():\n"
                "    print('held')\n")
        done = subprocess.run([sys.executable, "-I", "-B", "-c", code, ROOT], capture_output=True, text=True,
                              encoding="utf-8", env=dict(os.environ, CAKE_HOME=self.home))
        self.assertEqual((done.returncode, done.stdout.strip(), done.stderr), (0, "held", ""))

    def test_cake_pid_written_by_start(self):
        """start writes it with processes.write_pid, beside it first (start_pid_unwritten names it too)."""
        with mock.patch("os.fsync", full_disk):
            self.assert_names(paths.pid_file(), processes.write_pid, paths.pid_file(), 4242)


class DeleteSaysWhichFile(Planted):
    """What `agentcake delete` prints when a write of the deletion fails names the file, with what to do."""

    def test_a_full_disk_while_deleting_names_the_file(self):
        first = os.path.join(replay_chunks.replay_dir(), self.files[min(self.files)])  # the first chunk file zeroed
        with mock.patch("os.fsync", full_disk):
            code, out = run("--session", self.gone)
        self.assertEqual(code, 1, out)
        self.assertIn(f"{os.strerror(errno.ENOSPC)}: {first!r}", out)


if __name__ == "__main__":
    unittest.main()
