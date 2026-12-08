"""A line kept apart makes no verdict surer and names no more (owner list B4, 0.6.5; Codex's reviews of B4).

    python3 -I -m unittest discover -s tests -p test_verdict_readings_strength.py -v      (from the repository root)

Of one side, the reading kept apart is kept only where it is no surer that an agent acted (confidence.py: a Human's
percent is how sure it is of the person). Of what the pages show (an Agent and a Human + agent show their agent alike,
a Script bot its own), only where it names no one the counted reading does not name, nor the same name surer: a
product, or the operator whose agent range the visit came from (verdict_text.agent_parts; another name no surer is the
visit's own, kept). Each case is one where the line kept apart made the verdict surer of an agent, or named more, while
its class came no closer to Agent. The rest: evidence gives one result of the visit's requests, its own or a line kept
apart, and evidence made by hand that gives both is refused (which storage keeps of equals turns on which came first);
a line kept apart disagrees only with a name the visit claims; rule 0 comes first; a Bot known by name is judged
without the behaviour model on every path.
"""
import itertools
import os
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from verdict_cases import (AGENT_RUN, ANTIGRAVITY, CHROME_LINUX, CHROME_MAC, GOOGLEBOT, HUMAN_RUN,  # noqa: E402
                           MANUS, NOWHERE, behavior, declared, evidence, first_address, forged, hit, run,
                           too_little, verified)
from agentcake.detect import verdict, verdict_identity, verdict_readings, webbotauth  # noqa: E402
from agentcake.detect.verdict_text import agent_parts  # noqa: E402

PROXY_COVERS = '"@authority" "@path" "signature-agent"'  # what the verifier requires, and what a proxy may rewrite
GROK_SIGNER = "cursorusercontent.com"  # Grok Bot's Cursor-hosted computers (signers.json)
GOOGLE_AGENT = CHROME_LINUX + " Google-Agent"


def visit(line, ua=CHROME_MAC, result=None, address=NOWHERE, server=None, hits=(), where="elsewhere"):
    signatures = dict({where: line}, **({"server": server} if server else {}))
    return evidence(uas=ua, signatures=signatures, behavior_result=result or too_little(), address=address,
                    hits=[hit(found) for found in hits])


def readings(case):
    """(the counted reading's verdict, the reading kept apart's alone, the verdict the tab keeps)."""
    counted = verdict.decide(verdict_readings.counted_reading(case))
    with mock.patch.object(verdict_readings, "of", lambda found: [found]):
        alone = verdict.decide(case)
    return counted, alone, verdict.decide(case)


def brief(found, *fields):
    return tuple(found.get(name) for name in ("class", "percent") + fields)


class OfOneSideNoSurer(unittest.TestCase):
    def test_a_person_on_limited_evidence(self):
        """Antigravity, whose brand is Chromium's only, an unknown signer's line kept apart and a server token saying
        Manus: counted, the line hides the token; kept apart, the token conflicts and the brand is left a soft trace
        alone, which the environment layer shows (neither has a percent: both are on limited evidence)."""
        case = visit(declared("signer.example"), ANTIGRAVITY, server=declared("api.manus.im"),
                     hits=("env.auto.chromium-only-brand",))
        counted, alone, found = readings(case)
        self.assertEqual((brief(counted), brief(alone)), (("too_little_data", None), ("not_sure", None)))
        self.assertEqual([one["layers"]["environment"]["state"] for one in (counted, alone)], ["no_hit", "unsure"])
        self.assertEqual(found, counted)

    def test_a_person(self):
        case = visit(declared("signer.example"), ANTIGRAVITY, behavior("human", HUMAN_RUN),
                     server=declared("api.manus.im"), hits=("env.auto.chromium-only-brand",))
        counted, alone, found = readings(case)
        self.assertEqual((brief(counted), brief(alone)), (("human", 50), ("human", 50)))
        self.assertEqual([one["layers"]["environment"]["state"] for one in (counted, alone)], ["no_hit", "unsure"])
        self.assertEqual(found, counted)

    def test_an_agents_side(self):
        """Chrome in Google's agent range, a person's long run the model scores near even, a proxy-sensitive Grok line
        kept apart: Agent 87% counted, Human + agent 99% kept apart."""
        result = dict(behavior("human", HUMAN_RUN), segments=[{"who": "human", "p": 0.3, "act_t": 1000 * k}
                                                              for k in range(15)])
        case = dict(visit(forged(GROK_SIGNER, covers=PROXY_COVERS), CHROME_LINUX,
                          address=first_address("google-user-triggered-agents")), behavior=result)
        counted, alone, found = readings(case)
        self.assertEqual((brief(counted), brief(alone)), (("agent", 87), ("mixed", 99)))
        self.assertEqual(found, counted)

    def test_an_agents_side_a_persons_run_outweighs(self):
        """The same visit, the run scored as a person's: counted, Grok's own cloud computer made it an Agent at 18%,
        so a Human at 82% (verdict.py rule 9); kept apart, Human + agent at 96%, more of an agent's: the counted
        reading is kept."""
        result = dict(behavior("human", HUMAN_RUN), segments=[{"who": "human", "p": 0.002, "act_t": 1000 * k}
                                                              for k in range(15)])
        case = dict(visit(forged(GROK_SIGNER, covers=PROXY_COVERS), CHROME_LINUX,
                          address=first_address("google-user-triggered-agents")), behavior=result)
        counted, alone, found = readings(case)
        self.assertEqual((brief(counted), brief(alone)), (("human", 82), ("mixed", 96)))
        self.assertEqual(found, counted)


