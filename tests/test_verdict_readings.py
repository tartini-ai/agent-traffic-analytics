"""A log line's signature kept apart, read both ways (owner list B4, 0.6.5; agentcake/detect/verdict_readings.py).

    python3 -I -m unittest discover -s tests -p test_verdict_readings.py -v      (from the repository root)

A tab whose best Web Bot Auth result is a log line kept apart (maybe another request's) is judged with the line kept
apart, where its signers only disagree (tests/test_signer_elsewhere.py), and with it counted as the visit's own, as
before 0.6.5. It keeps the reading kept apart only where that is no more of an Agent's, in the tab and in the visit its
tabs make (visit_verdict.merge): no agent's side added, no human's side taken away, a Script bot kept and made of an
Agent only, no surer percent of one Agent class. If the judge is not very sure it does not judge an Agent:
keeping a line apart may take Agent evidence away, never add any, to a tab or its visit.
"""
import itertools
import json
import os
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from verdict_cases import (AGENT_RUN, CHROME_LINUX, CHROME_MAC, GOOGLEBOT, HEADLESS, HUMAN_RUN, NOWHERE,  # noqa: E402
                           behavior, declared, evidence, first_address, forged, run, too_little, verified)
from agentcake import visit_verdict  # noqa: E402
from agentcake.detect import verdict, verdict_readings  # noqa: E402

CLOUDFLARE_SIGNER = "web-bot-auth.cloudflare-browser-rendering-085.workers.dev"  # a tool anyone runs (kinds.json)
PROXY_COVERS = '"@authority" "@path" "signature-agent"'  # covers what a proxy may rewrite (verdict.json), and what the
# verifier requires (webbotauth.json required_components_any), so it reaches the invalid-signature check
GOOGLE_AGENT = CHROME_LINUX + " Google-Agent"
GROK = CHROME_LINUX + " GrokAgent/1.0"  # a product driving its own cloud browser (verdict.json "handoff_only")
CLASSES = ("agent", "mixed", "bot", "human", "not_sure", "too_little_data", "excluded")
RANK = {"agent": 3, "mixed": 2, "bot": 1}  # more of an Agent's: a class not here is below them all


def visit(line, where, ua=CHROME_MAC, result=None, address=NOWHERE, server=None):
    """A tab's evidence with the line kept apart ("elsewhere") or counted ("collector")."""
    signatures = dict({where: line}, **({"server": server} if server else {}))
    return evidence(uas=ua, signatures=signatures, behavior_result=result or too_little(), address=address)


def kept_apart_alone(case):
    """The verdict of the reading that keeps the line apart, alone: what B4 gave without choosing."""
    with mock.patch.object(verdict_readings, "of", lambda found: [found]):
        return verdict.decide(case)


def merged(*tabs):
    return visit_verdict.merge((found["class"], bool(found.get("human_run"))) for found in tabs)


class Readings(unittest.TestCase):
    def test_a_visit_without_a_line_kept_apart_is_read_once(self):
        for signatures in ({}, {"collector": verified("chatgpt.com")}, {"server": declared("chatgpt.com")}):
            with self.subTest(signatures=list(signatures)):
                case = evidence(uas=CHROME_MAC, signatures=signatures)
                self.assertEqual(verdict_readings.of(case), [case])
                self.assertIs(verdict_readings.counted_reading(case), case)

    def test_a_line_kept_apart_is_read_kept_apart_then_counted(self):
        line, claim = forged("chatgpt.com"), declared("muse.ai")
        case = evidence(uas=CHROME_MAC, signatures={"elsewhere": line, "server": claim})
        kept, counted = verdict_readings.of(case)
        self.assertIs(kept, case)
        self.assertEqual(counted, dict(case, signatures={"collector": line, "server": claim}))
        self.assertIs(verdict_readings.counted_reading(case)["signatures"]["collector"], line)

    def test_its_signers_are_the_one_it_claims_then_the_one_that_signed(self):
        self.assertEqual(verdict_readings.signers_apart({"elsewhere": forged("chatgpt.com", claimed="api.manus.im")}),
                         ["api.manus.im", "chatgpt.com"])
        self.assertEqual(verdict_readings.signers_apart({"elsewhere": verified("chatgpt.com")}), ["chatgpt.com"])
        self.assertEqual(verdict_readings.signers_apart({"collector": verified("chatgpt.com")}), [])


