"""tools/releasing/pyz.py and pyz_main.py: `python3 agentcake.pyz <command>` unpacks the package once
into <CAKE_HOME>/pyz/<version>-<hash>/, runs it from there in the same process with sys.argv[0] the .pyz's full path
(paths.launcher reads it), and the real package answers --version, and on an older Python says which it needs. Runs
that unpack at the same moment, and on Windows a virus scanner holding what was just unpacked, still end with one whole
copy that every run uses.

    python3 -I -m unittest discover -s tests -v      (from the repository root)
"""
import ast
import json
import os
import shutil
import stat
import subprocess
import sys
import unittest
import zipfile
from unittest import mock

import release_platforms  # noqa: F401  (on Windows it skips this module: no release is built there)
from release_trees import ROOT, VERSION, make_tree, scratch, settings
from windows_fixtures import in_use, refused

import agentcake  # noqa: E402  (release_trees puts the repository on sys.path)
from agentcake import paths  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from agentcake.wording import text  # noqa: E402
from tools.releasing import pyz, pyz_main
from tools.releasing.project import Project

EPOCH = 1794528000  # 2026-11-12 00:00:00 UTC, a made-up commit time
OLDEST_GRAMMAR = (3, 6)  # the oldest grammar ast can check; the bootstrap must parse on every Python 3 near it
REPORTING_MAIN = '''import json, os, sys
import agentcake
if sys.argv[1:] == ["fail"]:
    sys.exit(3)
print(json.dumps({"argv": sys.argv, "package": os.path.dirname(os.path.abspath(agentcake.__file__)),
                  "name": __name__}))
'''
RENAME = os.rename  # the system's own, for stand-ins that call it while os.rename is patched
# home() as the real agentcake.paths has it, and make_home() as the real one has it on Windows: for its owner only
PATHS = """import os


def home():
    return os.path.abspath(os.path.expanduser(os.environ.get("CAKE_HOME") or "~/.cake"))


def make_home():
    os.makedirs(home(), mode=0o700, exist_ok=True)
"""


def bootstrap_source():
    with open(os.path.join(ROOT, "tools", "releasing", "pyz_main.py"), encoding="utf-8") as f:
        return f.read()


def made_up_tree(test, extra=None):
    """A package whose __main__ prints where it runs from (agentcake.paths.home() as the real one has it)."""
    files = {"agentcake/__main__.py": REPORTING_MAIN, "agentcake/paths.py": PATHS,
             "tools/releasing/pyz_main.py": bootstrap_source()}
    return make_tree(test, {**files, **(extra or {})})


def run(path, *args, home, python=sys.executable, flags=()):
    """The run, its output read as UTF-8: AgentCake writes it so on Windows too, whatever the code page."""
    return subprocess.run([python, *flags, path, *args], capture_output=True, encoding="utf-8",
                          env=dict(os.environ, CAKE_HOME=home), cwd=os.path.dirname(path))


