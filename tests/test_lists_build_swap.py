"""A second `agentcake lists update` on the same day: its folder takes the place of the first one's (lists_build.py).

    CAKE_HOME="$(mktemp -d)" python3 -I -X warn_default_encoding -W default -W error::EncodingWarning \\
        -m unittest discover -s tests -p test_lists_build_swap.py -v

The earlier folder goes aside first, then the new one takes its name. On Windows, a folder another process has a file
of open (serve reading the lists in use, a virus scanner reading the new ones) cannot be moved or removed: files.py
tries again for busy_retry_s. When the new folder still cannot take its place, the earlier one comes back, and the
lists in use stay as they were. An earlier folder Windows will not let go of stays aside until a later update's lists
are in place. The Windows branch runs on any system with files.WINDOWS set and a clock of the test's own.
"""
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agentcake import files  # noqa: E402
from agentcake.detect import lists, lists_build  # noqa: E402
from test_lists_build import fetcher, recipe, world  # noqa: E402
from windows_fixtures import in_use, refused  # noqa: E402


class SameDayUpdate(unittest.TestCase):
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
        self.first = self.update(self.later)

    def update(self, now):
        return lists_build.update(fetcher(world(self.sources)), now, self.root)

    def built_at(self):
        with open(os.path.join(self.first, "names.json"), encoding="utf-8") as f:
            return json.load(f)["built_at"]

    def windows(self):
        """files.py's Windows branch, with a clock that moves only when it sleeps (self.waits)."""
        self.waits = []

        def sleep(seconds):
            self.waits.append(seconds)

        return mock.patch.multiple(files, WINDOWS=True, monotonic=lambda: sum(self.waits), sleep=sleep)

    def test_on_windows_a_swap_refused_for_a_moment_is_tried_again(self):
        now = self.later + datetime.timedelta(hours=1)
        with self.windows(), mock.patch("os.replace", refused(1, os.replace)), \
                mock.patch("shutil.rmtree", refused(1, shutil.rmtree)):
            folder = self.update(now)
        self.assertEqual(len(self.waits), 2, "the earlier folder's move and its removal were each refused once")
        self.assertEqual(os.listdir(self.root), [os.path.basename(folder)])
        self.assertEqual(self.built_at(), now.isoformat(timespec="seconds"))
        self.assertEqual(lists.Lists.load(user_root=self.root).location, folder)

    def test_the_earlier_folder_comes_back_when_the_new_one_cannot_take_its_place(self):
        before = self.built_at()
        leftover = os.path.join(self.root, lists_build.RETIRED_PREFIX + "earlier")  # what an earlier update left aside
        os.makedirs(os.path.join(leftover, "old"))
        real_replace = os.replace

        def replace(src, dst):
            if os.path.basename(src).startswith(".incoming-"):
                raise in_use(src)
            real_replace(src, dst)

        with self.windows(), mock.patch("os.replace", replace):
            with self.assertRaises(PermissionError):
                self.update(self.later + datetime.timedelta(hours=1))
        self.assertEqual(sorted(os.listdir(self.root)), sorted(os.path.basename(f) for f in (self.first, leftover)),
                         "what an earlier update left aside stays until new lists are in place")
        self.assertEqual(self.built_at(), before)
        self.assertEqual(lists.Lists.load(user_root=self.root).location, self.first)

    def test_a_refused_move_aside_leaves_no_folder_behind(self):
        before, real_replace = self.built_at(), os.replace

        def replace(src, dst):
            if os.path.abspath(src) == os.path.abspath(self.first):
                raise in_use(src)
            real_replace(src, dst)

        with self.windows(), mock.patch("os.replace", replace):
            with self.assertRaises(PermissionError):
                self.update(self.later + datetime.timedelta(hours=1))
        self.assertEqual(os.listdir(self.root), [os.path.basename(self.first)], "no empty folder aside, no staging")
        self.assertEqual(self.built_at(), before)

    def test_on_windows_a_failed_update_removes_its_new_folder_once_it_is_let_go(self):
        """The new folder cannot take its place, and a virus scanner still holds it for a moment when it is removed:
        files.py tries again, so no .incoming- folder is left behind, and the error the update raises is the one that
        stopped it (review-065: shutil.rmtree's ignore_errors left one behind each time)."""
        before, real_replace, real_rmtree, held = self.built_at(), os.replace, shutil.rmtree, []

        def replace(src, dst):
            if os.path.basename(src).startswith(".incoming-"):
                raise in_use(src)
            real_replace(src, dst)

        def rmtree(path, *args, **kwargs):
            if os.path.basename(path).startswith(".incoming-") and not held:
                held.append(path)
                if kwargs.get("ignore_errors"):
                    return  # as shutil.rmtree does: what it cannot remove stays
                raise in_use(path)
            real_rmtree(path, *args, **kwargs)

        with self.windows(), mock.patch("os.replace", replace), mock.patch("shutil.rmtree", rmtree):
            with self.assertRaises(PermissionError):
                self.update(self.later + datetime.timedelta(hours=1))
        self.assertEqual(os.listdir(self.root), [os.path.basename(self.first)], "no staging left behind")
        self.assertEqual(self.built_at(), before)

    def test_an_earlier_folder_that_cannot_come_back_waits_aside_whole_until_new_lists_are_in_place(self):
        """Neither can the new folder take the earlier one's place nor can the earlier one come back: it waits aside,
        its lists whole, through a later update that fails too, until one puts new lists in place."""
        before, real_replace = self.built_at(), os.replace

        def replace(src, dst):
            if os.path.basename(src).startswith(".incoming-") or os.path.basename(src) == "old":
                raise in_use(src)
            real_replace(src, dst)

        for hours in (1, 2):  # the second has no earlier folder of the day to move aside: its own cannot go in
            with self.windows(), mock.patch("os.replace", replace):
                with self.assertRaises(PermissionError):
                    self.update(self.later + datetime.timedelta(hours=hours))
            aside = [name for name in os.listdir(self.root) if name.startswith(lists_build.RETIRED_PREFIX)]
            self.assertEqual(len(aside), 1, os.listdir(self.root))
            with open(os.path.join(self.root, aside[0], "old", "names.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["built_at"], before, "the earlier lists, whole")
        folder = self.update(self.later + datetime.timedelta(hours=3))
        self.assertEqual(os.listdir(self.root), [os.path.basename(folder)])
        self.assertEqual(lists.Lists.load(user_root=self.root).location, folder)

    def test_new_lists_stand_when_what_earlier_updates_left_cannot_be_listed(self):
        real_replace, real_listdir, swapped = os.replace, os.listdir, []

        def replace(src, dst):
            real_replace(src, dst)
            swapped.append(os.path.basename(src).startswith(".incoming-"))

        def listdir(path="."):
            if any(swapped) and os.path.abspath(path) == os.path.abspath(self.root):
                raise in_use(path)
            return real_listdir(path)

        now = self.later + datetime.timedelta(hours=1)
        with mock.patch("os.replace", replace), mock.patch("os.listdir", listdir):
            folder = self.update(now)
        self.assertEqual(self.built_at(), now.isoformat(timespec="seconds"))
        self.assertEqual(lists.Lists.load(user_root=self.root).location, folder)

    def test_an_earlier_folder_windows_keeps_stays_aside_until_the_next_update(self):
        real_rmtree = shutil.rmtree

        def rmtree(path, *args, **kwargs):
            if os.path.basename(path).startswith(lists_build.RETIRED_PREFIX):
                if kwargs.get("ignore_errors"):
                    return  # as shutil.rmtree does: what it cannot remove stays
                raise in_use(path)
            real_rmtree(path, *args, **kwargs)

        with self.windows(), mock.patch("shutil.rmtree", rmtree):
            folder = self.update(self.later + datetime.timedelta(hours=1))
        self.assertEqual(lists.Lists.load(user_root=self.root).location, folder, "the new lists are in use")
        left = [name for name in os.listdir(self.root) if name != os.path.basename(folder)]
        self.assertEqual(len(left), 1)
        self.assertTrue(left[0].startswith(lists_build.RETIRED_PREFIX))
        self.update(self.later + datetime.timedelta(hours=2))
        self.assertEqual(os.listdir(self.root), [os.path.basename(folder)])


if __name__ == "__main__":
    unittest.main()
