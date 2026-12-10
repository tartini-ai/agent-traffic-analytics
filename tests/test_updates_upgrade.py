"""After an upgrade, the monthly update doesn't wait a month after the version before's update (agentcake/updates.py).

    python3 -I -m unittest discover -s tests -p test_updates_upgrade.py -v      (from the repository's folder)

The version before recorded its last update as a success, but this version doesn't read the lists that update wrote
when the version before built them differently (agentcake/detect/lists_recipe.py): the release's own lists serve, and
they may already be past their month. Such a success counts as a failed run at its time: the update is tried again
after retry_after_s, as after a failure, and not a month after the old update. From the second Codex review. A failure
recorded after that success, this version's own try, is the one that counts, whatever the clock said when the version
before updated (from the third).
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from test_updates import BUNDLED_BUILT, DAY, EVERY, RETRY, ScratchHome, unreachable_lists  # noqa: E402
from agentcake import updates  # noqa: E402
from agentcake.detect import lists  # noqa: E402


class AfterAnUpgrade(ScratchHome):
    def as_the_version_before_wrote_it(self):
        """Every dated copy of the lists as a version that built them differently made it: no fingerprint of ours."""
        root = lists.user_root()
        for folder in [os.path.join(root, name) for name in os.listdir(root) if lists.DATED_DIR.fullmatch(name)]:
            for name in lists.SNAPSHOT_FILES:
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                data.pop("recipe", None)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f)
        lists.reload()

    def test_an_update_whose_lists_this_version_doesnt_read_is_tried_again_like_a_failure(self):
        c, at = self.cfg(), BUNDLED_BUILT + EVERY + 10 * DAY  # the release's lists were already past their month
        updates.run(updates.AUTO, c, at, [updates.LISTS], self.fetchers())
        self.as_the_version_before_wrote_it()
        self.assertEqual(lists.current().location, "bundled")
        self.assertEqual(updates.due(c, at + RETRY - DAY / 24), [])  # no sooner than after a failed run
        self.assertEqual(updates.due(c, at + RETRY), [updates.LISTS])  # not a month after the old update

    def test_a_failure_after_that_update_still_waits_before_it_is_tried_again(self):
        # this version's own try after the upgrade failed: it waits retry_after_s from that failure, restarts included,
        # however long ago the version before's update was (third Codex review)
        c, at = self.cfg(), BUNDLED_BUILT + EVERY + 10 * DAY
        updates.run(updates.AUTO, c, at, [updates.LISTS], self.fetchers())
        self.as_the_version_before_wrote_it()
        failed = at + 2 * DAY
        updates.run(updates.AUTO, c, failed, [updates.LISTS], self.fetchers(lists_fetch=unreachable_lists))
        self.assertEqual(updates.due(c, failed + DAY / 24 / 60), [])
        self.assertEqual(updates.due(c, failed + RETRY - DAY / 24), [])
        self.assertEqual(updates.due(c, failed + RETRY), [updates.LISTS])

    def test_an_update_stamped_by_a_clock_that_was_ahead_hides_no_later_failure(self):
        # the version before updated while the clock was a year ahead; once it was set right, this version's try failed
        c, at = self.cfg(), BUNDLED_BUILT + EVERY + 10 * DAY
        updates.run(updates.AUTO, c, at + 365 * DAY, [updates.LISTS], self.fetchers())
        self.as_the_version_before_wrote_it()
        updates.run(updates.AUTO, c, at, [updates.LISTS], self.fetchers(lists_fetch=unreachable_lists))
        self.assertEqual(updates.due(c, at + RETRY - DAY / 24), [])
        self.assertEqual(updates.due(c, at + RETRY), [updates.LISTS])

    def test_an_update_whose_lists_are_in_use_still_counts_for_a_month(self):
        c, at = self.cfg(), BUNDLED_BUILT + EVERY
        updates.run(updates.AUTO, c, at, [updates.LISTS], self.fetchers())
        self.assertEqual(lists.current().built, at.date().isoformat())
        self.assertEqual(updates.due(c, at + EVERY - DAY), [])
        self.assertEqual(updates.due(c, at + EVERY), [updates.LISTS])


if __name__ == "__main__":
    unittest.main()