def checked(state):
    """A verdict's layers with its verification layer's state (verdict.py)."""
    return {"verify": {"state": state}}


def no_address(state):
    """The same where no address was there to check a name against (verdict_identity._verify_layer)."""
    return {"verify": {"state": state, "why": "no_address"}}


def tab(cls, human_run=False, percent=90, **named):
    """A tab's verdict; named: its name (the pages show it as its display_name), verification and name_certainty, or
    the operator and category the pages show without a name."""
    shown = {"display_name": named["name"]} if named.get("name") else {}
    return {"class": cls, "human_run": human_run, "percent": percent, **shown, **named}


class TheChoice(unittest.TestCase):
    def test_the_line_kept_apart_where_it_takes_agent_evidence_away(self):
        for counted, kept in ((tab("agent"), tab("too_little_data")), (tab("agent"), tab("human")),
                              (tab("agent"), tab("mixed", True)), (tab("agent"), tab("bot")),
                              (tab("mixed", True), tab("human")), (tab("mixed", True), tab("not_sure", True)),
                              (tab("agent", percent=99), tab("agent", percent=60)),
                              (tab("bot"), tab("bot", percent=50)), (tab("too_little_data"), tab("human")),
                              (tab("too_little_data", percent=50), tab("human", percent=76)),
                              (tab("agent", percent=90), tab("human", percent=40)),  # of the other side: its class
                              (tab("agent", name="chatgpt", verification="verified"), tab("agent", percent=80)),
                              (tab("agent", percent=99, name="chatgpt"), tab("mixed", True, name="google-agent")),
                              (tab("agent", name="chatgpt", verification="verified", name_certainty="certain"),
                               tab("agent", name="muse", name_certainty="likely")),  # another name, no surer
                              (tab("agent", confidence="certain", layers=checked("agent")),
                               tab("agent", confidence="likely", layers=checked("no_hit"))),
                              (tab("agent", impersonating="googlebot",
                                   reasons=[{"id": "verify.signature-forged", "source": "collector"}]),
                               tab("bot", name="googlebot", verification="self_reported")),  # the line refuted it
                              # a name on a signature a proxy may have broken, refuted by the visit's own address
                              (tab("agent", percent=99, name="cloudflare-browser-run", verification="verified",
                                   layers=checked("agent")),
                               tab("agent", percent=99, impersonating="googlebot", layers=checked("agent"),
                                   reasons=[{"id": "verify.signature-proxy"}, {"id": "verify.ip-mismatch"}])),
                              # or verified by it (Claude's review of the narrowing, #2)
                              (tab("agent", percent=99, name="cloudflare-browser-run", verification="verified",
                                   layers=checked("agent")),
                               tab("agent", percent=99, name="google-agent", verification="verified",
                                   layers=checked("agent"),
                                   reasons=[{"id": "verify.signature-proxy"}, {"id": "verify.ip-range"}])),
                              (tab("agent", layers={"behavior": {"state": "agent"}}),
                               tab("mixed", True, layers={"behavior": {"state": "mixed"}}))):  # an agent seen either
            with self.subTest(counted=counted, kept=kept):
                self.assertIs(verdict_readings.chosen(kept, counted), kept)

    def test_the_line_counted_where_keeping_it_apart_is_more_of_an_agents(self):
        for counted, kept, why in (
                (tab("mixed", True), tab("agent"), "an agent's side without the human's"),
                (tab("human"), tab("mixed", True), "an agent's side added"),
                (tab("human"), tab("too_little_data"), "the human's side gone: beside an agent tab, an Agent visit"),
                (tab("not_sure", True), tab("not_sure"), "the human's run gone"),
                (tab("mixed", True), tab("bot"), "the human's side gone"),
                (tab("bot"), tab("human"), "a Script bot gone"), (tab("bot"), tab("too_little_data"), "the same"),
                (tab("too_little_data"), tab("bot"), "a Script bot made of a Human"),
                (tab("mixed", True, 18), tab("mixed", True, 99), "of one Agent class, surer"),
                (tab("agent", percent=18), tab("mixed", True, 96), "of the agent's side, surer"),
                (tab("human", percent=82), tab("mixed", True, 96),  # a test_verdict_readings_strength case before #38
                 "an agent's side added, by a surer reading: B1's Human 82% for an Agent at 18%"),
                (tab("too_little_data", percent=50), tab("not_sure", percent=25), "of the human's side, less sure"),
                (tab("human", True, 90), tab("human", True, 76), "the same"),
                (tab("agent"), tab("agent", name="claude-chrome", name_certainty="likely"), "a name it lacks"),
                (tab("agent", category="automated"), tab("mixed", True, 80, name="google-agent"),
                 "a name it lacks, of what the pages show alike"),
                (tab("agent", category="automated"), tab("agent", operator="Google", category="infrastructure"),
                 "an operator where it names no one"),
                (tab("agent", name="google-agent", verification="unverifiable", name_certainty="likely"),
                 tab("agent", name="google-agent", verification="verified", name_certainty="certain"), "a name surer"),
                (tab("bot", name="googlebot", verification="self_reported", name_certainty="likely"),
                 tab("bot", percent=99, name="googlebot", verification="verified", name_certainty="certain"),
                 "a Script bot's name surer"),
                (tab("agent", percent=99, confidence="likely"), tab("agent", percent=99, confidence="certain"),
                 "as sure by a percent that stops at 99, surer by its confidence"),
                (tab("human", confidence="possible"), tab("human", confidence="unsure"),
                 "less sure of the person by its confidence"),
                (tab("agent", layers=checked("unsure")), tab("agent", layers=checked("agent")),
                 "a verification the counted reading's line kept it from"),
                (tab("too_little_data", layers=checked("no_hit")), tab("too_little_data", layers=checked("unsure")),
                 "a signature that does not verify where the counted reading has none"),
                (tab("agent", impersonating="googlebot", reasons=[{"id": "verify.ip-mismatch"}]),
                 tab("bot", name="googlebot", verification="self_reported"), "a name its address refutes"),
                (tab("agent", impersonating="googlebot", reasons=[{"id": "verify.signature-forged"}],
                     layers=checked("agent")),
                 tab("bot", name="googlebot", verification="unverifiable", layers=checked("unsure"),
                     reasons=[{"id": "verify.signature-proxy"}]),
                 "a name its own signature a proxy may have broken leaves unchecked, an address there to check it"),
                (tab("agent", impersonating="googlebot", reasons=[{"id": "verify.signature-forged"}],
                     layers=no_address("agent")),
                 tab("bot", name="googlebot", verification="unverifiable", layers=no_address("unsure"),
                     reasons=[{"id": "verify.signature-proxy"}]), "the same with no address to check it"),
                (tab("agent", percent=99, name="cloudflare-browser-run", verification="verified",
                     layers=checked("agent")),
                 tab("bot", name="googlebot", verification="self_reported", layers=checked("unsure"),
                     reasons=[{"id": "verify.signature-proxy"}]), "a name standing on such a signature, whatever"),
                (tab("agent", percent=99, impersonating="googlebot", candidates=[{"name": "googlebot"}],
                     reasons=[{"id": "verify.signature-forged", "source": "server"}]),
                 tab("agent", percent=99, candidates=[{"name": "googlebot"}],
                     reasons=[{"id": "verify.signature-forged", "source": "server"}, {"id": "name.disagree"}]),
                 "a name the visit's own signature refutes"),
                (tab("agent", percent=99, layers={"behavior": {"state": "unsure"}}),
                 tab("mixed", True, 99, layers={"behavior": {"state": "mixed"}}),
                 "a behaviour layer that saw both sides where the counted one cannot tell")):
            with self.subTest(why):
                self.assertIs(verdict_readings.chosen(kept, counted), counted)

    def test_no_visit_is_more_of_an_agents_whatever_its_other_tabs(self):
        """Every pair of readings a tab can have, beside every set of up to two other tabs: the visit merged with the
        tab's chosen verdict is no more of an Agent's than with the counted one, a Script bot visit stays one, and so
        does the tab itself."""
        tabs = [tab(cls, ran, percent) for cls in CLASSES for ran in (False, True) for percent in (20, 90)]
        others = [(cls, ran) for cls in CLASSES + (None,) for ran in (False, True)]
        kept_somewhere = 0
        for counted, kept in itertools.product(tabs, tabs):
            found = verdict_readings.chosen(kept, counted)
            kept_somewhere += found is kept and kept != counted
            self.assertLessEqual(RANK.get(found["class"], 0), RANK.get(counted["class"], 0), (counted, kept))
            self.assertTrue(counted["class"] != "bot" or found["class"] == "bot", (counted, kept))
            for n in range(3):
                for siblings in itertools.combinations_with_replacement(others, n):
                    before = visit_verdict.merge(list(siblings) + [(counted["class"], counted["human_run"])])
                    after = visit_verdict.merge(list(siblings) + [(found["class"], found["human_run"])])
                    self.assertLessEqual(RANK.get(after, 0), RANK.get(before, 0), (counted, kept, siblings))
                    self.assertTrue(before != "bot" or after == "bot", (counted, kept, siblings))
        self.assertGreater(kept_somewhere, 100)


