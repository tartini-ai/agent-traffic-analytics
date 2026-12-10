"""How eval/thresholds.json counts the recorder's agent and hand-off recordings (threshold A2, A3-A5), and how the
recordings we ran ourselves are counted beside them without being mixed in.

    python3 -I -m unittest discover -s tests -v

The tests that read recordings are kept with them, outside the published repository.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import cake_home  # noqa: E402
from agentcake import datafiles, eval as cake_eval  # noqa: E402
from agentcake.evaluation import bots, calibration, datasets, gate, measures, report, sources, tables  # noqa: E402

SETTINGS = datafiles.load("data/eval.json")
THRESHOLDS = os.path.join(REPO, "eval", "thresholds.json")
LIMIT_S = 3
SELF_COLLECTED = ["cc-playwright-mcp", "cc-devtools-mcp", "cic-mcp", "fake-patchright-ghost", "fake-camoufox",
                  "fake-pw-humanlike", "fake-pw-builtin", "fake-pptr-ghost-humanize", "fake-pw-humancursor",
                  "fake-selenium-humancursor", "fake-pw-fingerprint", "fake-pptr-setua"]


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class GateData(unittest.TestCase):
    """eval/thresholds.json counts the recorded data sets as decided on 2026-11-13: A2 judges Claude in
    Chrome, A3-A5 the real hand-offs beside the splices, every other local AI browser a line of its own that is never
    judged (the local AI browsers hold their own expectations). No threshold value changed."""

    A2_LABELS = ["cic-panel", "cic-mcp"]
    OTHER_LOCAL = ["comet", "atlas", "gemini-chrome", "dia", "codex", "agy", "codex-cu", "neon", "edge-copilot",
                   "chatgpt-ext", "manus-ext", "genspark"]

    def setUp(self):
        self.entries = gate.by_id(gate.load(THRESHOLDS))

    def test_a2_judges_claude_in_chrome_only(self):
        self.assertEqual(SETTINGS["recorded"]["a2_labels"], self.A2_LABELS)
        data = self.entries["A2"]["data"]
        self.assertIn("recorded", data["gated"])
        for label in self.OTHER_LOCAL:
            self.assertIn(f"recorded/{label}", data["reference"], label)
            self.assertNotIn(f"recorded/{label}", data["gated"], label)
        for label in self.A2_LABELS:
            self.assertNotIn(f"recorded/{label}", data["reference"] + data["gated"], label)

    def test_a2_counts_stored_grok_bot_visits_in_store_and_its_recordings_as_a_reference(self):
        store = [dict(row(label, judged), truth={"class": "agent", "case": "T3"})
                 for label, judged in (("grok-bot", "agent"), ("grok-bot", "too_little_data"),
                                       ("claude-chrome", "human"))]
        rows = {"store": store, "recorded": [row("grok-bot", "mixed")]}
        result = {"rows": rows, "takeovers": {}, "bots": {"t22": bots.t22_table([], SETTINGS)}}
        judged = gate.judge(gate.load(THRESHOLDS), measures.collect(result, SETTINGS, LIMIT_S))
        a2 = next(v for v in judged if v["id"] == "A2")
        references = {m["source"]: m for m in a2["reference"]}
        gated = {m["source"]: m for m in a2["gated"]}
        self.assertNotIn("store/grok-bot", {**references, **gated})
        self.assertNotIn("recorded/grok-bot", gated)
        recorder = references["recorded/grok-bot"]
        self.assertEqual((recorder["count"], recorder["n"]), (1, 1))
        self.assertEqual((gated["store"]["count"], gated["store"]["n"], gated["store"]["details"]["not_judged"]),
                         (1, 2, 1))

    def test_a3_to_a5_judge_the_real_hand_offs_beside_the_splices(self):
        for threshold in ("A3", "A4", "A5"):
            data = self.entries[threshold]["data"]
            self.assertIn("recorded_handoffs", data["gated"], threshold)
            self.assertIn("recording_splices", data["gated"], threshold)
            self.assertNotIn("recorded_handoffs", data["reference"], threshold)

    def test_a5_is_a_median_over_the_sessions_judged_human_plus_agent_and_still_at_most_3_seconds(self):
        a5 = self.entries["A5"]
        self.assertEqual((a5["goal"], a5["op"], a5["value"], a5["unit"]), ("≤ 3 seconds", "<=", 3, "s"))
        self.assertTrue(a5["statistic"].startswith("median over the true hand-offs in the sessions judged Human + "
                                                   "agent"), a5["statistic"])

    def test_a8_prints_the_recordings(self):
        self.assertIn("recorded", self.entries["A8"]["data"]["reference"])

    def test_our_own_runs_are_printed_per_label_and_only_claude_in_chrome_is_judged(self):
        data = self.entries["A2"]["data"]
        for label in SELF_COLLECTED:
            judged, printed = (data["gated"], data["reference"]) if label in self.A2_LABELS else \
                (data["reference"], data["gated"])
            self.assertIn(f"selfcollect/{label}", judged, label)
            self.assertNotIn(f"selfcollect/{label}", printed, label)
            self.assertNotIn(f"recorded/{label}", data["reference"] + data["gated"], label)
        self.assertIn("selfcollect/cic-mcp", data["gated"])


def row(label, judged):
    """A judged session of an agent, with what the measures read of sessions.row()'s rows."""
    return {"truth": {"class": "agent"}, "group": label, "class": judged, "too_little": judged == "too_little_data",
            "layers": {}}


