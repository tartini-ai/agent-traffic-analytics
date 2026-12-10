"""paths.sqlite_uri(): the URI every reader of a SQLite database in agentcake/ opens it by.

    python3 -I -m unittest discover -s tests -p test_database_uri.py -v      (from the AgentCake folder)

A read-only open goes through a URI (file:<path>?mode=ro), in which #, ? and % mean something else unless the path is
quoted. SQLite takes no server in a URI's authority (what comes after file:// up to the next /): it refuses one with
"invalid uri authority". Newer Pythons (3.14, and 3.12.16) write a Windows network path, \\\\fileserver\\share\\cake.db,
as //fileserver/share/cake.db, so "file:" in front of it named the server there; older ones wrote
////fileserver/share/cake.db, an empty authority and the server in the path, which SQLite opens. sqlite_uri() gives
that form for each way of writing the path: Windows' extended forms (\\\\?\\UNC\\..., \\\\?\\C:\\..., and the same with
\\\\.\\) are told apart before the conversion, which Python 3.11's converter got wrong for \\\\?\\UNC\\ (a path rooted on
the current drive). A path no URI names (a volume by its GUID, a device) is refused, never another file opened. On
macOS and Linux a name is quoted by its bytes (Path.as_uri's way): a name need not be UTF-8, which 3.11's converter
refused.

On macOS and Linux a path that starts with two slashes is the path with one, so a data folder written that way shows
each reader of cake.db opening it (doctor's count of zstd chunks, doctor's arrivals of a session, the log import's
report) where "file:" in front of it would not. Every sqlite3.connect(..., uri=True) in agentcake/ takes its URI from
sqlite_uri(), read out of the code with ast.
"""
import ast
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.parse
import urllib.request
import warnings
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from agentcake import doctor, doctor_selfcheck, log_report, paths  # noqa: E402

NETWORK_PATH = "//fileserver/share/Q%231/cake.db"  # \\fileserver\share\Q#1\cake.db as newer Pythons write it
OLDER_NETWORK_PATH = "////fileserver/share/Q%231/cake.db"  # as older ones write it, which SQLite opens
NETWORK_FORMS = (r"\\fileserver\share\Q#1\cake.db", r"\\?\UNC\fileserver\share\Q#1\cake.db",
                 r"\\?\unc\fileserver\share\Q#1\cake.db", r"\\.\UNC\fileserver\share\Q#1\cake.db",
                 "//fileserver/share/Q#1/cake.db", "//?/UNC/fileserver/share/Q#1/cake.db")
DRIVE_FORMS = (r"C:\Users\ana\cake.db", r"\\?\C:\Users\ana\cake.db", r"\\.\C:\Users\ana\cake.db",
               "C:/Users/ana/cake.db")
NO_URI = (r"\\?\Volume{0f9a2f4e-6c1b-4d2a-9b3e-5a7c8d9e0f12}\cake\cake.db",
          r"\\?\GLOBALROOT\Device\HarddiskVolume2\cake.db", r"\\.\PhysicalDrive0")
EXTENDED = ("\\\\?\\", "\\\\.\\", "//?/", "//./")  # \\?\ and \\.\, with either separator


def windows_converter():
    """The Windows pathname2url of the Python that runs the tests (nturl2path, which 3.14 deprecates); None without
    one."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        try:
            import nturl2path
        except ImportError:
            return None
    return nturl2path.pathname2url


def on_windows(converter):
    """sqlite_uri as on Windows, with converter as urllib's pathname2url."""
    return mock.patch.multiple(paths, windows=lambda: True), mock.patch.object(urllib.request, "pathname2url", converter)