class APersonsPartStays(unittest.TestCase):
    """Where counting the line kept a person's run theirs (Human + agent), keeping it apart alone gave the run to an
    agent (the coordinator's review of B4): the tab keeps the verdict of the line counted, as before."""

    def assert_stays(self, line, ua, result=None, address=NOWHERE):
        result = result or behavior("human", HUMAN_RUN)
        apart, counted = visit(line, "elsewhere", ua, result, address), visit(line, "collector", ua, result, address)
        self.assertEqual(verdict.decide(counted)["class"], "mixed")
        self.assertEqual(verdict.decide(apart), verdict.decide(counted))
        return kept_apart_alone(apart)

    def test_in_a_cloud_browser_whose_product_only_hands_off(self):
        """Kept apart, the line no longer names the tool anyone runs it was signed for, and Grok's own cloud browser
        leaves a person nothing to act on but a hand-off."""
        self.assertEqual(self.assert_stays(forged(CLOUDFLARE_SIGNER, covers=PROXY_COVERS), GROK)["class"], "agent")

    def test_in_a_tool_anyone_runs(self):
        """Kept apart, the line names no agent, and a headless browser no name backs is hard automation."""
        self.assertEqual(self.assert_stays(verified("chatgpt.com"), HEADLESS)["class"], "agent")

    def test_with_a_name_from_outside_its_published_range(self):
        """Kept apart, the line no longer verifies the name, and the address is outside the name's range."""
        self.assertEqual(self.assert_stays(verified("agent.bot.goog"), GOOGLE_AGENT)["class"], "agent")
        self.assertEqual(self.assert_stays(verified("agent.bot.goog"), GOOGLE_AGENT,
                                           behavior("agent", AGENT_RUN, HUMAN_RUN))["class"], "agent")

    def test_beside_a_crawler_name_from_its_range(self):
        """Kept apart, Googlebot from Google's crawler range is a Script bot: the person's run counts for nothing
        beside another tab's agent, so the visit would be an Agent's (Codex's review, finding 1)."""
        crawler = first_address("google-common-crawlers")
        self.assertEqual(self.assert_stays(verified(CLOUDFLARE_SIGNER), GOOGLEBOT, address=crawler)["class"], "bot")
        tab_found = verdict.decide(visit(verified(CLOUDFLARE_SIGNER), "elsewhere", GOOGLEBOT,
                                         behavior("human", HUMAN_RUN), crawler))
        self.assertEqual(merged(tab_found, {"class": "agent"}), "mixed")


