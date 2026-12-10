"""A signature that is not its page view's only disagrees (owner list B4, 0.6.5).

    python3 -I -m unittest discover -s tests -p test_signer_elsewhere.py -v      (from the repository root)

Log matching (agentcake/log_match.py) takes a page request to a page view by its address, User-Agent, path and time,
and when no page view of its path is left, by its time alone (N5's fallback); it compares no host. A signed line
matched by its time alone, or to a page view of another host, may be another request's: one whose page never ran
cake.js, or one on another site of the same log. Its Web Bot Auth result is kept apart
(evidence.WEB_BOT_AUTH_ELSEWHERE): it names and verifies nothing, and its signer still disagrees with the names
claimed here (verdict_identity), as it did when it counted. 0.6.4's attempt (O14 (c)) took such a signature away
whole, and with it that disagreement: a page saying Manus, time-matched to a line signed for chatgpt.com, went from
Too little data to an Agent named Manus. The visit is also judged with the line counted, as before, and keeps the
reading kept apart only where it is no more of an Agent's, in the tab and in its visit (verdict_readings,
tests/test_verdict_readings.py): keeping a line apart never makes a visit more of an Agent.
"""
import base64
import itertools
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
import cake_home  # noqa: E402
from verdict_cases import (AGENT_RUN, CHROME_LINUX, CHROME_MAC, GOOGLEBOT, HEADLESS, HUMAN_RUN, MANUS,  # noqa: E402
                           NOWHERE,
                           behavior, declared, evidence, first_address, forged, hit, too_little, verified)
from agentcake.detect import lists, verdict, verdict_identity  # noqa: E402

CLOUDFLARE_SIGNER = "web-bot-auth.cloudflare-browser-rendering-085.workers.dev"  # a tool anyone runs (kinds.json)
FORGED = "forged"  # SignedLogLines.imported(signed=FORGED): the test agent's signature with its first byte changed
PROXY_COVERS = '"@authority" "@path" "signature-agent"'  # covering what a proxy may rewrite (verdict.json) too


def signing_headers(signed):
    """The test agent's Signature-Agent, Signature-Input and Signature; FORGED: its signature changed, so its key is
    found and the signature does not verify."""
    from log_samples import signature_headers
    headers = dict(signature_headers())  # a copy: the samples keep theirs
    if signed == FORGED:
        value = bytearray(base64.b64decode(headers["signature"].split(":")[1]))
        value[0] ^= 1
        headers["signature"] = f"sig1=:{base64.b64encode(bytes(value)).decode()}:"
    return headers


