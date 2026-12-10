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
import ast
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
SETS_IT_ITSELF = {"cake_home.py": "it puts a scratch folder in place of the CAKE_HOME a run started without"}
NOT_READ = ("private", "__pycache__", "node_modules")  # the private folder runs in a process of its own


def test_files(tests):
    """The .py files below the folder tests, as paths from it with / between folders, but in NOT_READ folders."""
    found = []
    for root, folders, files in os.walk(tests):
        folders[:] = sorted(folder for folder in folders if folder not in NOT_READ)
        found += sorted(os.path.relpath(os.path.join(root, name), tests).replace(os.sep, "/")
                        for name in files if name.endswith(".py"))
    return found


def environment_names(tree):
    """(the names of the os module, the names of os.environ) in tree: `import os [as x]`, `from os import environ
    [as e]` and `e = os.environ`."""
    modules, environs = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {alias.asname or "os" for alias in node.names
                        if alias.name == "os" or (alias.name.startswith("os.") and not alias.asname)}
        elif isinstance(node, ast.ImportFrom) and node.module == "os":
            environs |= {alias.asname or alias.name for alias in node.names if alias.name == "environ"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and is_environ(node.value, modules, environs):
            environs |= {target.id for target in node.targets if isinstance(target, ast.Name)}
    return modules, environs


def is_environ(node, modules, environs):
    """Whether node is os.environ: by one of its names, as <the os module>.environ, or as the string a patch takes."""
    return ((isinstance(node, ast.Name) and node.id in environs)
            or (isinstance(node, ast.Attribute) and node.attr == "environ" and isinstance(node.value, ast.Name)
                and node.value.id in modules)
            or (isinstance(node, ast.Constant) and node.value == "os.environ"))


def environment_sets(text, name):
    """The lines of text's statements that set or unset os.environ[name] themselves and leave it so: an assignment (a
    tuple's, an annotated one and `|=` too), del, update(), setdefault(), pop(), clear(), __setitem__() or
    __delitem__(), the key given as name, as a VARIABLE (cake_home.VARIABLE) or as a module's constant that holds it,
    os.environ by any of its names; update() or `|=` of a mapping the line does not spell out counts. Inside
    mock.patch.dict(os.environ), a with block or a function or class it decorates, the environment comes back: passed
    over."""
    tree = ast.parse(text)
    modules, environs = environment_names(tree)
    constants = {target.id for node in tree.body
                 if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and node.value.value == name
                 for target in node.targets if isinstance(target, ast.Name)}

    def environ(node):
        return is_environ(node, modules, environs)

    def is_key(node):
        return ((isinstance(node, ast.Constant) and node.value == name)
                or (isinstance(node, ast.Name) and node.id in constants | {"VARIABLE"})
                or (isinstance(node, ast.Attribute) and node.attr == "VARIABLE"))

    def may_hold_key(node):
        if isinstance(node, ast.Dict):
            return any(key is None or is_key(key) for key in node.keys)  # None: a ** inside the literal
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "dict" and not node.args:
            return any(keyword.arg in (None, name) for keyword in node.keywords)
        return True

    def changes(node):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Delete)):
            targets = list(getattr(node, "targets", None) or [node.target])
            while targets:
                target = targets.pop()
                if isinstance(target, (ast.Tuple, ast.List)):
                    targets += target.elts
                elif isinstance(target, ast.Starred):
                    targets.append(target.value)
                elif isinstance(target, ast.Subscript) and environ(target.value) and is_key(target.slice):
                    return True
                elif isinstance(node, ast.AugAssign) and environ(target) and may_hold_key(node.value):
                    return True
            return False
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and environ(node.func.value):
            method, args = node.func.attr, node.args
            if method == "update":
                return any(keyword.arg in (None, name) for keyword in node.keywords) or any(map(may_hold_key, args))
            keyed = ("setdefault", "pop", "__setitem__", "__delitem__")
            return method == "clear" or (method in keyed and bool(args) and is_key(args[0]))
        return False

    def puts_back(node):
        return (isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-2:] == ["patch", "dict"]
                and bool(node.args) and environ(node.args[0]))

    found = set()

    def visit(node, inside):
        if isinstance(node, (ast.With, ast.AsyncWith)):
            inside = inside or any(puts_back(item.context_expr) for item in node.items)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            inside = inside or any(map(puts_back, node.decorator_list))
        if not inside and changes(node):
            found.add(node.lineno)
        for child in ast.iter_child_nodes(node):
            visit(child, inside)
    visit(tree, False)
    return sorted(found)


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

    def test_every_test_sets_cake_home_through_scratch(self):
        """A test that sets CAKE_HOME itself leaves it, and its folder, to the tests after it in the process, which
        then use a data folder they did not make: scratch() and home_at() put it back when the test, the class or the
        module ends, and scratch() deletes its folder. Every test folder is read but the private one (test_files())."""
        self.maxDiff = None  # every place, each named by its file and line
        tests = os.path.dirname(os.path.abspath(__file__))
        by_hand = []
        for name in test_files(tests):
            if name not in SETS_IT_ITSELF:
                with open(os.path.join(tests, name), encoding="utf-8") as f:
                    by_hand += [f"{name}:{line}" for line in environment_sets(f.read(), "CAKE_HOME")]
        self.assertEqual(by_hand, [], "set CAKE_HOME with cake_home.scratch(self.addCleanup) in a test, "
                                      "cls.addClassCleanup in setUpClass or unittest.addModuleCleanup in setUpModule")

    def test_the_check_reads_every_folder_of_the_tests_but_the_private_one(self):
        """A test module in any folder below tests/ can run in the same process as the others (discovery goes into
        every package), so the check reads them all; the private folder runs in a process of its own."""
        root = tempfile.mkdtemp(prefix="cake-test-files-")
        self.addCleanup(shutil.rmtree, root, True)
        for name in ("test_a.py", "browser/test_b.py", "install/deep/test_c.py", "private/test_d.py",
                     "__pycache__/test_e.py", "browser/node_modules/f.py", "notes.txt"):
            os.makedirs(os.path.dirname(os.path.join(root, name)), exist_ok=True)
            with open(os.path.join(root, name), "w", encoding="utf-8"):
                pass
        self.assertEqual(test_files(root), ["test_a.py", "browser/test_b.py", "install/deep/test_c.py"])

    def test_the_check_finds_each_way_a_test_can_set_or_unset_it_and_leave_it_so(self):
        """Each statement below changes CAKE_HOME for the tests after it: the check names its line. Inside
        mock.patch.dict(os.environ), a with block or a test or class it decorates, the environment comes back, so the
        check passes over it, as over a copy of the environment for a child process and over other variables."""
        changed = ['os.environ["CAKE_HOME"] = folder', "os.environ[cake_home.VARIABLE] = folder",
                   "os.environ[VARIABLE] = folder", 'os.environ["CAKE_HOME"], os.environ["CAKE_PORT"] = folder, port',
                   'os.environ["CAKE_HOME"]: str = folder', 'os.environ |= {"CAKE_HOME": folder}',
                   "os.environ |= values",
                   "os.environ.update(CAKE_HOME=folder)", 'os.environ.update({"CAKE_HOME": folder})',
                   "os.environ.update(dict(CAKE_HOME=folder))", "os.environ.update(values)",
                   'os.environ.update([("CAKE_HOME", folder)])', "os.environ.update(**values)",
                   'os.environ.setdefault("CAKE_HOME", folder)', 'del os.environ["CAKE_HOME"]',
                   'os.environ.pop("CAKE_HOME")', "os.environ.clear()", 'os.environ.__setitem__("CAKE_HOME", folder)',
                   'os.environ.__delitem__("CAKE_HOME")']
        for line in changed:
            with self.subTest(line):
                self.assertEqual(environment_sets(f"import os\n{line}\n", "CAKE_HOME"), [2])
        for text in ('from os import environ\nenviron["CAKE_HOME"] = folder\n',
                     'import os as system\nsystem.environ["CAKE_HOME"] = folder\n',
                     'import os\nenv = os.environ\nenv["CAKE_HOME"] = folder\n',
                     'import os\nNAME = "CAKE_HOME"\nos.environ[NAME] = folder\n'):
            with self.subTest(text):
                self.assertEqual(environment_sets(text, "CAKE_HOME"), [text.count("\n")])
        for text in ('import os\nwith mock.patch.dict(os.environ):\n    os.environ["CAKE_HOME"] = folder\n',
                     'import os\nwith self.subTest(), mock.patch.dict(os.environ, {}):\n'
                     '    os.environ.pop("CAKE_HOME")\n',
                     'import os\n@mock.patch.dict(os.environ)\ndef test(self):\n    os.environ["CAKE_HOME"] = folder\n',
                     'import os\n@mock.patch.dict("os.environ")\nclass Case:\n    def setUp(self):\n'
                     '        os.environ.update(CAKE_HOME=folder)\n',
                     'import os\nenv = dict(os.environ)\nenv["CAKE_HOME"] = folder\n',
                     'import os\nos.environ["CAKE_PORT"] = port\nos.environ.update(CAKE_PORT=port)\n',
                     'import os\nprocess.environ["CAKE_HOME"] = folder\n'):
            with self.subTest(text):
                self.assertEqual(environment_sets(text, "CAKE_HOME"), [])

    def test_its_cleanups_put_back_only_the_variables_that_changed(self):
        """A thread a test left running (a server of its class) may read the environment while the test's cleanups put
        it back. mock.patch.dict's stop empties os.environ and then fills it again; home_at() puts back the variables
        that changed one by one, and never unsets the others (PATH, the run's own CAKE_HOME) meanwhile."""
        cleanups, unset, unset_by_os = [], [], os.unsetenv

        def unsetenv(key):
            unset.append(os.fsdecode(key))
            unset_by_os(key)

        with mock.patch.dict(os.environ):  # for the tests after it, whatever happens here
            before = dict(os.environ)
            cake_home.scratch(lambda function, *args: cleanups.append((function, args)))
            os.environ["CAKE_TEST_ADDED"] = "1"
            with mock.patch.object(os, "unsetenv", unsetenv):
                for function, args in reversed(cleanups):
                    function(*args)
            self.assertEqual(dict(os.environ), before)
            self.assertEqual(unset, ["CAKE_TEST_ADDED"])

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
