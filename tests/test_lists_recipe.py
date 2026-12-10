"""A dated update of the lists is used only when this version's own list build made it
(agentcake/detect/lists_recipe.py).

    python3 -I -m unittest discover -s tests -p test_lists_recipe.py -v      (from the repository's folder)

An update 0.6.4 wrote, dated after a newer release's own lists, would undo what the release changed until the next
monthly update: after the upgrade the release's own lists stay in use, and the update this version makes is used again
as before. Each build writes the fingerprint of the files it builds with into everything it makes, and the fingerprint
changes with any byte of them. Offline, with test_lists_build.py's small world.
"""
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path[:0] = [ROOT, TESTS]
from agentcake.detect import lists, lists_build, lists_recipe  # noqa: E402
from test_lists_snapshot import BUNDLED, copy_bundled, shifted  # noqa: E402
from test_lists_build import POSTHOG, fetcher, recipe, world  # noqa: E402


class ChoiceTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="cake-lists-")
        self.addCleanup(shutil.rmtree, self.root)

    def test_after_an_upgrade_an_update_the_old_version_wrote_waits_for_this_versions(self):
        # 0.6.4 updated the lists a few days after this release built its own, before builds wrote a fingerprint
        older = copy_bundled(self.root, shifted(3), recipe="")
        chosen = lists.Lists.load(BUNDLED, user_root=self.root)
        self.assertEqual(chosen.location, "bundled")
        self.assertTrue(any(older in reason and "another version's list build" in reason for reason in chosen.skipped))
        # this version's monthly update comes: it is used as before
        newer = copy_bundled(self.root, shifted(30))
        self.assertEqual(lists.Lists.load(BUNDLED, user_root=self.root).location, newer)

    def test_an_update_another_build_made_is_passed_over_for_one_this_build_made(self):
        ours = copy_bundled(self.root, shifted(2))
        copy_bundled(self.root, shifted(9), recipe="0" * 64)  # a later version's, read again after a downgrade
        self.assertEqual(lists.Lists.load(BUNDLED, user_root=self.root).location, ours)

    def test_the_release_own_lists_are_read_whatever_build_made_them(self):
        self.assertEqual(lists.Lists.load(BUNDLED, user_root=self.root).location, "bundled")
        with open(os.path.join(BUNDLED, "names.json"), encoding="utf-8") as f:
            names = json.load(f)
        lists_recipe.check(dict(names, recipe="0" * 64), own=True)  # no ValueError: the release's folder