class OfOneClassNamesNoMore(unittest.TestCase):
    def test_the_same_name_surer(self):
        """Google-Agent in its range with webdriver: a proxy-sensitive Google line counted leaves its name
        unverifiable; kept apart, the range verifies it."""
        case = visit(forged("agent.bot.goog", covers=PROXY_COVERS), GOOGLE_AGENT,
                     address=first_address("google-user-triggered-agents"), hits=("env.auto.webdriver",))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "name", "verification"), ("agent", 99, "google-agent", "unverifiable"))
        self.assertEqual(brief(alone, "name", "verification"), ("agent", 99, "google-agent", "verified"))
        self.assertEqual(found, counted)

    def test_a_name_it_lacks(self):
        """Chrome with webdriver and a closed shadow host: an unknown signer's line counted keeps the weak trace from
        naming a product; kept apart, it names Claude in Chrome."""
        case = visit(declared("signer.example"), hits=("env.auto.webdriver", "env.ext.closed-shadow-host"))
        counted, alone, found = readings(case)
        self.assertEqual((brief(counted, "name"), brief(alone, "name")),
                         (("agent", 99, None), ("agent", 99, "claude-chrome")))
        self.assertEqual(found, counted)

    def test_another_name_no_surer_is_the_visits_own(self):
        """Chrome with Muse's product trace and a line kept apart verified by ChatGPT's key: counted, the tab is
        ChatGPT's, verified; kept apart, it is Muse's by the visit's own trace, likely: no surer, so kept."""
        case = visit(verified("chatgpt.com"), hits=("env.product.muse",))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "name", "verification"), ("agent", 99, "chatgpt", "verified"))
        self.assertEqual(brief(alone, "name", "verification"), ("agent", 99, "muse", None))
        self.assertEqual(found, alone)

    def test_a_script_bots_name_surer(self):
        case = visit(forged("signer.example", covers=PROXY_COVERS), GOOGLEBOT,
                     address=first_address("google-common-crawlers"))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "verification"), ("bot", 90, "self_reported"))
        self.assertEqual(brief(alone, "verification"), ("bot", 99, "verified"))
        self.assertEqual(found, counted)


