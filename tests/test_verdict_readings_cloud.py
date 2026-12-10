"""A product that drives its own cloud browser, a person's long run and a line kept apart (owner list item 5, 0.6.5).

    python3 -I -m unittest discover -s tests -p test_verdict_readings_cloud.py -v      (from the repository root)

A name that drives its own cloud browser (verdict.json "mixed" "handoff_only": Muse, Grok Bot) makes every
human-looking run its agent's where the timeline shows no hand-off (behavior.humanlike-cloud-agent), so the reading
kept apart is an Agent. B4 then keeps the counted reading, as the reading kept apart takes the person's side away, and
the tab showed the line's signer, verified, though the line may be another request's. In its place the visit is read
again with the line kept apart and without that rule (the coordinator's choice): Human + agent, named by the
visit's own evidence only. That reading is kept by B4's rules against the counted one, as a reading kept apart is: no
surer, no more named, a Script bot stays one.
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from test_verdict_readings_strength import brief, readings, visit  # noqa: E402
from verdict_cases import CHROME_MAC, HUMAN_RUN, behavior, verified  # noqa: E402
from agentcake.detect import verdict_readings  # noqa: E402

CLOUD = "behavior.humanlike-cloud-agent"


def ids(found):
    return [item["id"] for item in found.get("reasons") or ()]


def tab(cls, name=None, percent=99, verification=None, reasons=(), human_run=False):
    """A tab's verdict (the pages show its name as its display_name)."""
    return {"class": cls, "name": name, "percent": percent, "verification": verification, "human_run": human_run,
            "reasons": [{"id": each} for each in reasons], "layers": {}, **({"display_name": name} if name else {})}


class InPlaceOfTheLinesSigner(unittest.TestCase):
    """Chrome, a product's trace, a person's long run with no hand-off and a line kept apart that verifies."""

    def test_muse(self):
        case = visit(verified("chatgpt.com"), CHROME_MAC, behavior("human", HUMAN_RUN), hits=("env.product.muse",))
        counted, alone, found = readings(case)
        self.assertEqual(brief(alone, "name"), ("agent", 99, "muse"))
        self.assertIn(CLOUD, ids(alone))
        self.assertEqual(brief(counted, "name", "verification"), ("mixed", 99, "chatgpt", "verified"))
        self.assertEqual(brief(found, "name", "verification", "human_run"), ("mixed", 99, "muse", None, True))
        self.assertNotIn(CLOUD, ids(found))

    def test_grok_bot(self):
        case = visit(verified("agent.bot.goog"), CHROME_MAC, behavior("human", HUMAN_RUN),
                     hits=("env.product.grok-bot",))
        counted, alone, found = readings(case)
        self.assertEqual(brief(alone, "name"), ("agent", 99, "grok-bot"))
        self.assertEqual(brief(counted, "name", "verification"), ("mixed", 99, "google-agent", "verified"))
        self.assertEqual(brief(found, "name", "verification", "human_run"), ("mixed", 99, "grok-bot", None, True))


class ByB4sRules(unittest.TestCase):
    """The reading made again is chosen against the counted reading as any reading kept apart is (made by hand)."""
    KEPT = tab("agent", "muse", reasons=[CLOUD])  # the reading kept apart: an Agent by the rule, no human's side
    COUNTED = tab("mixed", "chatgpt", 60, "verified", human_run=True)

    def test_in_its_place(self):
        again = tab("mixed", "muse", 60, human_run=True)
        self.assertIs(verdict_readings.chosen(self.KEPT, self.COUNTED, again=lambda: again), again)

    def test_not_surer(self):
        again = tab("mixed", "muse", 90, human_run=True)
        self.assertIs(verdict_readings.chosen(self.KEPT, self.COUNTED, again=lambda: again), self.COUNTED)

    def test_not_more_named(self):
        counted = tab("agent", None, verification="impersonation", reasons=["verify.signature-forged"])
        again = tab("mixed", "muse", 99, human_run=True)
        self.assertIs(verdict_readings.chosen(self.KEPT, counted, again=lambda: again), counted)

    def test_a_script_bot_stays_one(self):
        counted = tab("bot", "googlebot", 90, "self_reported")
        again = tab("mixed", "muse", 60, human_run=True)
        self.assertIs(verdict_readings.chosen(self.KEPT, counted, again=lambda: again), counted)


class OnlyWhereTheRuleMadeTheAgent(unittest.TestCase):
    """The visit is read again only where B4 keeps the counted reading over a reading kept apart that the rule made
    an Agent."""

    def again(self):
        raise AssertionError("read again")

    def test_not_where_the_reading_kept_apart_is_kept(self):
        kept, counted = tab("agent", "muse", 60, reasons=[CLOUD]), tab("agent", "chatgpt", 99, "verified")
        self.assertIs(verdict_readings.chosen(kept, counted, again=self.again), kept)

    def test_not_where_another_rule_made_the_agent(self):
        kept, counted = tab("agent", "muse"), tab("mixed", "chatgpt", 99, "verified", human_run=True)
        self.assertIs(verdict_readings.chosen(kept, counted, again=self.again), counted)

    def test_as_before_with_nothing_to_read_again(self):
        kept, counted = tab("agent", "muse", reasons=[CLOUD]), tab("mixed", "chatgpt", 99, "verified", human_run=True)
        self.assertIs(verdict_readings.chosen(kept, counted), counted)


if __name__ == "__main__":
    unittest.main()
