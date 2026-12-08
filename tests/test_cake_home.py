"""The tests never reach the person's own AgentCake data folder, ~/.cake (tests/cake_home.py).

    CAKE_HOME="$(mktemp -d)" python3 -I -X warn_default_encoding -W default -W error::EncodingWarning \\
        -m unittest discover -s tests -v

The tests run with CAKE_HOME set to a scratch folder. Run without it, or with it naming ~/.cake, the run fails: at the
first package test discovery imports (tests/browser), whichever test modules it then loads, and here; every test runs
in a scratch folder put in its place. A test that empties the environment or sets
CAKE_HOME to ~/.cake fails where AgentCake asks for its data folder. A run whose temporary folder is in ~/.cake stops
before it makes anything. Only the strings are compared: nothing in ~/.cake is looked at, not even whether it exists.
Runs of their own stand in for the person's: their HOME is a scratch folder, whose .cake must not appear.
"""
import builtins
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import cake_home  # noqa: E402
from agentcake import config, paths  # noqa: E402
from agentcake.detect import lists  # noqa: E402

FIRST = "test_the_tests_run_with_a_scratch_cake_home"
NO_MODULE = "no_test_module_has_this_name.py"  # a run that loads no test module: the packages alone fail it
CHILD_TIMEOUT_S = 120


def nothing_looked_at(*args, **kwargs):
    raise AssertionError(f"the file system was asked: {args}")


class CakeHome(unittest.TestCase):
    def test_the_tests_run_with_a_scratch_cake_home(self):
        self.assertFalse(cake_home.own(cake_home.STARTED_WITH),
                         f"CAKE_HOME is not set, or names ~/.cake; run the tests with: {cake_home.COMMAND}")
        self.assertFalse(cake_home.own(os.environ.get("CAKE_HOME")))

    def test_the_persons_folder_is_known_by_its_name_alone(self):
        own, elsewhere = os.path.expanduser("~/.cake"), tempfile.gettempdir()
        same = ["\\\\?\\" + own] if os.name == "nt" else ["/" + own]  # Windows' long-path prefix; a leading //
        with mock.patch.multiple(os, stat=nothing_looked_at, lstat=nothing_looked_at, listdir=nothing_looked_at,
                                 scandir=nothing_looked_at), mock.patch.object(builtins, "open", nothing_looked_at):
            for value in (None, "", "~/.cake", own, own + os.sep, os.path.join(own, "lists"),
                          os.path.join(own, "..", ".cake"), "~/.CAKE", os.path.join(own.upper(), "lists"), *same):
                self.assertTrue(cake_home.own(value), value)
            for value in (elsewhere, "~/.cake-test", "~/cake", os.path.join(own + "2", "lists")):
                self.assertFalse(cake_home.own(value), value)

    def test_a_test_that_reaches_the_persons_folder_fails_there(self):
        for value in (None, "~/.cake", os.path.join(os.path.expanduser("~/.cake"), "lists")):
            with self.subTest(CAKE_HOME=value), mock.patch.dict(os.environ):
                os.environ.pop("CAKE_HOME")
                if value is not None:
                    os.environ["CAKE_HOME"] = value
                for reach in (paths.home, config.load_cfg, lists.current):
                    with self.assertRaises(cake_home.OwnFolder, msg=reach.__qualname__):
                        reach()
        self.assertFalse(issubclass(cake_home.OwnFolder, Exception), "no `except Exception` hides it")

    def test_a_second_copy_keeps_what_the_run_started_with_and_is_on_guard_before_it_makes_anything(self):
        """This file imported again under another name keeps the first copy's STARTED_WITH and real paths.home, and
        guards paths.home before it makes a scratch folder: when that fails, the data folder is guarded all the same."""
        self.addCleanup(setattr, paths, "home", paths.home)
        spec = importlib.util.spec_from_file_location("cake_home_again", cake_home.__file__)
        again = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ), mock.patch.object(tempfile, "mkdtemp", side_effect=OSError("no room")):
            os.environ.pop("CAKE_HOME")
            with self.assertRaises(OSError):
                spec.loader.exec_module(again)
            self.assertIs(paths.home, again.guarded_home)
            with self.assertRaises(again.OwnFolder):
                paths.home()
        self.assertEqual((again.STARTED_WITH, again.REAL_HOME), (cake_home.STARTED_WITH, cake_home.REAL_HOME))

    def test_scratch_gives_a_folder_of_its_own_until_its_cleanups_run(self):
        before, cleanups = os.environ["CAKE_HOME"], []
        folder = cake_home.scratch(lambda function, *args: cleanups.append((function, args)))
        try:
            self.assertEqual(paths.home(), folder)
            self.assertNotEqual(folder, before)
        finally:
            for function, args in reversed(cleanups):
                function(*args)
        self.assertEqual(os.environ["CAKE_HOME"], before)
        self.assertFalse(os.path.exists(folder))

    def test_a_run_without_a_scratch_cake_home_fails_and_makes_nothing_in_the_persons_folder(self):
        person, scratch = folders(self)
        runs = {"this module's first test": ["-s", "tests", "-p", os.path.basename(__file__), "-k", FIRST],
                "no test module": ["-s", "tests", "-p", NO_MODULE]}
        for name, selection in runs.items():
            fails_without_a_scratch_folder(self, person, scratch, selection, name, "browser")
        run = run_alone(person, scratch, runs["this module's first test"])
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_a_run_whose_temporary_folder_is_in_the_persons_folder_stops_before_it_makes_anything(self):
        person, scratch = folders(self)
        inside = os.path.join(person, ".cake", "tmp")
        run = run_alone(person, scratch, ["-s", "tests", "-p", NO_MODULE], **dict.fromkeys(cake_home.TEMPORARY, inside))
        self.assertEqual(run.returncode, cake_home.STOPPED, run.stderr)
        self.assertIn(cake_home.COMMAND, run.stderr)
        self.assertEqual(os.listdir(person), [], "nothing made in the person's home")