class OfWhatThePagesShowNamesNoMore(unittest.TestCase):
    """An Agent and a Human + agent show their agent alike (api.json: both are the pages' verdict "agent"), so a tab's
    move from one to the other names in its visit what it names (Codex's third review of B4)."""

    def test_a_verified_name_where_the_counted_reading_refuted_the_claim(self):
        """Google-Agent in its agent range, a person's long run, a line kept apart signed for Google but not verifying:
        counted, an Agent claiming Google-Agent falsely, Unnamed; kept apart, Human + agent by Google-Agent, verified,
        which its visit beside a Human tab would name."""
        case = visit(forged("agent.bot.goog"), GOOGLE_AGENT, behavior("human", HUMAN_RUN),
                     address=first_address("google-user-triggered-agents"))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "impersonating"), ("agent", 99, "google-agent"))
        self.assertEqual(agent_parts(counted).name or agent_parts(counted).operator, None)
        self.assertEqual(brief(alone, "name", "verification"), ("mixed", 99, "google-agent", "verified"))
        self.assertEqual(found, counted)

    def test_an_operator_where_the_counted_reading_names_no_one(self):
        """Chrome with few actions from Google's agent range and the same line: Unnamed counted, Google kept apart."""
        case = visit(forged("agent.bot.goog"), CHROME_MAC, address=first_address("google-user-triggered-agents"))
        counted, alone, found = readings(case)
        self.assertEqual((agent_parts(counted).operator, agent_parts(alone).operator), (None, "Google"))
        self.assertEqual((counted["class"], alone["class"]), ("agent", "agent"))
        self.assertEqual(found, counted)

    def test_issue_34_is_no_worse(self):
        """Google-Agent outside its ranges, a person's run, a line kept apart verified by a signer no product lists and
        a server token signed for Google that a proxy may have broken (made by hand: storage keeps a claim only there).
        Counted, the address refutes the claim (verify.ip-mismatch). Kept apart, the signature that does not verify
        checks no range (issue #34) and Google-Agent is named: the counted reading is kept."""
        case = visit(verified("agent.example"), GOOGLE_AGENT, behavior("human", HUMAN_RUN),
                     server=forged("agent.bot.goog", covers=PROXY_COVERS))
        counted, alone, found = readings(case)
        self.assertIn("verify.ip-mismatch", [item["id"] for item in counted["reasons"]])
        self.assertEqual(brief(alone, "name", "verification"), ("mixed", 90, "google-agent", "unverifiable"))
        self.assertEqual(found, counted)


class NoSurerBehindThePercent(unittest.TestCase):
    """A percent stops at 99: the confidence and the verification layer show what it no longer can (Codex's fourth
    review of B4, #4)."""

    def test_an_agent_range_the_counted_reading_did_not_check(self):
        """Muse's trace from Google's agent range and a line kept apart, signed by a signer no product lists with a
        signature a proxy may have broken. Counted, that signature checks no range (issue #34): Agent · Muse 99,
        likely, the verification layer unsure. Kept apart, the address is in the range: certain, the layer an
        Agent's. The counted reading is kept."""
        case = evidence(uas=CHROME_LINUX, platform="Linux x86_64", hits=[hit("env.product.muse")],
                        address=first_address("google-user-triggered-agents"), behavior_result=too_little(),
                        signatures={"elsewhere": forged("signer.example", covers=PROXY_COVERS)})
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "name", "confidence"), ("agent", 99, "muse", "likely"))
        self.assertEqual(brief(alone, "name", "confidence"), ("agent", 99, "muse", "certain"))
        self.assertEqual([each["layers"]["verify"]["state"] for each in (counted, alone)], ["unsure", "agent"])
        self.assertEqual(found, counted)


