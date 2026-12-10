"""The local pages' hand-made samples carry the likely intents AgentCake's code finds for them
(tests/sample_intents.py): what each session page sample's pages and actions give under the sample settings, the same
on its list row and on the dashboard's, a row without a page sample from pages and actions that match the row, and how
many of the list's sessions have each intent.

    python3 -I -m unittest discover -s tests -p test_sample_intents.py -v      (from the AgentCake folder)
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sample_intents  # noqa: E402
from agentcake import intent  # noqa: E402


def listed():
    return json.loads(sample_intents.read(sample_intents.LIST))


class SampleIntents(unittest.TestCase):
    def test_the_samples_carry_what_the_code_finds(self):
        self.assertEqual(sample_intents.problems(), [])

    def test_every_session_shown_has_one_and_each_intent_a_row(self):
        """Every row of the list and of the dashboard, and every session page sample, has an intent, the same one
        wherever its session shows; each of the six has a row, so each of the list's filters shows a sample."""
        rows = listed()["results"] + json.loads(sample_intents.read(sample_intents.OVERVIEW))["latest_agent"]
        kept = {}
        for row in rows:
            self.assertIn(row["intent"]["key"], intent.keys(), row["id"])
            self.assertEqual(kept.setdefault(row["id"], row["intent"]), row["intent"], row["id"])
        for session_id, (name, detail) in sample_intents.details().items():
            self.assertEqual(detail["session"]["intent"], {key: detail["intent"][key] for key in ("key", "label")},
                             name)
            self.assertEqual(kept.get(session_id, detail["session"]["intent"]), detail["session"]["intent"], name)
        self.assertEqual(sorted({row["intent"]["key"] for row in listed()["results"]}), sorted(intent.keys()))
        self.assertEqual(list(listed()["intent_counts"]), list(intent.keys()))

    def test_it_finds_a_row_whose_facts_or_counts_do_not_hold(self):
        """The tool's own checks: facts that don't match their row, counts below the rows or above the sessions."""
        rows = dict(sample_intents.ROWS)
        pages = rows["f8a2-6d"]
        cases = {
            "a page more": dict(rows, **{"c2d0-5b": rows["c2d0-5b"] * 2}),
            "longer": dict(rows, **{"d3e1-8a": [("/demo", 4_000, [])]}),
            "another share": dict(rows, **{"90d4-7b": rows["90d4-7b"][:1] + [("/demo/login", 49_000,
                                                                               [("type", "agent", 9)])]}),
            # the human's first page before the agent's third: the human acts while its segments say the agent
            "out of its segment": dict(rows, **{"f8a2-6d": [pages[0], pages[1], pages[3], pages[2]] + pages[4:]}),
        }
        for name, changed in cases.items():
            with self.subTest(name), mock.patch.object(sample_intents, "ROWS", changed):
                self.assertTrue([line for line in sample_intents.problems() if line.startswith("ROWS[")])
        counts = dict(sample_intents.COUNTS)
        wrong = {"below the rows": dict(counts, shopping=1, browsing=counts["browsing"] + 28),
                 "more than the sessions": dict(counts, browsing=counts["browsing"] + 1),
                 "too many machines": dict(counts, quick_visit=60, browsing=counts["browsing"] - 47)}
        for name, changed in wrong.items():
            with self.subTest(name), mock.patch.object(sample_intents, "COUNTS", changed):
                self.assertTrue([line for line in sample_intents.problems() if "COUNTS" in line])

    def test_a_page_samples_facts_are_in_session_time_as_visit_intent_gives_them(self):
        # visit_intent.facts sorts pages and actions by time; a sample listed in another order gives the same facts
        for name, detail in sample_intents.details().values():
            backwards = {**detail, "pages": detail["pages"][::-1], "actions": detail["actions"][::-1]}
            for facts in sample_intents.detail_facts(backwards):
                self.assertEqual([one["t"] for one in facts], sorted(one["t"] for one in facts), name)

    def test_it_reads_only_the_session_folders_json_files_and_refuses_a_session_twice(self):
        shown = sorted(sample_intents.details())
        root = tempfile.mkdtemp(prefix="cake-sample-intents-")
        self.addCleanup(shutil.rmtree, root)
        folder = os.path.join(root, "session")
        shutil.copytree(os.path.join(sample_intents.FIXTURES, "session"), folder)
        shutil.copy(os.path.join(sample_intents.FIXTURES, sample_intents.DETAIL), root)
        with open(os.path.join(folder, ".DS_Store"), "wb") as handle:  # as macOS's Finder leaves one
            handle.write(b"\0\0\0\1Bud1")
        with mock.patch.object(sample_intents, "FIXTURES", root):
            self.assertEqual(sorted(sample_intents.details()), shown)
            first = sorted(name for name in os.listdir(folder) if name.endswith(".json"))[0]
            shutil.copy(os.path.join(folder, first), os.path.join(folder, "again-" + first))
            with self.assertRaisesRegex(ValueError, "again-"):
                sample_intents.details()

    def test_it_finds_an_intent_given_twice_on_a_row(self):
        # JSON keeps a key's last value: a stale intent after the one on the share line is the one the pages read
        text = sample_intents.read(sample_intents.LIST)
        start = text.index('"id": "e4b8-22"')
        end = text.index("}", text.index('"intent": {', start)) + 1
        stale = text[:end] + ', "intent": { "key": "login", "label": "Login" }' + text[end:]
        read = sample_intents.read
        with mock.patch.object(sample_intents, "read",
                               lambda name: stale if name == sample_intents.LIST else read(name)):
            self.assertTrue([line for line in sample_intents.problems() if "e4b8-22" in line])


if __name__ == "__main__":
    unittest.main()