class Bootstrap(unittest.TestCase):
    def setUp(self):
        self.tree = made_up_tree(self)
        self.path = pyz.build(Project(self.tree, settings()), scratch(self), EPOCH, settings())
        self.home = os.path.join(scratch(self), "cake home")
        self.unpack_root = os.path.join(self.home, settings()["pyz"]["unpack_folder"])

    def report(self, *args, flags=()):
        out = run(self.path, *args, home=self.home, flags=flags)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_the_file_is_executable_and_starts_with_the_shebang(self):
        self.assertTrue(os.access(self.path, os.X_OK))
        with open(self.path, "rb") as f:
            self.assertEqual(f.readline(), (settings()["pyz"]["shebang"] + "\n").encode())

    def test_the_package_runs_from_the_unpacked_folder_with_argv0_the_pyz(self):
        report = self.report("status", "--json")
        (build,) = os.listdir(self.unpack_root)
        self.assertTrue(build.startswith(f"{VERSION}-"))
        self.assertEqual(report["package"], os.path.join(self.unpack_root, build, "agentcake"))
        self.assertEqual(report["argv"], [os.path.abspath(self.path), "status", "--json"])
        self.assertEqual(report["name"], "__main__")

    @unittest.skipIf(os.name == "nt", "Windows has no mode bits: os.stat gives every folder 0o777")
    def test_the_data_folder_is_made_by_paths_make_home(self):
        """agentcake.paths.make_home() makes it, for its owner only on Windows: the unpacked copy needs it first."""
        self.report()
        self.assertEqual(stat.S_IMODE(os.stat(self.home).st_mode), 0o700)

    def test_a_second_run_uses_the_same_folder_without_unpacking_again(self):
        self.report()
        (build,) = os.listdir(self.unpack_root)
        stamp = os.stat(os.path.join(self.unpack_root, build, "agentcake", "cli.py")).st_mtime_ns
        self.report()
        self.assertEqual(os.listdir(self.unpack_root), [build])
        self.assertEqual(os.stat(os.path.join(self.unpack_root, build, "agentcake", "cli.py")).st_mtime_ns, stamp)

    def test_isolated_mode_runs_it_too(self):
        self.assertEqual(self.report(flags=("-I",))["name"], "__main__")

    def test_the_exit_status_is_the_commands(self):
        self.assertEqual(run(self.path, "fail", home=self.home).returncode, 3)

    def test_other_contents_unpack_into_another_folder(self):
        self.report()
        other_tree = made_up_tree(self, {"agentcake/extra.py": "EXTRA = 1\n"})
        other = pyz.build(Project(other_tree, settings()), scratch(self), EPOCH, settings())
        self.assertEqual(run(other, home=self.home).returncode, 0)
        self.assertEqual(len(os.listdir(self.unpack_root)), 2)

    def test_the_same_tree_gives_the_same_bytes(self):
        again = pyz.build(Project(self.tree, settings()), scratch(self), EPOCH, settings())
        with open(self.path, "rb") as one, open(again, "rb") as two:
            self.assertEqual(one.read(), two.read())

    def test_the_bootstrap_parses_with_an_old_python_grammar(self):
        ast.parse(bootstrap_source(), feature_version=OLDEST_GRAMMAR)


