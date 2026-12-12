"""Who a session says it is, and whether that holds (agentcake.detect.verdict_identity).

    python3 -I -m unittest discover -s tests -v      (from the repository root)

The name layer reads the User-Agent of each half, navigator.platform and Signature-Agent against the bundled lists;
a tool anyone can run (HeadlessChrome, curl) names no product, and names that disagree name none. The verification
layer: a verified signature or the operator's published range verifies; a name that a range could verify, seen from
outside it, is impersonation, and so is a signature that does not verify, unless it covers what a proxy may rewrite:
its name is then checked against the published ranges as if nothing were signed; a missing or expired key, local mode
or no address leave the name self-reported.
"""
import dataclasses, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from test_lists_overlap import exclusive_address, shared_address  # noqa: E402
from verdict_cases import (CHATGPT_USER, CHROME_MAC, GOOGLEBOT, HEADLESS, MANUS, declared, evidence,  # noqa: E402
                           first_address, forged, verified)
import cake_home  # noqa: E402
import long_input  # noqa: E402
from agentcake.detect import lists, shapes, verdict, verdict_identity, webbotauth  # noqa: E402

PAGES = 50_000  # page views of one session, each with a User-Agent of its own (a session may keep 200,000 records)
BIG = 2 ** 61 - 1  # a whole number far beyond what a JavaScript number holds exactly

GPTBOT = "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; GPTBot/1.1; +https://openai.com/gptbot"
OAI_SEARCHBOT = ("Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; OAI-SearchBot/1.0; "
                 "+https://openai.com/searchbot")
GOOGLE_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko; compatible; Google-Agent; "
                "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent) Chrome/157.0.0.0 "
                "Safari/537.36")
GOOGLE_SIGNER = "agent.bot.goog"
GOOGLE_RANGE = "google-user-triggered-agents"  # the range Google publishes for Google-Agent (ip_ranges.json)
PROXY_COVERS = '"@target-uri" "@method" "signature-agent";key="g"'  # @target-uri: a proxy may rewrite it


def identify(**kwargs):
    return verdict_identity.identify(evidence(**kwargs))


def reason_ids(identity):
    return [r["id"] for r in identity.reasons]


def find_reason(identity, reason_id):
    return next(r for r in identity.reasons if r["id"] == reason_id)


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class FromSignals(unittest.TestCase):

    def test_nothing_recorded_gives_no_claims(self):
        self.assertEqual(verdict_identity.claims_from_signals({}),
                         {"user_agents": {"page": [], "collector": [], "server": []}, "platform": None})

    def test_each_value_is_kept_once_in_order(self):
        self.assertEqual(shapes.distinct(["b", "a", "b", 1, 1.0, True, [1], [1], {"x": 1}, {"x": 1}]),
                         ["b", "a", 1, [1], {"x": 1}])
        pages = [{"env": {"userAgent": ua}} for ua in ("b", "", "a", "b", 7)]
        self.assertEqual(verdict_identity.claims_from_signals({"pages": pages})["user_agents"]["page"], ["b", "a"])

    def test_claims_are_read_in_bounded_time_on_long_input(self):
        # each page view with a User-Agent of its own, and as many with a number or a list in its place
        agents = [f"{CHROME_MAC} {index}" for index in range(PAGES)]
        pages = [{"env": {"userAgent": value}} for index, agent in enumerate(agents)
                 for value in (agent, BIG * index if index % 2 else [index])]
        claims, took = long_input.seconds(verdict_identity.claims_from_signals, {"pages": pages})
        self.assertEqual(claims["user_agents"]["page"], agents)
        self.assertLess(took, long_input.LONG_INPUT_S)