class DamagedCopyTest(unittest.TestCase):
    """A dated copy that can't be one build of this version is skipped, never raised: `agentcake lists`, doctor and the
    update that would replace it (lists_build.update) all start from Lists.load(). From the second Codex review."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="cake-lists-")
        self.addCleanup(shutil.rmtree, self.root)

    @staticmethod
    def rewrite(folder, name, change):
        path = os.path.join(folder, name)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(change(data), f)

    def chosen(self):
        chosen = lists.Lists.load(BUNDLED, user_root=self.root)
        return chosen.location, len(chosen.skipped)

    def test_a_file_whose_header_is_no_object_is_skipped(self):
        for days, value in ((3, None), (4, [])):
            self.rewrite(copy_bundled(self.root, shifted(days)), "names.json", lambda data, value=value: value)
        self.assertEqual(self.chosen(), ("bundled", 2))

    def test_a_copy_whose_files_two_builds_made_is_skipped(self):
        other = copy_bundled(self.root, shifted(3))
        self.rewrite(other, "keys.json", lambda data: dict(data, recipe="0" * 64))  # another version's keys
        earlier = copy_bundled(self.root, shifted(4))
        self.rewrite(earlier, "signers.json", lambda data: dict(data, built_at="2026-01-01T00:00:00+00:00"))
        self.assertEqual(self.chosen(), ("bundled", 2))

    def test_a_copy_whose_pattern_or_json_python_cant_read_is_skipped_for_the_next_readable_one(self):
        # third Codex review: a regular expression with a repeat count past re's limit raises OverflowError, and JSON
        # nested past the recursion limit raises RecursionError on the Pythons whose decoder recurses; a pattern comes
        # from the sources as they are, so an update can write one
        readable = copy_bundled(self.root, shifted(2))

        def huge_repeat(data):
            data["names"][0]["patterns"].append({"match": "regex", "text": "a{4294967296}", "source": "posthog"})
            return data

        self.rewrite(copy_bundled(self.root, shifted(4)), "names.json", huge_repeat)
        self.assertEqual(self.chosen(), (readable, 1))

        def deep_groups(data):  # re's compiler recurses: groups nested 550 deep (RecursionError, fourth Codex review)
            data["names"][0]["patterns"].append({"match": "regex", "text": "(" * 550 + "a" + ")" * 550,
                                                 "source": "posthog"})
            return data

        self.rewrite(copy_bundled(self.root, shifted(5)), "names.json", deep_groups)
        self.assertEqual(self.chosen(), (readable, 2))
        deep = copy_bundled(self.root, shifted(6))
        real_load = json.load

        def load(f):  # what a decoder that recurses does with such a file
            if os.path.dirname(f.name) == deep:
                raise RecursionError("maximum recursion depth exceeded while decoding a JSON array")
            return real_load(f)

        with mock.patch.object(lists.json, "load", side_effect=load):
            self.assertEqual(self.chosen(), (readable, 3))

    def test_while_this_versions_build_cant_be_read_the_release_lists_serve(self):
        copy_bundled(self.root, shifted(3))
        missing = os.path.join(self.root, "lists_names.py")  # a damaged install
        lists_recipe.current.cache_clear()
        self.addCleanup(lists_recipe.current.cache_clear)
        with mock.patch.object(lists_recipe, "FILES", lists_recipe.FILES + (missing,)):
            self.assertEqual(self.chosen(), ("bundled", 1))


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="cake-lists-")
        self.addCleanup(shutil.rmtree, self.root)
        self.sources = recipe()
        patch = mock.patch.object(lists_build, "read_recipe", return_value=(self.sources, lists_build.read_recipe()[1]))
        patch.start()
        self.addCleanup(patch.stop)
        self.later = datetime.datetime.combine(
            datetime.date.fromisoformat(lists.Lists.load().built) + datetime.timedelta(days=1),
            datetime.time(12), datetime.timezone.utc)

    def test_an_update_writes_this_builds_fingerprint_into_every_file_it_makes(self):
        folder = lists_build.update(fetcher(world(self.sources)), self.later, self.root)
        for name in lists.SNAPSHOT_FILES:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["recipe"], lists_recipe.current(), name)
        self.assertEqual(lists.Lists.load(user_root=self.root).location, folder)

    def test_lists_the_loader_cant_read_are_never_written_and_the_copy_in_use_stays(self):
        # a source can hold a pattern re can't compile ('a{4294967296}': OverflowError). The update reads its new copy
        # as the loader reads every copy before it puts it in place: it fails and writes nothing, and the same day's
        # copy in use stays (third Codex review)
        first = lists_build.update(fetcher(world(self.sources)), self.later, self.root)
        answers = world(self.sources)
        url = next(url for url, body in answers.items() if body == POSTHOG)
        answers[url] = POSTHOG.replace(
            "\n}\n", '\n    "a{4294967296}": BotDefinition("Huge", "ai_assistant", "AI Agent", "Example"),\n}\n')
        with self.assertRaisesRegex(lists_build.BuildError, "can't be read"):
            lists_build.update(fetcher(answers), self.later, self.root)
        self.assertEqual(os.listdir(self.root), [os.path.basename(first)])  # nothing staged or set aside is left
        self.assertEqual(lists.Lists.load(user_root=self.root).location, first)


class FingerprintTest(unittest.TestCase):
    def test_it_covers_the_recipe_and_the_modules_that_build_the_lists(self):
        self.assertEqual([os.path.basename(path) for path in lists_recipe.FILES],
                         ["sources.json", "kinds.json", "lists_build.py", "lists_names.py", "lists_keys.py",
                          "lists_ranges.py"])
        self.assertEqual(lists_recipe.current(), lists_recipe.fingerprint(lists_recipe.FILES))
        self.assertRegex(lists_recipe.current(), "^[0-9a-f]{64}$")

    def test_a_byte_of_any_of_those_files_changes_it_and_line_endings_dont(self):
        folder = tempfile.mkdtemp(prefix="cake-recipe-")
        self.addCleanup(shutil.rmtree, folder)
        texts = {os.path.basename(path): f"{os.path.basename(path)} = {{1}}\n" for path in lists_recipe.FILES}
        files = [os.path.join(folder, name) for name in texts]  # each of the six, changed in turn

        def write(name, text):
            with open(os.path.join(folder, name), "w", encoding="utf-8", newline="") as f:
                f.write(text)

        for name, text in texts.items():
            write(name, text)
        before = lists_recipe.fingerprint(files)
        for name, text in texts.items():
            write(name, text.replace("1", "2"))  # the same length: a fingerprint of names and lengths fails here
            self.assertNotEqual(lists_recipe.fingerprint(files), before, name)
            write(name, text.replace("\n", "\r\n"))  # a copy whose line endings were converted: the same build
            self.assertEqual(lists_recipe.fingerprint(files), before, name)


if __name__ == "__main__":
    unittest.main()