class UnpackRaces(unittest.TestCase):
    """pyz_main.unpacked() as the .pyz runs it, with its values filled in as tools/releasing/pyz.py fills them. A test of
    a race checks that the other run did get there first (self.raced): code that went around the call the race comes
    at would leave no race to test."""

    def setUp(self):
        self.home = scratch(self)
        self.archive = os.path.join(scratch(self), "agentcake.pyz")
        with zipfile.ZipFile(self.archive, "w") as zipped:
            zipped.writestr("agentcake/__init__.py", "")
            zipped.writestr("agentcake/cli.py", "")
        self.parent = os.path.join(self.home, settings()["pyz"]["unpack_folder"])
        self.target = os.path.join(self.parent, f"{VERSION}-abc")
        self.waits, self.raced = [], []
        for patch in (mock.patch.dict(os.environ, {"CAKE_HOME": self.home}),
                      mock.patch.multiple(pyz_main, BUILD=os.path.basename(self.target),
                                          UNPACK_FOLDER=settings()["pyz"]["unpack_folder"],
                                          BUSY_RETRY=settings()["pyz"]["busy_retry_s"], sleep=self.waits.append)):
            patch.start()
            self.addCleanup(patch.stop)

    def unpack(self):
        self.assertEqual(pyz_main.unpacked(self.archive), self.target)
        self.assertEqual(sorted(os.listdir(os.path.join(self.target, "agentcake"))), ["__init__.py", "cli.py"])

    def another_run_first(self, makedirs):
        """os.makedirs, but another first run has just made the unpack folder when this one makes it: only then, not
        when the data folder above it is made first (paths.make_home), which would leave no race to the unpack folder.
        self.raced notes each time it did."""
        def call(path, *args, **kwargs):
            if os.path.abspath(path) == os.path.abspath(self.parent) and not os.path.isdir(self.parent):
                os.mkdir(self.parent)
                self.raced.append(path)
            return makedirs(path, *args, **kwargs)

        return call

    def another_runs_copy(self):
        """The folders of another run's whole copy of the build, and its files, made when the rename is tried; self.raced
        notes each time they were."""
        package = os.path.join(self.target, "agentcake")

        def rename(source, target):
            if not os.path.isdir(package):
                for folder in (self.target, package):
                    os.mkdir(folder)
                for name in ("__init__.py", "cli.py"):
                    open(os.path.join(package, name), "wb").close()
                self.raced.append(target)
            return RENAME(source, target)

        return rename

    def test_the_same_tries_and_waits_as_the_package_for_a_busy_file(self):
        self.assertEqual(settings()["pyz"]["busy_retry_s"], load("data/files.json")["busy_retry_s"])

    def test_a_first_run_unpacks_into_a_folder_of_its_own(self):
        self.unpack()
        self.assertEqual(os.listdir(self.parent), [os.path.basename(self.target)])

    def test_two_first_runs_that_both_make_the_unpack_folder_both_run(self):
        with mock.patch("os.makedirs", self.another_run_first(os.makedirs)):
            self.unpack()
        self.assertEqual(self.raced, [self.parent], "the other run made the unpack folder first")
        self.assertEqual(os.listdir(self.parent), [os.path.basename(self.target)])

    def test_a_run_that_another_one_beat_uses_that_copy_and_removes_its_own(self):
        with mock.patch("os.rename", self.another_runs_copy()):
            self.unpack()
        self.assertEqual(self.raced, [self.target], "the other run's copy came first")
        self.assertEqual(os.listdir(self.parent), [os.path.basename(self.target)])

    def test_on_windows_a_rename_refused_for_a_moment_is_tried_again(self):
        with mock.patch.object(pyz_main, "WINDOWS", True), mock.patch("os.rename", refused(2, os.rename)):
            self.unpack()
        self.assertEqual(self.waits, [settings()["pyz"]["busy_retry_s"]["every"]] * 2)
        self.assertEqual(os.listdir(self.parent), [os.path.basename(self.target)])

    def test_on_windows_a_rename_refused_for_too_long_is_raised(self):
        clock = iter(range(sys.maxsize))  # a second passes at every look
        with mock.patch.object(pyz_main, "WINDOWS", True), mock.patch.object(pyz_main, "monotonic", clock.__next__), \
                mock.patch("os.rename", refused(sys.maxsize, os.rename)):
            with self.assertRaises(PermissionError):
                pyz_main.unpacked(self.archive)
        self.assertEqual(os.listdir(self.parent), [], "this run's own copy is removed")

    def test_on_windows_the_last_try_comes_when_the_time_is_up(self):
        retry, now, starts = settings()["pyz"]["busy_retry_s"], [0], []

        def slow_refusal(source, target):  # a try that itself takes most of the time
            starts.append(now[0])
            now[0] += retry["for"] * 7 / 8
            raise in_use(source)

        def sleep(seconds):
            now[0] += seconds

        with mock.patch.multiple(pyz_main, WINDOWS=True, monotonic=lambda: now[0], sleep=sleep), \
                mock.patch("os.rename", slow_refusal), self.assertRaises(PermissionError):
            pyz_main.unpacked(self.archive)
        self.assertEqual(starts, [0, retry["for"]])

    def test_elsewhere_a_refused_rename_is_raised_at_once(self):
        with mock.patch.object(pyz_main, "WINDOWS", False), mock.patch("os.rename", refused(1, os.rename)):
            with self.assertRaises(PermissionError):
                pyz_main.unpacked(self.archive)
        self.assertEqual(self.waits, [])

    def test_on_windows_a_copy_of_its_own_it_cannot_remove_yet_does_not_stop_the_run(self):
        """It lost the race, and a virus scanner still reads a file of its own copy: that copy stays behind."""
        with mock.patch.object(pyz_main, "WINDOWS", True), mock.patch("os.rename", self.another_runs_copy()), \
                mock.patch("os.unlink", refused(sys.maxsize, os.unlink)):
            self.unpack()
        self.assertEqual(self.raced, [self.target], "the other run's copy came first")