class AnAddressThatRefutes(unittest.TestCase):
    """Where the counted reading unmasks a name the visit claims kept apart too (the name it gives, or another it
    outranks) and the reading kept apart does not, the counted reading is kept when it found it by the visit's own
    address (Codex's fourth review of B4, #5; its fifth, #5: a claim another name outranks). A reading kept apart that
    lets a name stand on the visit's own signature that a proxy may have broken is never kept: such a signature checks
    no range (issue #34), which B4 must not make worse (Opus's review, #1; Codex's sixth review, #2)."""

    def test_googlebot_from_outside_its_ranges(self):
        """A line kept apart verified by a signer no product lists and a server token from another such signer that a
        proxy may have broken (made by hand: storage keeps a claim only there)."""
        case = visit(verified("agent.example"), GOOGLEBOT, server=forged("other.example", covers=PROXY_COVERS))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "verification", "impersonating"), ("agent", 99, "impersonation", "googlebot"))
        self.assertIn("verify.ip-mismatch", [item["id"] for item in counted["reasons"]])
        self.assertEqual(brief(alone, "name", "verification"), ("bot", 90, "googlebot", "self_reported"))
        self.assertEqual(found, counted)

    def test_googlebot_from_outside_its_ranges_with_a_line_that_does_not_verify(self):
        """The same with the line kept apart not verifying (made by hand). Counted, the line's signature unmasks
        Googlebot, checking no range either; kept apart, the server token lets Googlebot stand unchecked (Opus's
        review of B4, #1)."""
        case = visit(forged("agent.example"), GOOGLEBOT, server=forged("other.example", covers=PROXY_COVERS))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "verification", "impersonating"), ("agent", 99, "impersonation", "googlebot"))
        self.assertEqual(brief(alone, "name"), ("bot", 90, "googlebot"))
        self.assertIn("verify.signature-proxy", [item["id"] for item in alone["reasons"]])
        self.assertEqual(found, counted)

    def test_also_where_no_address_was_there_to_check(self):
        """The same with no address: the reading kept apart still lets Googlebot stand on the server token, which is
        never kept (Codex's sixth review of B4, #2: tests/test_verdict_readings_own.py)."""
        case = visit(forged("agent.example"), GOOGLEBOT, server=forged("other.example", covers=PROXY_COVERS),
                     address=None)
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "verification"), ("agent", 99, "impersonation"))
        self.assertEqual(brief(alone, "name"), ("bot", 90, "googlebot"))
        self.assertEqual(found, counted)

    def test_a_claim_another_name_outranks(self):
        """Google-Agent outside its ranges with Muse's trace, the same line and a server token (made by hand). Both
        readings give Agent · Muse 99; counted, the address refutes the User-Agent's claim; kept apart, no range is
        checked and the refutation is lost."""
        case = visit(verified("agent.example"), GOOGLE_AGENT, hits=("env.product.muse",),
                     server=forged("other.example", covers=PROXY_COVERS))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "name", "impersonating"), ("agent", 99, "muse", "google-agent"))
        self.assertEqual(brief(alone, "name", "impersonating"), ("agent", 99, "muse", None))
        self.assertEqual(found, counted)

    def test_not_where_the_line_alone_refuted_the_name(self):
        """Googlebot with no address and a line kept apart that does not verify, by a signer no product lists:
        counted, the line's signature makes the visit an impersonation of Googlebot; kept apart, Googlebot names
        itself (a Script bot), as B4 means."""
        case = visit(forged("signer.example"), GOOGLEBOT, address=None)
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "verification"), ("agent", 99, "impersonation"))
        self.assertEqual(brief(found, "name", "verification"), ("bot", 90, "googlebot", "self_reported"))
        self.assertEqual(found, alone)

    def test_not_a_name_the_line_alone_claims(self):
        """Chrome and a line kept apart claiming Google-Agent: counted, the address refutes the line's claim; kept
        apart the visit claims nothing."""
        case = visit(declared("agent.bot.goog"), CHROME_MAC)
        counted, alone, found = readings(case)
        self.assertIn("verify.ip-mismatch", [item["id"] for item in counted["reasons"]])
        self.assertEqual((counted["class"], found["class"]), ("agent", "too_little_data"))
        self.assertEqual(found, alone)


class NoLayerSurer(unittest.TestCase):
    """Each of the interface's four layers shows a state of its own (an Agent's, unsure, no hit): the reading kept apart
    is kept only where none is surer of an agent than the counted reading's, whatever the percent shows (Codex's fifth
    review of B4, #3)."""

    def test_the_name_layer_a_server_token_fills(self):
        """Chrome with Muse's trace, a server token claiming Manus and a line kept apart claiming a signer no product
        lists. Counted, the two claims disagree and the name layer has no hit; kept apart, Manus's claim stands alone
        and the name layer is an Agent's. Both Agent · Muse 99: the counted reading is kept."""
        case = visit(declared("agent.example"), hits=("env.product.muse",), server=declared("api.manus.im"))
        counted, alone, found = readings(case)
        self.assertEqual([brief(each, "name") for each in (counted, alone)], [("agent", 99, "muse")] * 2)
        self.assertEqual([each["layers"]["name"]["state"] for each in (counted, alone)], ["no_hit", "agent"])
        self.assertEqual(found, counted)