class Names(unittest.TestCase):
    def test_declared_agent_without_a_range_is_self_reported(self):
        found = identify(uas=MANUS)
        self.assertEqual((found.entry["id"], found.status, found.evidence), ("manus", "self_reported", ("declared",)))
        self.assertIn("verify.no-range", reason_ids(found))

    def test_tool_anyone_can_run_names_no_product(self):
        found = identify(mode="local", uas=HEADLESS)
        self.assertIsNone(found.entry)
        self.assertEqual([entry["id"] for entry in found.generic], ["headlesschrome"])
        self.assertIn("name.ua-generic", reason_ids(found))

    def test_names_that_disagree_name_none(self):
        found = identify(mode="local", uas={"page": [MANUS], "collector": [], "server": [CHATGPT_USER]})
        self.assertIsNone(found.entry)
        self.assertIn("name.disagree", reason_ids(found))

    def test_platform_claim_is_read(self):
        found = identify(mode="local", platform="Cloudflare Workers")
        self.assertEqual([entry["id"] for entry in found.generic], ["cloudflare-browser-run"])
        self.assertIn("name.platform", reason_ids(found))

    def test_forged_user_agent_shape_is_a_weak_reason_given_once(self):
        found = identify(mode="local", uas="Mozlila/5.0 (Windows NT 10.0) Chrome/157.0.0.0 Safari/537.36")
        self.assertEqual(reason_ids(found).count("name.ua-hint"), 1)

    def test_plain_browser_declares_nothing(self):
        found = identify(uas=CHROME_MAC)
        self.assertEqual((found.entry, found.status, found.generic, found.impersonating), (None, None, (), None))


