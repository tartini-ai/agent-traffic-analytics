"""What the four layers of "Why this classification" show (agentcake/api/reasons.py): only the evidence that tells a
human from an agent.

    python3 -I -m unittest discover -s tests -p test_api_reasons_shown.py -v      (from the AgentCake folder)

A verdict keeps some reasons for information only: they never change a classification (data/reasons.json, layer
"weak": a time zone or languages that don't fit the country of the IP address, how many sessions came from one
address, crawler-like patterns, the order of the request headers, a screen that changed, a window that jumped, pauses
before actions). The judge still finds and keeps them, and the page leaves them out: in a session judged today and in
one an earlier version kept them in, whatever its layers concluded. Only they say they are for information only. The
evidence beside them still shows, the environment rules' weak signs (which help name the agent) and the checks of
published IP ranges among it.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api_client import Client, contract_problems  # noqa: E402
from test_api_session import OpenedCase  # noqa: E402
from test_judging import SID, T0, clicks  # noqa: E402
from verdict_cases import hit  # noqa: E402
from agentcake.api import reasons as reasons_api, session as session_api  # noqa: E402
from agentcake.detect import env_rules, verdict_text  # noqa: E402

INFORMATION_ONLY = "weak"  # data/reasons.json: the layer of the reasons that never change a classification
TIME_ZONE, COUNTRY = "America/Toronto", "DE"
# each reason kept for information only, as the judge keeps it (detect/weak.py, detect/crawler.py): source, value, facts
KEPT = {
    "crawler.like": ("collector", [], {"signals": ["fixed_interval_visits"], "pages": 3, "every_s": 300}),
    "weak.timezone-country": ("page", TIME_ZONE, {"tz": TIME_ZONE, "country": COUNTRY}),
    "weak.language-country": ("page", ["CA"], {"languages": "en-CA, fr-CA", "country": COUNTRY}),
    "weak.same-address": ("collector", 23, {"n": 23, "hours": 24}),
    "weak.header-order": ("collector", ["user-agent", "accept"], {"browser": "Chrome", "order": "user-agent, accept"}),
    "weak.display-change": ("page", [24, 30], {"depths": "24, 30", "sizes": "1440x900, 1280x800"}),
    "weak.window-jump": ("page", 900, {"px": 900}),
    "weak.rhythm-pauses": ("page", 0.8, {"pct": 80, "seconds": 2}),
}
STATES = ("agent", "human", "unsure", "human_agent")
SAYS = "for information only"
# a reason of the weak layer that is gone (reasons.json had it from 4d9180278 to 62825af27), as a verdict kept it
REMOVED = {"id": "weak.rhythm-no-pause", "layer": "weak", "source": "page", "value": 0.8, "grade": "inferred",
           "tone": "none", "facts": {"pct": 80}, "detail": None,
           "text": "80% of the steps came right after the previous one, as a script runs them. "
                   "A weak signal: it changes nothing."}


def information_only():
    return sorted(rid for rid, entry in verdict_text.reasons()["reasons"].items() if entry["layer"] == INFORMATION_ONLY)


def kept(reason_id):
    source, value, facts = KEPT[reason_id]
    return verdict_text.reason(reason_id, source, value, **facts)


def shown_text(layers):
    return [said for layer in layers for reason in layer["reasons"] for said in (reason["text"], reason["detail"])
            if said]


class ReasonsKeptForInformationOnly(unittest.TestCase):
    def test_each_of_them_is_known_here_and_says_it_changes_nothing(self):
        self.assertEqual(information_only(), sorted(KEPT), "a new reason of the weak layer: add how it is kept")
        for reason_id in KEPT:
            self.assertIn("doesn't change the classification", kept(reason_id)["text"], reason_id)

    def test_only_they_say_they_are_for_information_only(self):
        """The owner's rule follows the words: a reason that says it's for information only is of the weak layer,
        never of another (reasons.json), and no environment rule says so (env_rules.json)."""
        saying = [reason_id for reason_id, entry in verdict_text.reasons()["reasons"].items()
                  if SAYS in " ".join(filter(None, (entry.get("text"), entry.get("detail"))))]
        self.assertEqual(sorted(saying), information_only())
        rules = [rule.id for rule in env_rules.load_rules().rules if SAYS in " ".join(filter(None, (rule.title,
                                                                                                    rule.detail)))]
        self.assertEqual(rules, [])

    def test_no_layer_shows_one_whatever_it_concluded(self):
        reasons = [kept(reason_id) for reason_id in KEPT]
        hidden = {said for reason in reasons for said in (reason["text"], reason["detail"]) if said}
        for state in STATES:
            for turns in (False, True):
                for verdict in ("agent", "human", "bot"):
                    with self.subTest(state=state, turns=turns, verdict=verdict):
                        layers = {name: {"state": state, "leans": "agent", "percent": 90}
                                  for name in ("name", "verify", "environment", "behavior")}
                        shown = reasons_api.layers(json.dumps(layers), json.dumps(reasons), None, turns, verdict)
                        self.assertEqual(hidden & set(shown_text(shown)), set())
                        text = json.dumps(shown)
                        for fact in (TIME_ZONE, "fr-CA", "information only"):
                            self.assertNotIn(fact, text)

    def test_the_summary_never_names_one(self):
        """The page's summary says the reason that decided the verdict (api/session.py: the first in the verdict's
        tone, else the first of the behavior layer); none of these has a tone or that layer, in any version kept."""
        hidden = [kept(reason_id) for reason_id in KEPT]
        texts = [reason["text"] for reason in hidden]
        for verdict, group in (("agent", "agent_only"), ("agent", "human_agent"), ("human", None), ("human", "thin"),
                               ("bot", None)):
            with self.subTest(verdict=verdict, group=group):
                said = session_api.verdict_summary(verdict, group, None, hidden)
                self.assertEqual([text for text in texts if text in said], [])

    def test_the_layers_evidence_beside_them_still_shows(self):
        """Beside them: an environment rule's weak sign (no tone either: it helps name the agent) and a name read from
        a trace, kept under the environment or, by a verdict before it moved there, under name. Both show in the
        environment layer, the trace first, and the name layer shows neither."""
        trace = verdict_text.env_reason(hit("env.ext.closed-shadow-host"))
        tool = verdict_text.reason("name.tool", None, "x", name="Playwright", method="automation-trace")
        hidden = [kept(reason_id) for reason_id in KEPT] + [REMOVED]
        layers = {name: {"state": "agent", "leans": "agent", "percent": 99} for name in ("name", "environment")}
        for kept_under in ("environment", "name"):
            with self.subTest(name_kept_under=kept_under):
                stored = hidden + [dict(tool, layer=kept_under), trace]
                shown = {layer["layer"]: [reason["text"] for reason in layer["reasons"]]
                         for layer in reasons_api.layers(json.dumps(layers), json.dumps(stored))}
                self.assertEqual(trace["tone"], "none")
                self.assertEqual((shown["environment"], shown["name"]), ([trace["text"], tool["text"]], []))

    def test_the_published_ip_range_checks_still_show(self):
        ranges = [verdict_text.reason("verify.ip-range", "collector", "x", operator="OpenAI", name="ChatGPT-User",
                                      range="ChatGPT-User's published range"),
                  verdict_text.reason("verify.ip-bot-range", "collector", "x", operator="Google",
                                      range="Googlebot's published range")]
        for state in ("agent", "bot"):
            with self.subTest(state=state):
                layers = {"verify": {"state": state, "leans": "agent", "percent": 99}}
                shown = reasons_api.layers(json.dumps(layers), json.dumps(ranges + [kept("weak.same-address")]))
                verify = next(layer for layer in shown if layer["layer"] == "verify")
                self.assertEqual([reason["text"] for reason in verify["reasons"]], [r["text"] for r in ranges])


class OnTheSessionPage(OpenedCase):
    """A session uploaded, judged and opened: today's judge keeps a reason for information only (a browser's
    User-Agent on uploads whose headers come in another order: detect/weak.py header-order, in local mode), and the
    page shows none."""

    def stored(self):
        return json.loads(self.row("reasons")[0])

    def test_a_session_judged_today_keeps_them_and_its_page_shows_none(self):
        body = self.opened(clicks(20, T0))
        kept_ids = {reason["id"] for reason in self.stored() if reason["layer"] == INFORMATION_ONLY}
        self.assertIn("weak.header-order", kept_ids, "the judge still keeps them")
        self.assertNotIn(kept("weak.header-order")["text"], shown_text(body["layers"]))
        self.assertNotIn("information only", json.dumps(body))

    def test_a_session_an_earlier_version_kept_them_in_shows_none(self):
        """Its verdict as an earlier version kept it: reasons for information only beside the evidence, one of them of
        an id this release no longer has (which keeps its own words: verdict_text.words); the page shows the evidence
        as it did, and none of them."""
        first = self.opened(clicks(20, T0))
        earlier = [kept(reason_id) for reason_id in ("weak.timezone-country", "weak.language-country",
                                                     "weak.same-address")] + [REMOVED]
        self.con.execute("UPDATE sessions SET reasons=? WHERE id=?", (json.dumps(self.stored() + earlier), SID))
        self.con.commit()
        body = self.opened_again()
        text = json.dumps(body)
        for fact in (TIME_ZONE, "fr-CA", "came right after the previous one", "A weak signal", "information only"):
            self.assertNotIn(fact, text)
        self.assertTrue(shown_text(body["layers"]), "the session has evidence of its own")
        self.assertEqual(shown_text(body["layers"]), shown_text(first["layers"]))

    def opened_again(self):
        answer = Client().get(f"/api/session/{SID}")
        self.assertEqual(answer.status, 200, answer.body)
        self.assertEqual(contract_problems(answer.body, "session"), [])
        return answer.body


if __name__ == "__main__":
    unittest.main()