class LogLines(unittest.TestCase):
    """Page views stored as collect stores them, and page requests of a web server's log imported beside them."""
    IP = "198.51.100.23"  # RFC 5737 documentation address: in no published range
    UA = CHROME_MAC

    def setUp(self):
        from agentcake import config, store
        cake_home.scratch(self.addCleanup, "agentcake-signer-elsewhere-")
        self.c = config.load_cfg()
        self.con = store.db()
        self.addCleanup(self.con.close)

    def visit(self, url, at, session="s1", pv=None, seq=0):
        """A person's page view of url (pv: its id, else the session's one), its upload seq (the first: 0) stored at
        `at` as collect stores it."""
        from agentcake import addresses, collect_store, netfacts, upload
        from agentcake.datafiles import sizes
        host = addresses.split(url).netloc
        pairs = {"Host": host, "User-Agent": self.UA, "Accept-Language": "en-US", "Content-Type": "text/plain",
                 "Origin": f"https://{host}", "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors",
                 "Sec-Fetch-Dest": "empty", netfacts.lb_headers()["ip"]: self.IP}
        facts = netfacts.request_facts(pairs, "site", True, netfacts.look_up(self.IP))
        batch = upload.read_batch({"v": 1, "k": "ck_signerelsewhere", "s": session, "pv": pv or session + "p",
                                   "seq": seq, "t": at, "u": url, "ua": self.UA, "x": [{"t": at, "ty": "page"}]},
                                  sizes()["max_chars"], self.c["max_events_per_post"])
        visit = collect_store.Visit(origin="site", sec_fetch="{}", net=None, address=self.IP, public=True, facts=facts)
        collect_store.record(self.con, batch, visit, at, self.c)
        self.con.commit()

    def imported(self, host, path, at, signed=True, scheme="https"):
        """(session, facts) of the log rows kept after importing one page request of host/path at `at` (Caddy's
        JSON log, over TLS unless scheme is http); signed: by the test agent, FORGED: with a signature that does not
        verify."""
        return self.imported_lines([(host, path, at)], signed, scheme)

    def imported_lines(self, lines, signed=True, scheme="https"):
        """imported() of several page requests, (host, path, at) each, in one import."""
        from agentcake import log_match
        from log_samples import Truth
        from test_log_match import IMPORT_AT, envelopes, log_rows, signer_directory
        headers = {"user-agent": self.UA, "sec-fetch-mode": "navigate", "sec-fetch-dest": "document",
                   **(signing_headers(signed) if signed else {})}
        truths = [(Truth(at, self.IP, "GET", path, "HTTP/2.0", 200, host, scheme, headers), None)
                  for host, path, at in lines]
        for envelope in envelopes("caddy-json", truths):
            log_match.record(self.con, envelope, IMPORT_AT, self.c, directory=signer_directory())
        self.con.commit()
        return [(session, facts) for session, _, _, facts in log_rows(self.con)]

    def signatures(self, session="s1"):
        from agentcake import evidence
        found, _, _ = evidence.session_evidence(self.con, session, self.c)
        return found["signatures"]