class Verifying(unittest.TestCase):
    def test_signature_verified_names_the_signer(self):
        found = identify(signatures={"collector": verified("chatgpt.com")})
        self.assertEqual((found.entry["id"], found.status, found.via, found.evidence),
                         ("chatgpt", "verified", "signature", ("signature",)))

    def test_signature_that_does_not_verify_is_impersonation(self):
        found = identify(signatures={"collector": forged("chatgpt.com")})
        self.assertEqual((found.entry, found.status, found.impersonating["id"]), (None, "impersonation", "chatgpt"))

    def test_proxy_rewritable_component_makes_it_unverifiable(self):
        sig = forged("chatgpt.com", covers='"@authority" "@path" "signature-agent"')
        found = identify(signatures={"collector": sig})
        self.assertEqual((found.entry["id"], found.status, found.impersonating), ("chatgpt", "unverifiable", None))

    def test_unverifiable_signature_leaves_the_published_range_to_verify(self):
        unverifiable = {"collector": forged(GOOGLE_SIGNER, covers=PROXY_COVERS)}
        for uas in (GOOGLE_AGENT, CHROME_MAC):  # named by the User-Agent too, or by Signature-Agent alone
            with self.subTest(uas):
                found = identify(uas=uas, address=first_address(GOOGLE_RANGE), signatures=unverifiable)
                self.assertEqual((found.entry["id"], found.status, found.via, found.evidence, found.impersonating),
                                 ("google-agent", "verified", "ip", ("ip_range",), None))
                self.assertEqual(reason_ids(found)[-2:], ["verify.signature-proxy", "verify.ip-range"])
                self.assertEqual(found.verify_layer, {"state": "agent"})
        forgery = identify(uas=GOOGLE_AGENT, address=first_address(GOOGLE_RANGE),
                           signatures={"collector": forged(GOOGLE_SIGNER)})  # covers nothing a proxy rewrites
        self.assertEqual((forgery.entry, forgery.status, forgery.impersonating["id"]),
                         (None, "impersonation", "google-agent"))
        self.assertNotIn("verify.ip-range", reason_ids(forgery))

    def test_unverifiable_signature_outside_the_published_range_is_impersonation(self):
        unverifiable = {"collector": forged(GOOGLE_SIGNER, covers=PROXY_COVERS)}
        for uas in (GOOGLE_AGENT, CHROME_MAC):
            with self.subTest(uas):
                found = identify(uas=uas, signatures=unverifiable)
                self.assertEqual((found.entry, found.status, found.impersonating["id"], found.evidence),
                                 (None, "impersonation", "google-agent", ("impersonation",)))
                self.assertEqual(reason_ids(found)[-2:], ["verify.signature-proxy", "verify.ip-mismatch"])
        signed = identify(uas=GOOGLE_AGENT, signatures={"collector": verified(GOOGLE_SIGNER)})  # a signature that holds
        self.assertEqual((signed.entry["id"], signed.status, signed.via), ("google-agent", "verified", "signature"))

    def test_unverifiable_signature_with_no_address_to_check_stays_unverifiable(self):
        unverifiable = {"collector": forged(GOOGLE_SIGNER, covers=PROXY_COVERS)}
        for why, case in (("verify.no-address", {"address": None}), ("verify.local", {"mode": "local"})):
            with self.subTest(why):
                found = identify(uas=GOOGLE_AGENT, signatures=unverifiable, **case)
                self.assertEqual((found.entry["id"], found.status, found.impersonating, found.evidence),
                                 ("google-agent", "unverifiable", None, ("declared",)))
                self.assertEqual(reason_ids(found)[-2:], ["verify.signature-proxy", why])

    def test_verdict_decide_names_an_agent_verified_by_its_range_after_an_unverifiable_signature(self):
        signatures = {"collector": forged(GOOGLE_SIGNER, covers=PROXY_COVERS)}
        inside = verdict.decide(evidence(uas=GOOGLE_AGENT, platform="Linux x86_64", signatures=signatures,
                                         address=first_address(GOOGLE_RANGE)))
        self.assertEqual((inside["class"], inside["name"], inside["verification"], inside["confidence"],
                          inside["impersonating"]), ("agent", "google-agent", "verified", "certain", None))
        outside = verdict.decide(evidence(uas=GOOGLE_AGENT, platform="Linux x86_64", signatures=signatures))
        self.assertEqual((outside["class"], outside["name"], outside["verification"], outside["impersonating"]),
                         ("agent", None, "impersonation", "google-agent"))
        proxy_note = next(r for r in outside["reasons"] if r["id"] == "verify.signature-proxy")
        self.assertNotIn("isn't marked as impersonation", proxy_note["text"])  # the range marks this one

    def test_missing_key_is_self_reported(self):
        found = identify(signatures={"server": declared("chatgpt.com")})
        self.assertEqual((found.entry["id"], found.status, found.impersonating), ("chatgpt", "self_reported", None))

    def test_unknown_signer_is_named_in_the_reasons_only(self):
        found = identify(signatures={"collector": declared("signer.example", code="unknown-signer")})
        self.assertIsNone(found.entry)
        self.assertIn("name.unknown-signer", reason_ids(found))

    def test_signature_naming_no_signer_says_why_and_names_no_one(self):
        incomplete = dataclasses.replace(declared("chatgpt.com", code="incomplete"), signer=None, claimed=None,
                                         facts={"missing": "created"})
        found = identify(signatures={"collector": incomplete})
        self.assertEqual((found.entry, found.status), (None, None))
        self.assertEqual(reason_ids(found), ["verify.signature"])
        self.assertNotIn("unknown", found.reasons[0]["text"])

    def test_signer_mismatch_is_a_reason(self):
        sig = dataclasses.replace(verified("chatgpt.com"), claimed="api.manus.im")
        self.assertIn("name.signer-mismatch", reason_ids(identify(signatures={"collector": sig})))

    def test_published_range_verifies_and_outside_it_is_impersonation(self):
        inside = identify(uas=GOOGLEBOT, address=first_address("google-common-crawlers"))
        self.assertEqual((inside.entry["id"], inside.status, inside.via), ("googlebot", "verified", "ip"))
        outside = identify(uas=GOOGLEBOT)
        self.assertEqual((outside.entry, outside.status, outside.impersonating["id"]),
                         (None, "impersonation", "googlebot"))

    def test_a_verified_signature_holds_from_outside_its_companys_published_ranges(self):
        # docs/agents.md: a name from outside its company's ranges is impersonation unless a signature verifies it
        google_agent = CHROME_MAC + " Google-Agent"
        unsigned = identify(uas=google_agent)  # NOWHERE: in no published range
        self.assertEqual((unsigned.status, unsigned.impersonating["id"]), ("impersonation", "google-agent"))
        signed = identify(uas=google_agent, signatures={"collector": verified("agent.bot.goog")})
        self.assertEqual((signed.entry["id"], signed.status, signed.via), ("google-agent", "verified", "signature"))

    def test_a_signature_over_what_a_proxy_rewrites_leaves_the_name_to_the_ranges_that_confirm_it(self):
        # docs/agents.md: such a mismatch isn't impersonation, and AgentCake then checks the name as it checks a bare
        # Signature-Agent claim, against the ranges that confirm it (the public repository's #38): verified inside them;
        # a plain browser's User-Agent, so the name can only come from Signature-Agent (fourth Codex review)
        inside = first_address("google-user-triggered-agents")
        claim = webbotauth.Verification(webbotauth.DECLARED, "claim-only", claimed="agent.bot.goog")  # no signature
        claimed = identify(uas=CHROME_MAC, address=inside, signatures={"collector": claim})
        self.assertEqual((claimed.entry["id"], claimed.status, claimed.via), ("google-agent", "verified", "ip"))
        rewritten = forged("agent.bot.goog", covers='"@authority" "@path" "signature-agent"')
        found = identify(uas=CHROME_MAC, address=inside, signatures={"collector": rewritten})
        self.assertEqual((found.entry["id"], found.status, found.via), ("google-agent", "verified", "ip"))
        self.assertEqual(reason_ids(found)[-2:], ["verify.signature-proxy", "verify.ip-range"])

    def test_local_mode_and_no_address_cannot_verify(self):
        local = identify(mode="local", uas=GOOGLEBOT)
        self.assertEqual((local.status, local.verify_layer), ("self_reported", {"state": "off", "why": "local"}))
        blind = identify(uas=GOOGLEBOT, address=None)
        self.assertEqual(blind.status, "self_reported")
        self.assertIn("verify.no-address", reason_ids(blind))

    def test_agent_range_without_a_claim_is_infrastructure(self):
        found = identify(address=first_address("openai-chatgpt-user"))
        self.assertIsNone(found.entry)
        self.assertEqual((found.infrastructure["operator"], found.evidence), ("OpenAI", ("ip_range",)))

    def test_candidates_list_every_name_found(self):
        found = identify(uas=CHATGPT_USER, address=first_address("openai-chatgpt-user"))
        methods = {(c["name"], c["layer"], c["method"]) for c in found.candidates}
        self.assertEqual(methods, {("chatgpt-user", "name", "ua"), ("chatgpt-user", "verify", "ip")})