class SelfCollected(unittest.TestCase):
    """The recordings we ran ourselves are a data set of their own: one A2 line per label beside people's
    recordings, which stay as they were, and the scoreboard counts them as agents of their product."""

    @staticmethod
    def a2(rows):
        results = {"rows": rows, "takeovers": {}, "bots": {"t22": bots.t22_table([], SETTINGS)}, "store_sessions": []}
        return {m["source"]: m for m in measures.collect(results, SETTINGS, LIMIT_S) if m["threshold"] == "A2"}

    def test_each_label_gets_its_own_line(self):
        lines = self.a2({"selfcollect": [row("cc-playwright-mcp", "agent"), row("cc-playwright-mcp", "human"),
                                         row("fake-camoufox", "agent"), row("fake-camoufox", "too_little_data")]})
        mcp, camoufox = lines["selfcollect/cc-playwright-mcp"], lines["selfcollect/fake-camoufox"]
        self.assertEqual((mcp["count"], mcp["n"]), (1, 2))
        self.assertEqual((camoufox["count"], camoufox["n"], camoufox["details"]["not_judged"]), (1, 1, 1))

    def test_people_s_recordings_are_counted_as_before(self):
        lines = self.a2({"selfcollect": [row("cc-devtools-mcp", "agent")], "recorded": [row("cic-mcp", "human")]})
        self.assertEqual((lines["recorded"]["count"], lines["recorded"]["n"]), (0, 1))
        self.assertEqual(lines["recorded"]["details"]["by_label"], {"cic-mcp": {"n": 1, "agent_or_mixed": 0}})
        self.assertNotIn("recorded/cc-devtools-mcp", lines)

    def test_a2_judges_our_claude_in_chrome_runs_and_prints_the_rest(self):
        measured = list(self.a2({"selfcollect": [row("cic-mcp", "agent"), row("cic-mcp", "mixed"),
                                                 row("cc-devtools-mcp", "human")]}).values())
        verdict = next(v for v in gate.judge(gate.load(THRESHOLDS), measured) if v["id"] == "A2")
        gated = {m["source"]: m for m in verdict["gated"]}
        self.assertEqual((gated["selfcollect/cic-mcp"]["count"], gated["selfcollect/cic-mcp"]["n"]), (2, 2))
        printed = {m["source"] for m in verdict["reference"]}
        self.assertIn("selfcollect/cc-devtools-mcp", printed)
        self.assertNotIn("selfcollect/cic-mcp", printed)

    def test_every_a2_line_leaves_too_little_data_out_and_says_how_many(self):
        """A2's statistic: judged sessions of those groups, too little data left out (A8 counts them), and each line
        says how many it left out. The lab and store lines counted them as misses, unlike the statistic."""
        lab = [dict(row("claude-chrome", judged), truth={"class": "agent"}) for judged in ("agent", "too_little_data")]
        store = [dict(row("claude-chrome", judged), truth={"class": "agent", "case": "T3"})
                 for judged in ("agent", "too_little_data")]
        posthog = [row(SETTINGS["posthog"]["agent_group"], judged) for judged in ("agent", "too_little_data")]
        lines = self.a2({"lab": lab, "store": store, "posthog": posthog})
        for source in ("lab", "store", "posthog"):
            with self.subTest(source):
                line = lines[source]
                self.assertEqual((line["count"], line["n"], line["details"]["not_judged"]), (1, 1, 1))

    def test_the_scoreboard_counts_them_as_agents_of_their_product(self):
        board = SETTINGS["scoreboard"]
        self.assertIn("selfcollect", board["agent_sources"])
        self.assertNotIn("selfcollect", board["human_sources"])
        self.assertEqual(board["recording"]["selfcollect"], "raw")
        self.assertEqual(board["products"]["fake-pw-humanlike"], "playwright-humanlike")
        # calibration reads the real products of our own runs, never the automation we made to look human (11/13)
        self.assertIn("selfcollect", SETTINGS["calibration"]["sources"])
        self.assertEqual(sorted(SETTINGS["calibration"]["left_out"]["selfcollect"]),
                         ["fake-camoufox", "fake-patchright-ghost", "fake-pptr-ghost-humanize", "fake-pptr-setua",
                          "fake-pw-builtin", "fake-pw-fingerprint", "fake-pw-humancursor", "fake-pw-humanlike",
                          "fake-selenium-humancursor"])