class SignedLogLines(LogLines):
    def test_a_signed_line_of_its_page_views_path_and_host_counts_as_before(self):
        from agentcake import evidence
        from log_samples import SIGNER_HOST, SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, "/account", T0)
        self.assertEqual(facts[evidence.WEB_BOT_AUTH]["outcome"], "verified")
        self.assertNotIn(evidence.WEB_BOT_AUTH_ELSEWHERE, facts)
        found = self.signatures()
        self.assertEqual((found["collector"].outcome, found["collector"].signer), ("verified", SIGNER_HOST))
        self.assertNotIn("elsewhere", found)

    def test_a_signed_line_matched_by_its_time_alone_is_kept_apart(self):
        from agentcake import evidence
        from log_samples import SIGNER_HOST, SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, "/research", T0)
        self.assertNotIn(evidence.WEB_BOT_AUTH, facts)
        self.assertEqual(facts[evidence.WEB_BOT_AUTH_ELSEWHERE]["outcome"], "verified")
        found = self.signatures()
        self.assertEqual((list(found), found["elsewhere"].outcome, found["elsewhere"].signer),
                         (["elsewhere"], "verified", SIGNER_HOST))

    def test_a_signed_line_on_another_sites_page_view_is_kept_apart(self):
        from agentcake import evidence
        from log_samples import SIGNER_HOST, SITE_HOST
        from test_log_match import T0
        self.visit("https://blog.example/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, "/account", T0)
        self.assertNotIn(evidence.WEB_BOT_AUTH, facts)
        self.assertEqual(self.signatures()["elsewhere"].signer, SIGNER_HOST)

    def test_a_host_written_another_way_is_the_same_host(self):
        """Upper case, a port and a final dot change no host; an IPv6 address is compared in its usual form."""
        from agentcake import evidence
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST.upper()}.:443/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, "/account", T0)
        self.assertIn(evidence.WEB_BOT_AUTH, facts)
        self.visit("https://[2001:db8:0:0::1]/cart", T0 + 4000, session="s2")
        rows = self.imported("[2001:db8::1]", "/cart", T0 + 2500)
        self.assertIn(evidence.WEB_BOT_AUTH, dict(rows)["s2"])

    def test_every_line_goes_to_the_page_view_it_went_to_before(self):
        """Two people behind one address and User-Agent open /x, first on another site, then on this one: the signed
        line, whose own page never ran cake.js, goes to the first as before, its signature kept apart."""
        from agentcake import evidence
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit("https://blog.example/x", T0 + 1000, session="s1")
        self.visit(f"https://{SITE_HOST}/x", T0 + 3000, session="s2")
        [(session, facts)] = self.imported(SITE_HOST, "/x", T0)
        self.assertEqual(session, "s1")
        self.assertIn(evidence.WEB_BOT_AUTH_ELSEWHERE, facts)

    def test_an_agent_signing_every_page_alike_keeps_its_own_signature(self):
        """A signing agent opens /research, whose page view was never recorded, then /account and /cart: the first
        line, matched by its time alone to /cart's page view, comes first, and the next, its page view's own, is
        signed alike."""
        from log_samples import SIGNER_HOST, SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 3000, pv="s1account")
        self.visit(f"https://{SITE_HOST}/cart", T0 + 9000, pv="s1cart")
        rows = self.imported_lines([(SITE_HOST, "/research", T0), (SITE_HOST, "/account", T0 + 1000)])
        self.assertEqual([session for session, _ in rows], ["s1", "s1"])
        found = self.signatures()
        self.assertEqual((list(found), found["collector"].outcome, found["collector"].signer),
                         (["collector"], "verified", SIGNER_HOST))

    def test_a_forged_line_kept_apart_makes_no_impersonation(self):
        """Counted, as before, it made the person an impersonating Agent; kept apart it is no one's, and the tab keeps
        the person's own verdict: Too little data."""
        from agentcake import evidence as stored
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        self.imported(SITE_HOST, "/research", T0, signed=FORGED)
        case, raw, rrweb = stored.session_evidence(self.con, "s1", self.c)
        found = verdict.judge(case, raw=raw, rrweb=rrweb)
        counted = verdict.judge(dict(case, signatures={"collector": case["signatures"]["elsewhere"]}), raw=raw,
                                rrweb=rrweb)
        self.assertEqual((counted["class"], counted["verification"]), ("agent", "impersonation"))
        self.assertEqual((found["class"], found["name"], found["verification"]), ("too_little_data", None, None))
        self.assertEqual([item["id"] for item in found["reasons"]
                          if item["id"].startswith(("name.", "verify.signature"))], [])

    def test_an_unsigned_line_keeps_no_result(self):
        from agentcake import evidence
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, "/research", T0, signed=False)
        self.assertFalse({evidence.WEB_BOT_AUTH, evidence.WEB_BOT_AUTH_ELSEWHERE} & set(facts))
        self.assertEqual(self.signatures(), {})