class AScriptBotStays(unittest.TestCase):
    def test_a_crawler_from_its_range_beside_a_claim_the_line_hid(self):
        """Counted, a line declaring an unknown signer is the best result and Googlebot verifies by its range; kept
        apart, the server's Manus claim is read and conflicts with it (Codex's review, finding 2)."""
        crawler = first_address("google-common-crawlers")
        for result in (too_little(), behavior("human", HUMAN_RUN)):
            with self.subTest(result=result["verdict"]):
                case = visit(declared("signer.example"), "elsewhere", GOOGLEBOT, result, crawler,
                             server=declared("api.manus.im"))
                self.assertEqual(verdict.decide(verdict_readings.counted_reading(case))["class"], "bot")
                self.assertNotEqual(kept_apart_alone(case)["class"], "bot")
                self.assertEqual(verdict.decide(case)["class"], "bot")


class AgentEvidenceGoes(unittest.TestCase):
    """What keeping the line apart is for: a signature that may be another request's makes no Agent."""

    def test_another_requests_verified_signature_names_no_agent(self):
        found = verdict.decide(visit(verified("chatgpt.com"), "elsewhere"))
        self.assertEqual(verdict.decide(visit(verified("chatgpt.com"), "collector"))["class"], "agent")
        self.assertEqual((found["class"], found["name"], found["verification"]), ("too_little_data", None, None))

    def test_another_requests_forged_signature_is_no_impersonation(self):
        result = behavior("human", HUMAN_RUN)
        found = verdict.decide(visit(forged("chatgpt.com"), "elsewhere", result=result))
        counted = verdict.decide(visit(forged("chatgpt.com"), "collector", result=result))
        self.assertEqual((counted["class"], counted["verification"]), ("agent", "impersonation"))
        self.assertEqual((found["class"], found["verification"], found["impersonating"]), ("human", None, None))

    def test_a_crawler_from_its_published_range_beside_a_forged_line_is_its_bot(self):
        """Counted, the forged line made Googlebot from Google's crawler range an impersonator; kept apart it is no
        one's, and Googlebot verified by its range is a Script bot, judged without the behaviour model, as a Bot
        known by name always is (Codex's review, finding 6)."""
        crawler = first_address("google-common-crawlers")
        model = dict(behavior("agent", AGENT_RUN), segments=[{"who": "agent", "p": 0.97, "act_t": 1}] * 5)
        case = dict(visit(forged("agent.example"), "elsewhere", GOOGLEBOT, address=crawler), behavior=model)
        found, counted = verdict.decide(case), verdict.decide(verdict_readings.counted_reading(case))
        self.assertEqual((counted["class"], counted["impersonating"]), ("agent", "googlebot"))
        self.assertEqual((found["class"], found["name"], found["verification"]), ("bot", "googlebot", "verified"))
        self.assertEqual(found, kept_apart_alone(dict(case, behavior=None)))  # as a Bot known by name is judged
        self.assertEqual(found["layers"]["behavior"], {"state": "off", "why": "bot", "leans": None, "percent": None})