def recorder_folder(directory, recorded, manual=()):
    """A recorder folder whose empty sessions the two lists name: recorded [(run, label, truth, mode, stretches)] and
    manual [(run, label or None)], their hashes made from the run as the recorder makes them."""
    folder = Path(directory)
    (folder / "sessions").mkdir()
    lines = {"recorded": [], "manual": []}
    for run, label, truth, mode, stretches in recorded:
        (folder / "sessions" / f"{run}.ndjson").write_text("", encoding="utf-8")
        line = {"h": datasets.short_hash(SETTINGS["short_hash"]["recording"], run, SETTINGS), "label": label,
                "truth": truth, "mode": mode}
        if stretches:
            line["stretches"] = stretches
        lines["recorded"].append(line)
    for run, label in manual:
        (folder / "sessions" / f"{run}.ndjson").write_text("", encoding="utf-8")
        line = {"h": datasets.short_hash(SETTINGS["short_hash"]["recording"], run, SETTINGS), "truth": "human"}
        if label:
            line["label"] = label
        lines["manual"].append(line)
    for name, rows in lines.items():
        (folder / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return {"recordings": directory, "truth_recordings": str(folder / "recorded.jsonl"),
            "truth_manual": str(folder / "manual.jsonl")}


class RecordingCohorts(unittest.TestCase):
    """The cohort table counts the recorder's Antigravity labels on their own, by the task the truth line names, and
    only reports: its sessions stay in the scoreboard, the held-out fits, calibration and the hand-off pool."""

    def test_the_table_reads_the_recorders_label_and_task_and_takes_nothing_away(self):
        with tempfile.TemporaryDirectory() as directory:
            options = recorder_folder(directory, [("agy-act-01-1", "agy", "agent", "act", None),
                                                  ("agy-read-01-1", "agy", "agent", "read", None),
                                                  ("codex-act-01-1", "codex", "agent", "act", None)],
                                      manual=[("hum-01-1", None), ("agyhum-01-1", "agy-human")])
            data = sources.load(sources.locate(options, SETTINGS), SETTINGS)
            with mock.patch.object(tables, "_heldout_sessions", wraps=tables._heldout_sessions) as heldout_input:
                results = tables.build(data, SETTINGS, LIMIT_S, with_logistic=False)
        self.assertEqual([(c["label"], c["mode"], c["truth"], c["sessions"]) for c in results["recorded_cohorts"]],
                         [("agy", "act", "agent", 1), ("agy", "read", "agent", 1), ("agy-human", None, "human", 1)])
        self.assertEqual(sorted(r["group"] for r in results["rows"]["recordings"]), ["agy-human", "clean-human"])
        self.assertEqual(sorted(r["group"] for r in heldout_input.call_args.args[1]["recorded"]),
                         ["agy", "agy", "codex"])
        self.assertEqual(sorted(r["group"] for r in calibration.answered(results["rows"], SETTINGS["calibration"])
                                if r["source"] == "recorded"), ["agy", "agy", "codex"])
        self.assertIn("agy", [c["product"] for c in results["scoreboard"]["agents"] if c["source"] == "recorded"])

    def test_a_labelled_clean_recording_is_a_human_threshold_a1_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            options = recorder_folder(directory, [], manual=[("agyhum-01-1", "agy-human")])
            data = sources.load(sources.locate(options, SETTINGS), SETTINGS)
            results = tables.build(data, SETTINGS, LIMIT_S, with_logistic=False)
        a1 = next(m for m in measures.collect(results, SETTINGS, LIMIT_S)
                  if m["threshold"] == "A1" and m["source"] == "recordings")
        self.assertEqual(a1["details"]["not_judged"], 1)  # an empty recording is too little data, still A1's
        self.assertIn("recordings", gate.by_id(gate.load(THRESHOLDS))["A1"]["data"]["gated"])

    def test_a_cohorts_hand_offs_are_counted_and_stay_in_the_pool(self):
        stretches = [[1000, 2000, "agent"], [3000, 4000, "human"]]
        with tempfile.TemporaryDirectory() as directory:
            options = recorder_folder(directory, [("handoff-01-1", "handoff-cic", "mixed", "act", stretches),
                                                  ("agy-act-02-1", "agy", "mixed", "act", stretches)])
            results, verdicts, where, notes, limit_s = cake_eval.run(dict(options, no_logistic=True), SETTINGS)
        exported = cake_eval.as_json(results, verdicts, notes, limit_s)
        self.assertEqual(len(results["takeovers"]["recorded_handoffs"]), 2)
        self.assertEqual([(c["label"], c["mode"], c["handoffs"]) for c in exported["recorded_cohorts"]],
                         [("agy", "act", {"true": 1, "within_limit": 0, "a5_samples": 0, "a5_median_s": None})])
        self.assertIn("| agy | act | mixed | 1 | 0 | 0 | 1 | — | 0/1 | — |",
                      report.markdown(results, verdicts, where, notes, limit_s))

    def test_a1_lines_say_how_many_humans_were_judged_mixed(self):
        humans = [dict(row("clean-human", verdict), truth={"class": "human"},
                       layers={"name": "no_hit", "environment": "no_hit"}) for verdict in ("mixed", "too_little_data")]
        results = {"rows": {"recordings": humans}, "takeovers": {}, "bots": {"t22": bots.t22_table([], SETTINGS)}}
        judged = gate.judge(gate.load(THRESHOLDS), measures.collect(results, SETTINGS, LIMIT_S))
        a1 = next(m for m in next(v for v in judged if v["id"] == "A1")["gated"] if m["source"] == "recordings")
        self.assertEqual((a1["n"], a1["count"], a1["details"]), (1, 0, {"mixed": 1, "not_judged": 1}))
        self.assertIn("recordings: 0.0% (0/1; 1 mixed; 1 left out", "\n".join(report.markdown_gate(judged)))


if __name__ == "__main__":
    unittest.main()