class TheBestSignature(unittest.TestCase):
    """As before the lines were kept apart, one result is read: the best of all of them (webbotauth.OUTCOME_ORDER,
    the first of equals), whole. A line kept apart never brings forward a lesser result of the visit's own, and a
    result of the visit's own that is the same in every field as the one chosen is read as the visit's own."""

    @staticmethod
    def signatures(*facts):
        from agentcake import evidence as stored
        return stored._signatures(list(facts), {}, None)

    @staticmethod
    def fact(key, result):
        from agentcake.evidence import VERIFICATION_FIELDS
        return {key: {name: getattr(result, name) for name in VERIFICATION_FIELDS}}

    def test_a_line_kept_apart_that_is_the_best_is_read_alone(self):
        from agentcake.evidence import WEB_BOT_AUTH, WEB_BOT_AUTH_ELSEWHERE
        found = self.signatures(self.fact(WEB_BOT_AUTH, declared("muse.ai")),
                                self.fact(WEB_BOT_AUTH_ELSEWHERE, verified("chatgpt.com")))
        self.assertEqual(found, {"elsewhere": verified("chatgpt.com")})

    def test_the_visits_own_best_result_leaves_a_line_kept_apart_out(self):
        from agentcake.evidence import WEB_BOT_AUTH, WEB_BOT_AUTH_ELSEWHERE
        for apart in (declared("chatgpt.com"), verified("chatgpt.com")):  # a lesser one, and an equal one after it
            with self.subTest(apart=apart.outcome):
                found = self.signatures(self.fact(WEB_BOT_AUTH, verified("api.manus.im")),
                                        self.fact(WEB_BOT_AUTH_ELSEWHERE, apart))
                self.assertEqual((list(found), found["collector"].signer), (["collector"], "api.manus.im"))

    def test_the_visits_own_result_the_same_as_a_line_kept_apart_before_it_is_its_own(self):
        from agentcake.evidence import WEB_BOT_AUTH, WEB_BOT_AUTH_ELSEWHERE
        found = self.signatures(self.fact(WEB_BOT_AUTH_ELSEWHERE, verified("chatgpt.com")),
                                self.fact(WEB_BOT_AUTH, verified("chatgpt.com")))
        self.assertEqual((list(found), found["collector"].signer), (["collector"], "chatgpt.com"))

    def test_an_equal_result_of_the_visits_own_that_differs_leaves_the_first_chosen(self):
        from agentcake.evidence import WEB_BOT_AUTH, WEB_BOT_AUTH_ELSEWHERE
        for own in (verified("api.manus.im"), verified("chatgpt.com", keyid="key-2")):
            with self.subTest(own=own.signer):
                found = self.signatures(self.fact(WEB_BOT_AUTH_ELSEWHERE, verified("chatgpt.com")),
                                        self.fact(WEB_BOT_AUTH, own))
                self.assertEqual(found, {"elsewhere": verified("chatgpt.com")})
        found = self.signatures(self.fact(WEB_BOT_AUTH_ELSEWHERE, forged("chatgpt.com", covers=PROXY_COVERS)),
                                self.fact(WEB_BOT_AUTH, forged("chatgpt.com")))
        self.assertEqual(found, {"elsewhere": forged("chatgpt.com", covers=PROXY_COVERS)},
                         "a forged one of the visit's own stays unread, as before")

    def test_a_line_kept_apart_keeps_its_whole_result(self):
        """Its signer and the signer it claims, for the reading that counts it and the one that keeps it apart."""
        from agentcake.evidence import WEB_BOT_AUTH_ELSEWHERE
        line = forged("muse.ai", claimed="chatgpt.com")
        self.assertEqual(self.signatures(self.fact(WEB_BOT_AUTH_ELSEWHERE, line)), {"elsewhere": line})


def identify(**kwargs):
    return verdict_identity.identify(evidence(**kwargs))


class OnlyDisagrees(unittest.TestCase):
    """The identity of the reading that keeps the line apart (verdict_readings: the other reading counts it)."""

    def test_another_page_views_signer_disagrees_with_the_pages_name(self):
        found = identify(uas=MANUS, signatures={"elsewhere": verified("chatgpt.com")})
        self.assertEqual((found.entry, found.declared, found.status), (None, None, None))
        self.assertIn("name.disagree", [r["id"] for r in found.reasons])

    def test_the_signer_it_claims_disagrees(self):
        found = identify(uas=MANUS, signatures={"elsewhere": forged("muse.ai", claimed="chatgpt.com")})
        self.assertEqual(found.declared, None)
        self.assertIn("chatgpt", next(r for r in found.reasons if r["id"] == "name.disagree")["value"])

    def test_it_names_and_verifies_nothing(self):
        for line in (verified("chatgpt.com"), declared("chatgpt.com"), forged("chatgpt.com"),
                     forged("chatgpt.com", covers=PROXY_COVERS)):
            with self.subTest(outcome=line.outcome, covers=line.facts):
                found = identify(uas=CHROME_MAC, signatures={"elsewhere": line})
                self.assertEqual((found.entry, found.declared, found.status, found.evidence), (None, None, None, ()))
                self.assertEqual((found.reasons, found.candidates), ((), ()))

    def test_a_signer_that_agrees_leaves_the_name_as_it_was(self):
        found = identify(uas=MANUS, signatures={"elsewhere": verified("api.manus.im")})
        self.assertEqual((found.entry["id"], found.status), ("manus", "self_reported"))
        self.assertNotIn("name.disagree", [r["id"] for r in found.reasons])

    def test_a_tool_anyone_runs_and_an_unknown_signer_disagree_with_nothing(self):
        for host in (CLOUDFLARE_SIGNER, "agent.example"):
            with self.subTest(signer=host):
                found = identify(uas=MANUS, signatures={"elsewhere": verified(host)})
                self.assertEqual(found.entry["id"], "manus")
                self.assertEqual(found.generic, ())