class OverlappingRanges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = lists.current()
        cls.shared_ip = shared_address(cls.snapshot, "openai-searchbot", "openai-gptbot")
        cls.searchbot_only_ip = exclusive_address(cls.snapshot, "openai-searchbot", "openai-gptbot")

    def test_shared_openai_ip_verifies_gptbot_with_gptbot_range(self):
        found = identify(uas=GPTBOT, address=self.shared_ip)
        self.assertEqual((found.entry["id"], found.status, found.via, found.impersonating),
                         ("gptbot", "verified", "ip", None))
        ip_reason = find_reason(found, "verify.ip-range")
        self.assertEqual(ip_reason["value"], "openai-gptbot")
        self.assertEqual((ip_reason["facts"]["range"], ip_reason["facts"]["operator"]), ("OpenAI GPTBot", "OpenAI"))
        candidate = next(c for c in found.candidates if (c["name"], c["method"]) == ("gptbot", "ip"))
        self.assertEqual(candidate["evidence"], {"range": "openai-gptbot"})

    def test_shared_openai_ip_verifies_oai_searchbot_with_searchbot_range(self):
        found = identify(uas=OAI_SEARCHBOT, address=self.shared_ip)
        self.assertEqual((found.entry["id"], found.status, found.via, found.impersonating),
                         ("oai-searchbot", "verified", "ip", None))
        ip_reason = find_reason(found, "verify.ip-range")
        self.assertEqual(ip_reason["value"], "openai-searchbot")
        self.assertEqual((ip_reason["facts"]["range"], ip_reason["facts"]["operator"]),
                         ("OpenAI OAI-SearchBot", "OpenAI"))

    def test_shared_openai_ip_still_flags_unrelated_bot_as_impersonation(self):
        found = identify(uas=GOOGLEBOT, address=self.shared_ip)
        self.assertEqual((found.entry, found.status, found.impersonating["id"]), (None, "impersonation", "googlebot"))

    def test_gptbot_on_non_overlapping_searchbot_ip_is_impersonation(self):
        found = identify(uas=GPTBOT, address=self.searchbot_only_ip)
        self.assertEqual((found.entry, found.status, found.impersonating["id"]), (None, "impersonation", "gptbot"))

    def test_verdict_decide_classifies_shared_ip_gptbot_as_verified_bot(self):
        result = verdict.decide(evidence(uas=GPTBOT, platform="Linux x86_64", address=self.shared_ip))
        self.assertEqual((result["class"], result["name"], result["verification"], result["confidence"],
                          result["impersonating"]), ("bot", "gptbot", "verified", "certain", None))
        ip_reason = next(r for r in result["reasons"] if r["id"] == "verify.ip-range")
        self.assertEqual(ip_reason["value"], "openai-gptbot")

    def test_second_operator_in_overlap_is_cited_in_reason_and_candidate(self):
        net = {
            "range": "Alpha Bot", "range_id": "alpha-bot", "range_kind": "bot", "operator": "Alpha",
            "verifies": ["oai-searchbot", "gptbot"],
            "ranges": [
                {"range": "Alpha Bot", "range_id": "alpha-bot", "range_kind": "bot", "operator": "Alpha",
                 "verifies": ["oai-searchbot"]},
                {"range": "Beta GPTBot", "range_id": "beta-gptbot", "range_kind": "bot", "operator": "Beta",
                 "verifies": ["gptbot"]},
            ],
            "cloud": None, "cdn": None, "relay": None,
        }
        case = dict(evidence(uas=GPTBOT, address=None), network=net)
        found = verdict_identity.identify(case)
        self.assertEqual((found.entry["id"], found.status, found.via), ("gptbot", "verified", "ip"))
        ip_reason = find_reason(found, "verify.ip-range")
        self.assertEqual((ip_reason["value"], ip_reason["facts"]["range"], ip_reason["facts"]["operator"]),
                         ("beta-gptbot", "Beta GPTBot", "Beta"))
        candidate = next(c for c in found.candidates if (c["name"], c["method"]) == ("gptbot", "ip"))
        self.assertEqual(candidate["evidence"], {"range": "beta-gptbot"})

    def test_bot_before_agent_overlap_still_detects_agent_infrastructure(self):
        net = {
            "range": "Example Bot", "range_id": "example-bot", "range_kind": "bot", "operator": "BotOp",
            "verifies": ["oai-searchbot", "chatgpt-user"],
            "ranges": [
                {"range": "Example Bot", "range_id": "example-bot", "range_kind": "bot", "operator": "BotOp",
                 "verifies": ["oai-searchbot"]},
                {"range": "Example Agent", "range_id": "example-agent", "range_kind": "agent", "operator": "AgentOp",
                 "verifies": ["chatgpt-user"]},
            ],
            "cloud": None, "cdn": None, "relay": None,
        }
        expected = {"operator": "AgentOp", "range": "Example Agent", "range_id": "example-agent"}
        for uas, status in ((CHROME_MAC, None), (GOOGLEBOT, "impersonation"), (MANUS, "self_reported")):
            with self.subTest(status=status):
                found = verdict_identity.identify(dict(evidence(uas=uas, address=None), network=net))
                self.assertEqual(found.status, status)
                self.assertEqual(found.infrastructure, expected)
                agent_reason = find_reason(found, "verify.ip-agent-range")
                self.assertEqual((agent_reason["value"], agent_reason["facts"]["range"],
                                  agent_reason["facts"]["operator"]), ("example-agent", "Example Agent", "AgentOp"))

    def test_unnamed_visit_in_bot_ranges_emits_verify_ip_bot_range(self):
        net = {
            "range": "Example Bot", "range_id": "example-bot", "range_kind": "bot", "operator": "BotOp",
            "verifies": ["oai-searchbot"],
            "ranges": [{"range": "Example Bot", "range_id": "example-bot", "range_kind": "bot", "operator": "BotOp",
                        "verifies": ["oai-searchbot"]}],
            "cloud": None, "cdn": None, "relay": None,
        }
        found = verdict_identity.identify(dict(evidence(uas=CHROME_MAC, address=None), network=net))
        self.assertIsNone(found.infrastructure)
        bot_reason = find_reason(found, "verify.ip-bot-range")
        self.assertEqual((bot_reason["value"], bot_reason["facts"]["range"], bot_reason["facts"]["operator"]),
                         ("example-bot", "Example Bot", "BotOp"))