class OneResultOfTheRequests(unittest.TestCase):
    """Storage gives one result of the visit's requests: the best, the first of equals, under "collector" when it is
    the visit's own and "elsewhere" when it is a line kept apart (evidence._signatures). A dict of both cannot say which
    came first, which the first of equals turns on, so it is refused."""

    def test_both_are_refused(self):
        """Manus with its own Manus claim and a line kept apart claiming ChatGPT: storage gives the Agent Manus when
        the visit's own came first, Too little data when the line did (Codex's third review)."""
        case = evidence(uas=MANUS, signatures={"collector": declared("api.manus.im"),
                                               "elsewhere": declared("chatgpt.com")}, behavior_result=too_little())
        for judged in (verdict.decide, verdict.needs_behavior):
            with self.subTest(judged=judged.__name__), self.assertRaises(ValueError):
                judged(case)

    def test_rule_zero_comes_first(self):
        """Every page prerendered and never shown: excluded before any result is read, as before B4, even of both and
        with an outcome no release writes."""
        unheard = webbotauth.Verification("unheard-of", "x", "chatgpt.com", "key-1", "sig1", "signature-agent",
                                          "chatgpt.com", {})
        case = dict(evidence(signatures={"collector": declared("api.manus.im"), "elsewhere": unheard}),
                    pages=[{"t": 1, "prerendered": True, "shown": False}])
        self.assertEqual(verdict.decide(case)["class"], "excluded")
        self.assertEqual(verdict.needs_behavior(case), (False, "excluded"))


class OnlyAClaimIsRefuted(unittest.TestCase):
    def test_a_line_kept_apart_with_no_name_claimed_changes_nothing(self):
        """A line verified by ChatGPT's key whose Signature-Agent, not covered, claims Manus: kept apart, its two
        signers disagree with each other, not with the visit, which claims no name."""
        line = webbotauth.Verification(webbotauth.VERIFIED, "verified-by-key", "chatgpt.com", "key-1", "sig1",
                                       webbotauth.BY_KEY, "api.manus.im", {"covers": '"@authority"'})
        case = visit(line, result=behavior("human", HUMAN_RUN))
        self.assertEqual([item["id"] for item in verdict_identity.identify(case).reasons
                          if item["id"] == "name.disagree"], [])
        _, alone, _ = readings(case)
        self.assertEqual(alone, verdict.decide(dict(case, signatures={})))


    def test_a_line_kept_apart_is_otherwise_unread(self):
        """A visit that claims no name, from an address in no range and from none, with a line kept apart that
        declares, does not verify (also where a proxy may have broken it) or verifies, a product's or no product's:
        kept apart, the whole verdict is the visit's with no signature at all, whatever its behaviour (Opus's review
        of B4, #3)."""
        lines = [make(signer) for signer in ("chatgpt.com", "agent.example") for make in (
            declared, forged, lambda signer: forged(signer, covers=PROXY_COVERS), verified)]
        results = (too_little(), behavior("human", HUMAN_RUN), behavior("agent", AGENT_RUN),
                   behavior("agent", AGENT_RUN, run("human", 61, 120, 15, 0.08)))
        for line, result, address in itertools.product(lines, results, (NOWHERE, None)):
            case = visit(line, result=result, address=address)
            with self.subTest(line=line, result=result["verdict"], address=address):
                _, alone, _ = readings(case)
                self.assertEqual(alone, verdict.decide(dict(case, signatures={})))


class RuleZeroFirst(unittest.TestCase):
    def test_a_visit_with_no_page_left_reads_no_signature(self):
        """Every page prerendered and never shown: excluded before any identity is read, the line kept apart as
        the line counted (a stored result read there may lack a field)."""
        case = dict(visit(forged("agent.bot.goog", covers=PROXY_COVERS)),
                    pages=[{"t": 1, "prerendered": True, "shown": False}])
        with mock.patch.object(verdict_identity, "identify", side_effect=AssertionError("an identity was read")):
            self.assertEqual(verdict.decide(case)["class"], "excluded")


class ABotByNameOnEveryPath(unittest.TestCase):
    def test_a_bot_with_a_behaviour_result_is_judged_without_it(self):
        """The evaluation keeps the behaviour result of the whole evidence and takes halves away: a Googlebot judged
        from its page half alone is judged as a Bot known by name always is."""
        model = dict(behavior("agent", AGENT_RUN), segments=[{"who": "agent", "p": 0.97, "act_t": 1}] * 5)
        case = dict(evidence(uas=GOOGLEBOT, address=first_address("google-common-crawlers")), behavior=model)
        found = verdict.decide(case)
        self.assertEqual(found["class"], "bot")
        self.assertEqual(found, verdict.decide(dict(case, behavior=None)))


if __name__ == "__main__":
    unittest.main()
