"""What a release carries of this repository's package: tools/releasing/project.py package_files(), the one list the
wheel, the .pyz and the release folder are written from. Each file answers for itself: a folder is one chosen here, a
data file is named by the code or another data file that ships (a comment or a docstring naming it reads nothing), or is
a compiled zone of the time zone database in data/zoneinfo/, whose folders come with it: zoneinfo reads a zone by the
name someone sets, which is any of its files' names, so the code names the folder and the files are checked as zones,
cake.js ships built while its sources stay in the checkout, the evaluation stays in the checkout with eval/, and a
licence file is one that THIRD_PARTY.md or cake.js's build names. The release adds web/ (the compiled pages) and edge/
(the sites' middleware) when it builds: test_release_webapp.py and test_release_middleware.py cover those.

    python3 -I -m unittest discover -s tests -v      (from the repository root)
"""
import ast
import json
import os
import posixpath
import unittest

import release_platforms  # noqa: F401  (on Windows it skips this module: no release is built there)
from release_trees import ROOT, settings

from tools.releasing.project import Project

PACKAGE = "agentcake"
FOLDERS = {"agentcake", "agentcake/api", "agentcake/data", "agentcake/data/lists", "agentcake/detect", "agentcake/static",
           "agentcake/static/src"}
EVALUATION = ("agentcake/eval.py", "agentcake/evaluation/", "agentcake/data/eval.json", "agentcake/data/splice.json")
BUILT_SCRIPT = "agentcake/static/cake.js"
SOURCES_FOLDER = "agentcake/static/src/"
DATA_FOLDER = "agentcake/data/"
ZONEINFO = "agentcake/data/zoneinfo"  # the time zone database: zoneinfo reads it by zone name (agentcake/timezone.py)
TZIF = b"TZif"  # protocol: RFC 8536 3.1, the magic that begins a compiled zone
LICENCE_SUFFIX = ".LICENSE.txt"
DATA_SUFFIX = ".json"
# What runs a module of the package by its name: `python3 -m agentcake`, bin/agentcake, the .pyz and the Docker image
# run __main__; pyproject.toml's [project.scripts] runs cli.main. Every other module ships because one of these
# imports it.
ENTRY_POINTS = ("agentcake/__main__.py", "agentcake/cli.py")
INIT = "__init__.py"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def string_literals(path):
    """The strings a Python module's code holds, without its docstrings."""
    tree = ast.parse(read(path), path)
    docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                  if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                  and node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings]


def imported(path):
    """The agentcake module names a module imports anywhere in its code (a function's own import too)."""
    names = set()
    for node in ast.walk(ast.parse(read(path), path)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.update([node.module] + [f"{node.module}.{alias.name}" for alias in node.names])
    return {name for name in names if name.split(".")[0] == PACKAGE}


def in_zoneinfo(name):
    return name == ZONEINFO or name.startswith(ZONEINFO + "/")


def module_files(name, files):
    """The shipped files importing a module name runs: its own and every __init__.py of the packages above it."""
    parts = name.split(".")
    found = ["/".join(parts[:depth]) + "/" + INIT for depth in range(1, len(parts) + 1)]
    found.append("/".join(parts) + ".py")
    return [file for file in found if file in files]


class ReleasedPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = {name: path for name, path, _ in Project(ROOT, settings()).package_files()}

    def test_it_has_only_the_folders_chosen_here(self):
        folders = {posixpath.dirname(name) for name in self.files}
        self.assertEqual({folder for folder in folders if not in_zoneinfo(folder)}, FOLDERS)
        self.assertIn(ZONEINFO, folders)

    def test_cake_js_ships_built_and_of_its_sources_only_the_licences(self):
        parts = json.loads(read(os.path.join(ROOT, PACKAGE, "data", "cakejs.json")))["build"]["parts"]
        licences = {f"{PACKAGE}/{part['licence']}" for part in parts if "licence" in part}
        self.assertIn(BUILT_SCRIPT, self.files)
        self.assertEqual({name for name in self.files if name.startswith(SOURCES_FOLDER)}, licences)
        self.assertEqual(sorted({f"{PACKAGE}/{part['file']}" for part in parts} & set(self.files)), [])

    def test_the_evaluation_stays_in_the_checkout(self):
        self.assertEqual([name for name in self.files if name.startswith(EVALUATION)], [])

    def test_every_module_is_an_entry_point_or_imported_by_a_module_that_ships(self):
        """A module only the tests import would be installed on every server for nothing."""
        reached, waiting = set(), [file for name in ENTRY_POINTS for file in module_files(
            name[:-len(".py")].replace("/", "."), self.files)]
        while waiting:
            file = waiting.pop()
            if file not in reached:
                reached.add(file)
                waiting += [found for name in imported(self.files[file]) for found in module_files(name, self.files)]
        self.assertEqual(sorted(name for name in self.files if name.endswith(".py") and name not in reached), [])

    def test_every_compiled_zone_ships(self):
        """All of the database AgentCake brings, not only some of it: zoneinfo reads a zone by the name set."""
        folder = os.path.join(ROOT, *ZONEINFO.split("/"))
        in_checkout = {posixpath.join(ZONEINFO, os.path.relpath(os.path.join(path, name), folder).replace(os.sep, "/"))
                       for path, _, names in os.walk(folder) for name in names}
        self.assertEqual({name for name in self.files if in_zoneinfo(name)}, in_checkout)

    def test_every_data_file_is_named_by_code_or_data_that_ships(self):
        literals = [text for name, path in self.files.items() if name.endswith(".py") for text in string_literals(path)]
        code = "\n".join(literals)
        data = {name: read(path) for name, path in self.files.items() if name.endswith(DATA_SUFFIX)}
        third_party = read(os.path.join(ROOT, "THIRD_PARTY.md"))
        self.assertIn(posixpath.basename(ZONEINFO), literals, "the folder's own name, not a path with it in")
        for name in self.files:
            if not name.startswith(DATA_FOLDER):
                continue
            with self.subTest(name):
                if name.endswith(LICENCE_SUFFIX):
                    self.assertIn(name, third_party)
                    continue
                if in_zoneinfo(name):
                    with open(self.files[name], "rb") as f:
                        self.assertEqual(f.read(len(TZIF)), TZIF, "a compiled zone")
                    continue
                named_by = code + "\n".join(text for other, text in data.items() if other != name)
                self.assertTrue(posixpath.basename(name) in named_by, "no code or data that ships names it")


if __name__ == "__main__":
    unittest.main()