class LegacyNetworkShape(unittest.TestCase):
    """Rows stored before `ranges` existed have `ranges: None` or omit the key entirely."""

    def _variants(self, base):
        return (dict(base), dict(base, ranges=None))

    def test_legacy_row_verifies_declared_name(self):
        base = {"range": "Google common crawlers", "range_id": "google-common-crawlers", "range_kind": "bot",
                "operator": "Google", "verifies": ["googlebot"], "cloud": None, "cdn": None, "relay": None}
        for net in self._variants(base):
            found = verdict_identity.identify(dict(evidence(uas=GOOGLEBOT, address=None), network=net))
            self.assertEqual((found.entry["id"], found.status, found.via), ("googlebot", "verified", "ip"))
            self.assertEqual(find_reason(found, "verify.ip-range")["value"], "google-common-crawlers")

    def test_legacy_row_detects_agent_infrastructure(self):
        base = {"range": "OpenAI ChatGPT-User", "range_id": "openai-chatgpt-user", "range_kind": "agent",
                "operator": "OpenAI", "verifies": ["chatgpt-user"], "cloud": None, "cdn": None, "relay": None}
        for net in self._variants(base):
            found = verdict_identity.identify(dict(evidence(uas=CHROME_MAC, address=None), network=net))
            self.assertEqual(found.infrastructure, {"operator": "OpenAI", "range": "OpenAI ChatGPT-User",
                                                    "range_id": "openai-chatgpt-user"})
            self.assertIn("verify.ip-agent-range", reason_ids(found))

    def test_legacy_row_emits_bot_range_reason(self):
        base = {"range": "OpenAI GPTBot", "range_id": "openai-gptbot", "range_kind": "bot",
                "operator": "OpenAI", "verifies": ["gptbot"], "cloud": None, "cdn": None, "relay": None}
        for net in self._variants(base):
            found = verdict_identity.identify(dict(evidence(uas=CHROME_MAC, address=None), network=net))
            self.assertIsNone(found.infrastructure)
            self.assertEqual(find_reason(found, "verify.ip-bot-range")["value"], "openai-gptbot")

    def test_empty_legacy_row_matches_nothing(self):
        base = {"range": None, "range_id": None, "range_kind": None, "operator": None, "verifies": [],
                "cloud": "AWS", "cdn": None, "relay": None}
        for net in self._variants(base):
            unnamed = verdict_identity.identify(dict(evidence(uas=CHROME_MAC, address=None), network=net))
            self.assertEqual((unnamed.entry, unnamed.infrastructure, reason_ids(unnamed)), (None, None, []))
            spoofed = verdict_identity.identify(dict(evidence(uas=GOOGLEBOT, address=None), network=net))
            self.assertEqual((spoofed.status, spoofed.impersonating["id"]), ("impersonation", "googlebot"))


if __name__ == "__main__":
    unittest.main()