class TheUri(unittest.TestCase):
    def windows_uri(self, path, converter, query="mode=ro"):
        system, written = on_windows(converter)
        with system, written:
            return paths.sqlite_uri(path, query)

    def test_a_windows_network_path_keeps_its_server_in_the_path(self):
        uri = self.windows_uri(r"\\fileserver\share\Q#1\cake.db", lambda path: NETWORK_PATH)
        self.assertEqual(uri, "file:" + OLDER_NETWORK_PATH + "?mode=ro")
        with self.assertRaises(sqlite3.OperationalError) as written_by_newer:
            sqlite3.connect("file:" + NETWORK_PATH + "?mode=ro", uri=True)
        self.assertIn("authority", str(written_by_newer.exception))
        with self.assertRaises(sqlite3.OperationalError) as opened:  # no such server here: the path is not found
            sqlite3.connect(uri, uri=True)
        self.assertNotIn("authority", str(opened.exception))

    def test_other_windows_paths_are_as_pathname2url_writes_them(self):
        for written in (OLDER_NETWORK_PATH, "///C:/Users/ana/.cake/cake.db"):
            with self.subTest(written):
                self.assertEqual(self.windows_uri(r"C:\cake.db", lambda path: written, "mode=ro&immutable=1"),
                                 f"file:{written}?mode=ro&immutable=1")

    def test_each_way_of_writing_a_windows_path_gives_one_uri(self):
        converter = windows_converter()
        if converter is None:
            self.skipTest("this Python has no Windows pathname2url")
        for forms, uri in ((NETWORK_FORMS, "file:" + OLDER_NETWORK_PATH + "?mode=ro"),
                           (DRIVE_FORMS, "file:///C:/Users/ana/cake.db?mode=ro")):
            for path in forms:
                with self.subTest(path):
                    self.assertEqual(self.windows_uri(path, converter), uri)

    def test_the_converter_never_gets_an_extended_form(self):
        """Each Python reads them its own way: 3.11's took \\\\?\\UNC\\server\\share for a path rooted on the drive."""
        given = []
        for path in NETWORK_FORMS + DRIVE_FORMS:
            self.windows_uri(path, lambda written: given.append(written) or "///C:/cake.db")
        self.assertEqual([path for path in given if path.startswith(EXTENDED)], [])

    def test_a_windows_path_no_uri_names_is_refused(self):
        for path in NO_URI:
            with self.subTest(path), self.assertRaises(ValueError):
                self.windows_uri(path, windows_converter() or urllib.parse.quote)

    @unittest.skipIf(os.name == "nt", "file names on Windows are text")
    def test_on_macos_and_linux_a_name_is_quoted_by_its_bytes(self):
        name = os.fsdecode(b"/data/caf\xe9/Q#1 50%/cake.db")  # a name that is no UTF-8
        with mock.patch.object(paths, "windows", lambda: False), \
                mock.patch.object(urllib.request, "pathname2url", urllib.parse.quote):  # as Python 3.11 has it
            self.assertEqual(paths.sqlite_uri(name, "mode=ro"), "file:/data/caf%E9/Q%231%2050%25/cake.db?mode=ro")
            self.assertEqual(paths.sqlite_uri("//data/cake.db", "mode=ro"), "file:////data/cake.db?mode=ro")


@unittest.skipIf(os.name == "nt", "a path with two slashes in front is the same path on macOS and Linux only")
class TheReadersOfCakeDb(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        # the data folder with two slashes in front, the same folder: written as a URI after "file:" as it is, its
        # first folder would be a server
        patched = mock.patch.dict(os.environ, {"CAKE_HOME": "//" + self.home.lstrip("/")})
        patched.start()
        self.addCleanup(patched.stop)
        self.assertTrue(paths.db_file().startswith("//"))
        con = sqlite3.connect(paths.db_file())
        with con:
            con.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
            con.execute("INSERT INTO settings VALUES (?, ?)", (log_report.SETTING, json.dumps({"lines": 7})))
            con.execute("CREATE TABLE chunks (codec TEXT)")
            con.execute("INSERT INTO chunks VALUES ('zstd')")
            con.execute("CREATE TABLE styles (codec TEXT)")
            con.execute("CREATE TABLE requests (session_id TEXT, facts TEXT)")
            con.execute("INSERT INTO requests VALUES ('s1', ?)", (json.dumps({"origin": "site"}),))
        con.close()

    def test_each_opens_it(self):
        self.assertEqual(log_report.stored_report(), {"lines": 7})
        self.assertEqual(doctor._kept_in(["zstd"]), {"zstd": (1, 0)})
        self.assertEqual(doctor_selfcheck.arrivals("s1"), [{"origin": "site"}])


class EveryUriInThePackage(unittest.TestCase):
    def test_comes_from_sqlite_uri(self):
        """Each sqlite3.connect(<first argument>, uri=True) under agentcake/ passes a call of sqlite_uri()."""
        by_hand = []
        for folder, _, names in os.walk(os.path.join(ROOT, "agentcake")):
            for name in sorted(n for n in names if n.endswith(".py")):
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as f:
                    tree = ast.parse(f.read(), path)
                for node in ast.walk(tree):
                    if not (isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "connect"
                            and any(k.arg == "uri" for k in node.keywords)):
                        continue
                    first = node.args[0] if node.args else None
                    made = isinstance(first, ast.Call) and getattr(first.func, "attr", getattr(first.func, "id", ""))
                    if made != "sqlite_uri":
                        by_hand.append(f"{os.path.relpath(path, ROOT)}:{node.lineno}")
        self.assertEqual(by_hand, [])


if __name__ == "__main__":
    unittest.main()