class Licence(unittest.TestCase):
    """The .pyz carries the project's license files at its top, as the wheel (.dist-info/licenses/) and the release
    folder do; they are not unpacked, and they do not change the folder the package is unpacked into."""

    def build(self, files=None):
        return pyz.build(Project(made_up_tree(self, files), settings()), scratch(self), EPOCH, settings())

    def test_the_license_files_are_at_the_top_of_the_zip(self):
        path = self.build({"LICENSE": "made-up licence text\n", "NOTICE": "made-up notice\n"})
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            self.assertEqual(archive.read("LICENSE"), b"made-up licence text\n")
        self.assertEqual(names[:3], [pyz.MAIN, "LICENSE", "NOTICE"])

    def test_they_are_not_unpacked_and_leave_the_unpack_folder_as_it_was(self):
        home = os.path.join(scratch(self), "cake home")
        for path in (self.build(), self.build({"LICENSE": "made-up licence text\n"})):
            self.assertEqual(run(path, home=home).returncode, 0)
        folder, = os.listdir(os.path.join(home, settings()["pyz"]["unpack_folder"]))
        self.assertEqual(os.listdir(os.path.join(home, settings()["pyz"]["unpack_folder"], folder)), ["agentcake"])


class RealPackage(unittest.TestCase):
    def setUp(self):
        self.path = pyz.build(Project(ROOT, settings()), scratch(self), EPOCH, settings())
        self.home = scratch(self)

    def test_the_repositorys_license_files_are_in_it(self):
        with zipfile.ZipFile(self.path) as archive:
            names = archive.namelist()
        for name in ("LICENSE", "THIRD_PARTY.md"):
            self.assertIn(name, names)

    def test_version(self):
        out = run(self.path, "--version", home=self.home)
        self.assertEqual((out.returncode, out.stdout.strip()), (0, f"agentcake {agentcake.__version__}"))

    def test_version_and_help_come_from_the_zip_and_leave_no_data_folder(self):
        """A coding agent's sandbox (Codex workspace-write) cannot write CAKE_HOME; checking the version must
        work there all the same, and must not make the data folder anywhere."""
        locked = os.path.join(self.home, "read-only")
        os.makedirs(locked)
        os.chmod(locked, 0o555)
        self.addCleanup(os.chmod, locked, 0o755)
        home = os.path.join(locked, "cake")
        for args, expected in ((["--version"], f"agentcake {agentcake.__version__}"), (["help"], "Commands:"),
                               (["--help"], "Commands:")):
            out = run(self.path, *args, home=home)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn(expected, out.stdout)
        self.assertEqual(os.listdir(locked), [])

    def test_eval_says_it_runs_from_a_checkout(self):
        """A release leaves the evaluation out (release.json "package_files"): the command says where it runs."""
        out = run(self.path, "eval", "--gate", home=self.home)
        said = text("eval_from_checkout", python=paths.command_line([sys.executable]))  # Windows names this Python
        self.assertEqual((out.returncode, out.stderr.strip()), (2, said))

    def test_an_older_python_is_told_which_python_is_needed(self):
        older = shutil.which("python3.9") or "/usr/bin/python3"
        if not os.path.exists(older):
            self.skipTest("no older Python on this computer")
        version = subprocess.run([older, "-c", "import sys; print(sys.version_info[:2] < (3, 11))"],
                                 capture_output=True, text=True, encoding="utf-8").stdout.strip()
        if version != "True":
            self.skipTest(f"{older} is not older than 3.11")
        out = run(self.path, "--version", home=self.home, python=older)
        self.assertEqual(out.returncode, 1)
        self.assertIn("3.11", out.stderr)
        self.assertNotIn("Traceback", out.stderr)


if __name__ == "__main__":
    unittest.main()