class TheVerdict(unittest.TestCase):
    def test_a_page_saying_manus_beside_a_line_signed_for_chatgpt_elsewhere_stays_too_little_data(self):
        """O14 (c)'s case: as when the line's signature counted (here a key it could not check), not an Agent named
        Manus as when it was taken away."""
        apart = verdict.decide(evidence(uas=MANUS, signatures={"elsewhere": declared("chatgpt.com")},
                                        behavior_result=too_little()))
        counted = verdict.decide(evidence(uas=MANUS, signatures={"collector": declared("chatgpt.com")},
                                          behavior_result=too_little()))
        self.assertEqual((apart["class"], apart["name"]), ("too_little_data", None))
        self.assertEqual((counted["class"], counted["name"]), ("too_little_data", None))

    def test_a_verified_signature_of_another_page_view_makes_no_agent(self):
        apart = verdict.decide(evidence(uas=CHROME_MAC, signatures={"elsewhere": verified("chatgpt.com")},
                                        behavior_result=too_little()))
        self.assertEqual((apart["class"], apart["name"], apart["verification"]), ("too_little_data", None, None))

    def test_a_tool_anyone_runs_on_the_page_is_still_one(self):
        apart = verdict.decide(evidence(uas=HEADLESS, signatures={"elsewhere": verified("chatgpt.com")},
                                        behavior_result=too_little()))
        self.assertEqual((apart["class"], apart["name"]), ("agent", None))


class ForgedFromOutsideTheRanges(LogLines):
    """A signature of the visit's own that does not verify, from an address in no published range or with none. One
    covering nothing a proxy may rewrite is impersonation by itself, checking no range; one covering what a proxy may
    rewrite has its name checked as one no signature covers (PR #38): impersonation outside the ranges of a name that
    has them (Google-Agent's here), else unverifiable. The visit's own line reaches the layer as an upload's result
    always did (as before B4); a line kept apart, only in the reading that counts it (verdict_readings)."""

    def test_a_forged_line_of_the_page_views_own_request_is_read_as_before(self):
        from agentcake import evidence as stored
        from log_samples import SIGNER_HOST, SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        self.imported(SITE_HOST, "/account", T0, signed=FORGED)
        found = self.signatures()
        self.assertEqual((list(found), found["collector"].outcome, found["collector"].signer),
                         (["collector"], "invalid", SIGNER_HOST))
        case, raw, rrweb = stored.session_evidence(self.con, "s1", self.c)
        ids = [item["id"] for item in verdict.judge(case, raw=raw, rrweb=rrweb)["reasons"]]
        self.assertIn("verify.signature-forged", ids)
        self.assertEqual([found for found in ids if found.startswith(("verify.ip", "verify.rdns"))], [])

    def test_a_signature_of_the_visits_own_that_does_not_verify(self):
        for ua, signer, address in itertools.product((CHROME_MAC, MANUS, CHROME_LINUX + " Google-Agent", HEADLESS),
                                                     ("chatgpt.com", "agent.bot.goog", "api.manus.im", "agent.example"),
                                                     (NOWHERE, None)):
            google = signer == "agent.bot.goog" or signer == "agent.example" and ua.endswith("Google-Agent")
            for covers, status, why in (('"@authority" "signature-agent"', "impersonation", "verify.signature-forged"),
                                        (PROXY_COVERS, "unverifiable", "verify.signature-proxy")):
                refuted = covers == PROXY_COVERS and google and address == NOWHERE  # by the address, since PR #38
                with self.subTest(ua=ua[-24:], signer=signer, address=address, covers=covers):
                    found = identify(uas=ua, address=address, signatures={"collector": forged(signer, covers=covers)})
                    ids = [item["id"] for item in found.reasons]
                    self.assertEqual(found.status, "impersonation" if refuted else status)
                    self.assertIn(why, ids)
                    self.assertEqual([found for found in ids if found.startswith(("verify.ip", "verify.rdns"))],
                                     ["verify.ip-mismatch"] if refuted else [])


