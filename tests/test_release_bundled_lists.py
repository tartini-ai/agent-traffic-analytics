"""tools/releasing/bundled_lists.py: a commit whose lists were built more than max_age_days
before it is refused, counting from the commit's day (not today), and so is one whose lists its own list build didn't
make (their fingerprint, agentcake/detect/lists_recipe.py); `refresh` runs the refresh scripts in the repository.

    python3 -I -m unittest discover -s tests -v      (from the repository root)
"""
import calendar
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import unittest

import release_platforms  # noqa: F401  (on Windows it skips this module: no release is built there)
from release_trees import make_tree, settings, write

from agentcake.detect import lists, lists_recipe
from tools.releasing import bundled_lists
from tools.releasing.settings import ReleaseError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BUILT = "2026-11-01"
DAY_SECONDS = 24 * 60 * 60


def day(text):
    """The POSIX time of a day at 12:00 UTC."""
    year, month, number = (int(part) for part in text.split("-"))
    return calendar.timegm((year, month, number, 12, 0, 0))


class Fresh(unittest.TestCase):
    def setUp(self):
        self.tree = make_tree(self, {settings()["lists"]["names_file"]: f'{{"built": "{BUILT}"}}\n'})
        self.limit = settings()["lists"]["max_age_days"]

    def test_lists_built_within_the_limit_pass_and_say_their_age(self):
        self.assertEqual(bundled_lists.check_fresh(self.tree, settings(), day(BUILT)), 0)
        self.assertEqual(bundled_lists.check_fresh(self.tree, settings(), day(BUILT) + self.limit * DAY_SECONDS), self.limit)

    def test_older_lists_are_refused_with_what_to_do(self):
        with self.assertRaisesRegex(ReleaseError, "release.py refresh"):
            bundled_lists.check_fresh(self.tree, settings(), day(BUILT) + (self.limit + 1) * DAY_SECONDS)

    def test_lists_without_a_build_date_are_refused(self):
        write(self.tree, settings()["lists"]["names_file"], "{}\n")
        with self.assertRaises(ReleaseError):
            bundled_lists.check_fresh(self.tree, settings(), day(BUILT))


class Recipe(unittest.TestCase):
    """Each list file must carry the fingerprint of the commit's own sources.json, kinds.json and list-building code:
    a change to any of them after `release.py refresh` would ship lists that code didn't build."""

    def setUp(self):
        recipe = {os.path.relpath(path, ROOT): f"{os.path.basename(path)} = 1\n" for path in lists_recipe.FILES}
        self.tree = make_tree(self, recipe)
        self.fingerprint = lists_recipe.fingerprint([os.path.join(self.tree, rel) for rel in recipe])
        folder = os.path.dirname(settings()["lists"]["names_file"])
        self.files = [os.path.join(folder, name) for name in lists.SNAPSHOT_FILES]
        for rel in self.files:
            self.stamp(rel, self.fingerprint)

    def stamp(self, rel, recipe, built_at=f"{BUILT}T01:46:02+00:00"):
        head = {"built": BUILT, **({"built_at": built_at} if built_at else {}),
                **({"recipe": recipe} if recipe else {})}
        write(self.tree, rel, json.dumps(head) + "\n")

    def test_lists_the_commits_own_list_build_made_pass(self):
        bundled_lists.check_recipe(self.tree, settings())

    def test_a_list_without_the_fingerprint_or_with_another_is_refused_with_what_to_do(self):
        for rel, recipe in ((self.files[0], None), (self.files[-1], "0" * 64)):
            with self.subTest(file=rel, recipe=recipe):
                self.stamp(rel, recipe)
                with self.assertRaisesRegex(ReleaseError, f"{re.escape(os.path.basename(rel))}.*release.py refresh"):
                    bundled_lists.check_recipe(self.tree, settings())
                self.stamp(rel, self.fingerprint)

    def test_lists_of_two_refreshes_are_refused(self):
        # a refresh's files staged in part: names.json new, keys.json from the refresh before (fifth review)
        for built_at in ("2026-10-01T01:00:00+00:00", None):
            with self.subTest(built_at=built_at):
                self.stamp(self.files[2], self.fingerprint, built_at=built_at)
                with self.assertRaisesRegex(ReleaseError, "refresh"):
                    bundled_lists.check_recipe(self.tree, settings())
        self.stamp(self.files[2], self.fingerprint)
        bundled_lists.check_recipe(self.tree, settings())

    def test_lists_built_before_the_list_code_changed_are_refused(self):
        changed = os.path.relpath(next(path for path in lists_recipe.FILES if path.endswith("lists_names.py")), ROOT)
        write(self.tree, changed, "lists_names.py = 2\n")  # a change committed after the refresh
        with self.assertRaisesRegex(ReleaseError, "release.py refresh"):
            bundled_lists.check_recipe(self.tree, settings())


class Refresh(unittest.TestCase):
    def test_each_script_runs_isolated_in_the_repository(self):
        calls = []

        def run(command, **options):
            calls.append((command, options))
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        with contextlib.redirect_stdout(io.StringIO()):
            bundled_lists.refresh("/made/up/repository", settings(), run=run)
        scripts = settings()["lists"]["refresh"]
        self.assertEqual([c[0][:2] for c in calls[:len(scripts)]], [[sys.executable, "-I"]] * len(scripts))
        self.assertEqual([c[0][2] for c in calls[:len(scripts)]], [f"/made/up/repository/{s}" for s in scripts])
        self.assertTrue(all(c[1]["cwd"] == "/made/up/repository" for c in calls[:len(scripts)]))

    def test_the_summary_lists_every_file_the_scripts_write(self):
        calls = []

        def run(command, **options):
            calls.append(command)
            status = command[3:4] == ["status"]
            return subprocess.CompletedProcess(command, 0, stdout=" M docs/agents.md\n" if status else "", stderr="")

        with contextlib.redirect_stdout(io.StringIO()):
            changed = bundled_lists.refresh("/made/up/repository", settings(), run=run)
        self.assertEqual(changed, "M docs/agents.md")  # the page alone changed: the summary still says so
        self.assertEqual(calls[-1][:6], ["git", "-C", "/made/up/repository", "status", "--short", "--"])
        with open(os.path.join(ROOT, "tools", "agents_doc.json"), encoding="utf-8") as f:
            page = json.load(f)["output"]
        self.assertEqual(set(calls[-1][6:]), {"agentcake/data", page})

    def test_a_failing_script_stops_the_refresh(self):
        def run(command, **options):
            return subprocess.CompletedProcess(command, 1)

        with self.assertRaises(ReleaseError), contextlib.redirect_stdout(io.StringIO()):
            bundled_lists.refresh("/made/up/repository", settings(), run=run)


if __name__ == "__main__":
    unittest.main()