def folders(test):
    """A scratch HOME standing in for the person's (its ~/.cake is <it>/.cake) and a scratch CAKE_HOME."""
    made = [tempfile.mkdtemp(prefix=prefix) for prefix in ("cake-person-", "cake-scratch-")]
    for folder in made:
        test.addCleanup(shutil.rmtree, folder, True)
    return made


def fails_without_a_scratch_folder(test, person, scratch, selection, name, package):
    """The run selection names (discover's arguments) fails where it imports package without a scratch CAKE_HOME,
    saying how to run the tests, and makes nothing in person, its HOME; with scratch as CAKE_HOME no import fails."""
    for value in (None, "~/.cake", os.path.join(person, ".cake")):
        with test.subTest(name, CAKE_HOME=value):
            run = run_alone(person, value, selection)
            test.assertNotEqual(run.returncode, 0, run.stderr)
            test.assertIn(f"_FailedTest.{package}", run.stderr)
            test.assertIn(cake_home.COMMAND, run.stderr)
            test.assertEqual(os.listdir(person), [], "nothing made in the person's home")
    with test.subTest(name, CAKE_HOME="a scratch folder"):
        run = run_alone(person, scratch, selection)
        test.assertNotIn("_FailedTest", run.stderr)
        test.assertNotIn(cake_home.COMMAND, run.stderr)


def run_alone(person, value, selection, **extra):
    """A run of its own, whose HOME is person, of what selection names (discover's arguments), with extra in its
    environment. It writes UTF-8 on every system (-X utf8), as it is read here."""
    env = {key: item for key, item in os.environ.items() if key != "CAKE_HOME"}
    env.update(HOME=person, USERPROFILE=person, **extra)
    if value is not None:
        env["CAKE_HOME"] = value
    return subprocess.run([sys.executable, "-I", "-X", "utf8", "-m", "unittest", "discover", *selection], cwd=ROOT,
                          env=env, capture_output=True, text=True, encoding="utf-8", timeout=CHILD_TIMEOUT_S)


if __name__ == "__main__":
    unittest.main()