class AgainstTheLineCounted(unittest.TestCase):
    """B4 (evidence._signatures of the line kept apart) against the same line counted as the visit's own (as before
    B4: the same input in this code), over made-up visits: no class is more towards Agent (Agent, then Human + agent,
    then Script bot, then the rest), a Script bot stays one, and some visits are less towards Agent. The reading that
    keeps the line apart names nothing after its signer: a name it gives, the visit gives without the line too."""

    def test_it_only_takes_away(self):
        from agentcake import evidence as stored
        rank = {"agent": 3, "mixed": 2, "bot": 1}
        uas = (CHROME_MAC, HEADLESS, MANUS, CHROME_LINUX + " Google-Agent", CHROME_LINUX + " GrokAgent/1.0",
               CHROME_LINUX + " ChatGPT Agent", GOOGLEBOT, {"page": [HEADLESS], "collector": [MANUS], "server": []})
        lines = (verified("chatgpt.com"), declared("chatgpt.com"), forged("chatgpt.com"), verified("agent.bot.goog"),
                 forged("agent.bot.goog", covers=PROXY_COVERS), forged(CLOUDFLARE_SIGNER, covers=PROXY_COVERS),
                 verified(CLOUDFLARE_SIGNER), verified("agent.example"), forged("agent.example"),
                 forged("agent.example", covers=PROXY_COVERS))
        behaviours = (too_little(), behavior("human", HUMAN_RUN), behavior("agent", AGENT_RUN, HUMAN_RUN))
        lower = checked = 0
        for ua, line, result, hits, address in itertools.product(
                uas, lines, behaviours, ((), ("env.product.muse",)),
                (NOWHERE, first_address("google-user-triggered-agents"), first_address("google-common-crawlers"))):
            def decide(signatures):
                return verdict.decide(evidence(uas=ua, signatures=signatures, behavior_result=result, address=address,
                                               hits=[hit(found) for found in hits]))
            kept = {stored.WEB_BOT_AUTH_ELSEWHERE: {name: getattr(line, name) for name in stored.VERIFICATION_FIELDS}}
            counted, apart = decide({"collector": line}), decide(stored._signatures([kept], {}, None))
            case = (ua if isinstance(ua, dict) else ua[-24:], line.outcome, line.signer, result["verdict"], hits,
                    address)
            self.assertLessEqual(rank.get(apart["class"], 0), rank.get(counted["class"], 0), case)
            if counted["class"] == "bot":
                self.assertEqual(apart["class"], "bot", case)
            lower += rank.get(apart["class"], 0) < rank.get(counted["class"], 0)
            named = verdict_identity.identify(evidence(uas=ua, signatures={"elsewhere": line}, address=address)).entry
            if named and named["id"] in {(verdict_identity._signer_entry(lists.current(), host) or {}).get("id")
                                         for host in (line.claimed, line.signer)}:
                checked += 1
                self.assertEqual((identify(uas=ua, address=address).entry or {}).get("id"), named["id"], case)
        self.assertGreater(lower, 0, "the corners above are reached")
        self.assertGreater(checked, 0, "a name after a signer of the line is reached")


if __name__ == "__main__":
    unittest.main()