class ThePercent(unittest.TestCase):
    def test_of_one_agent_class_the_line_counted_checks_the_range_too(self):
        """Google-Agent in its range, a person's run, a proxy-sensitive Google line kept apart that does not verify
        (Codex's review, finding 7: counted, the line left the name unverifiable, at a lower percent than the reading
        kept apart, which the range verifies). Since PR #38 the counted reading checks the line's name by the range
        too: both are Human + agent, verified, at one percent, and the tab keeps the reading kept apart. TheChoice
        keeps the rule (of one Agent class, no surer) with made-up readings."""
        line, result = forged("agent.bot.goog", covers=PROXY_COVERS), behavior("human", HUMAN_RUN)
        case = visit(line, "elsewhere", GOOGLE_AGENT, result, first_address("google-user-triggered-agents"))
        counted, alone = verdict.decide(verdict_readings.counted_reading(case)), kept_apart_alone(case)
        self.assertEqual([(each["class"], each["percent"], each["verification"]) for each in (counted, alone)],
                         [("mixed", 99, "verified")] * 2)
        self.assertNotEqual(counted, alone)
        self.assertEqual(verdict.decide(case), alone)


class AsTheVisitReadsATab(unittest.TestCase):
    """The human's side the choice keeps is the one the visit's merge reads of the tab's stored verdict
    (judging.DETAIL, visit_verdict.tab_verdict), for verdicts decide() gives: this module cannot import
    visit_verdict, which imports verdict.py (Opus's review of B4, #4)."""

    def test_of_every_class_decide_gives(self):
        from agentcake import judging
        crawler = first_address("google-common-crawlers")
        # a person's runs: long enough to count beside an agent's on thin evidence, too short, a long one (verdict_runs)
        thin, short, long = run("human", 61, 64, 3, 0.1), run("human", 61, 63, 2, 0.1), run("human", 61, 120, 15, 0.08)
        cases = {"human": evidence(behavior_result=behavior("human", HUMAN_RUN)),
                 "agent": evidence(behavior_result=behavior("agent", AGENT_RUN)),
                 "mixed": evidence(behavior_result=behavior("agent", AGENT_RUN, long)),
                 "not_sure with a run": evidence(behavior_result=behavior("unsure", AGENT_RUN, thin)),
                 "not_sure without": evidence(behavior_result=behavior("unsure", AGENT_RUN, short)),
                 "too_little_data": evidence(behavior_result=too_little()),
                 "bot": evidence(uas=GOOGLEBOT, address=crawler),
                 "excluded": dict(evidence(), pages=[{"t": 1, "prerendered": True, "shown": False}])}
        read = set()
        for name, case in cases.items():
            found = verdict.decide(case)
            detail = json.dumps({key: found.get(key) for key in judging.DETAIL})
            stored = visit_verdict.tab_verdict(found["class"], judging.OLD_VERDICTS.get(found["class"]), detail)
            read.add(stored)
            with self.subTest(name, found=stored):
                self.assertEqual(verdict_readings._human_side(found),
                                 visit_verdict.merge([stored, ("agent", False)]) == "mixed")
        self.assertEqual({cls for cls, _ in read}, set(CLASSES))
        self.assertLessEqual({("not_sure", True), ("not_sure", False)}, read)


class TheBehaviourModel(unittest.TestCase):
    """It runs unless the counted reading is a Bot known by name, as before: a Script bot stays one either way."""

    def test_it_runs_as_the_counted_reading_needs_it(self):
        crawler = first_address("google-common-crawlers")
        self.assertEqual(verdict.needs_behavior(visit(forged("agent.example"), "elsewhere", GOOGLEBOT,
                                                      address=crawler)), (True, None))
        self.assertEqual(verdict.needs_behavior(visit(declared("signer.example"), "elsewhere", GOOGLEBOT,
                                                      address=crawler, server=declared("api.manus.im"))),
                         (False, "bot"))
        self.assertEqual(verdict.needs_behavior(visit(declared("agent.example"), "elsewhere", GOOGLEBOT,
                                                      address=crawler)), (False, "bot"))


if __name__ == "__main__":
    unittest.main()
