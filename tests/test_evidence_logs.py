"""Log-imported page requests fed into session evidence (agentcake.evidence).

    python3 -I -m unittest discover -s tests -p "test_evidence*.py" -v      (from the repository root)

Matched page requests stored by `agentcake logs import` become `nav.headers` for environment rules and server-half
User-Agent claims: recommended formats evaluate Sec-Fetch and Sec-CH-UA rules, `combined` and custom formats leave
unlogged headers unknown rather than false-positiving, legacy rows without `"logged"` fall back safely, and a
middleware token takes precedence over a matched log row on the same page view. A log that records Sec-Purpose decides
the referrer rule as a token does, and its prefetch is no visit yet (verdict rule 0). A page's token is its own
request: a prefetch line matched to a page whose token does not say so (no Sec-Purpose, or an empty one) leaves the
rule unknown there and its own facts unused, and the token counts. A page that says the browser requested it in
advance (prerendered, or delivered from a prefetch) while its request says no Sec-Purpose leaves the rule unknown there
(one that a prefetch delivered misses it anyway, by its delivery type), and verdict rule 0 counts none of its server
data, token and line alike, with its own reason; a hit that also held on a page that counts quotes that page. An import
before 0.6.5 never sent Sec-Purpose, so on its lines the rule stays unknown.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)

from agentcake import log_formats, logs  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from agentcake.detect import verdict  # noqa: E402
from evidence_log_cases import HEADLESS_UA, REFERRER_RULE, VISITOR_IP, LogCase  # noqa: E402
from test_evidence import CHROME, KEY, LB, OTHER, PV1, PV2, SID, T0, S  # noqa: E402


class LogPageRequests(LogCase):
    def test_recommended_formats_evaluate_cross_site_and_headless_ch_ua(self):
        for i, fmt in enumerate(("nginx-agentcake", "apache-agentcake", "caddy-json")):
            s1, s2, s3 = f"{i}1" * 16, f"{i}2" * 16, f"{i}3" * 16
            for sid, at, hd in (
                (s1, T0 + i * 60 * S, {"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}),
                (s2, T0 + (i * 60 + 20) * S, {"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "sec-fetch-user": "?1"}),
                (s3, T0 + (i * 60 + 40) * S, {"sec-fetch-site": "none", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "sec-ch-ua": '"HeadlessChrome";v="149"'}),
            ):
                self.open_visit(sid=sid, at_ms=at)
                self.import_log(fmt, [self.log_rec(at_ms=at - 500, **hd)])
            c1, c2, c3 = self.evidence(s1)[0], self.evidence(s2)[0], self.evidence(s3)[0]
            with self.subTest(format=fmt):
                self.assertEqual(c1["user_agents"]["server"], [CHROME])
                self.assertEqual({h.rule: h.half for h in c1["env"].hits}.get("env.ext.cross-site-landing"), "server")
                self.assertNotIn("env.ext.cross-site-landing", [h.rule for h in c2["env"].hits] + list(c2["env"].unknown))
                hit = next((h for h in c3["env"].hits if h.rule == "env.auto.headless-ua-server"), None)
                self.assertIsNotNone(hit)
                self.assertEqual((hit.strength, hit.half), ("hard", "server"))

    def test_combined_format_avoids_false_positives_and_catches_headless_ua(self):
        self.open_visit(sid=SID, at_ms=T0)
        self.import_log("combined", [self.log_rec(at_ms=T0 - 1000)])
        normal = self.evidence(SID)[0]
        self.assertEqual(normal["user_agents"]["server"], [CHROME])
        self.assertTrue({"env.ext.cross-site-landing", "env.auto.headless-ua-server"} <= set(normal["env"].unknown))
        self.assertEqual([h.rule for h in normal["env"].hits if h.half == "server"], [])
        self.open_visit(sid=OTHER, at_ms=T0 + 60 * S, ua=HEADLESS_UA)
        self.import_log("combined", [self.log_rec(at_ms=T0 + 59 * S, ua=HEADLESS_UA)])
        self.assertIn("env.auto.headless-ua-server", [h.rule for h in self.evidence(OTHER)[0]["env"].hits])

    def test_custom_nginx_format_tracks_logged_sec_fetch_user(self):
        base = '$remote_addr [$msec] "$request" $status "$http_user_agent" "$http_sec_fetch_site" "$http_sec_fetch_mode"'
        without_user = log_formats.from_nginx(base)
        with_user = log_formats.from_nginx(base + ' "$http_sec_fetch_user"')
        self.open_visit(sid=SID, at_ms=T0)
        rec1 = without_user.parse(f'{VISITOR_IP} [{(T0 - 500) / S:.3f}] "GET /demo HTTP/2.0" 200 "{CHROME}" "cross-site" "navigate"')
        self.import_log(without_user.name, [logs.to_json(rec1)], missing=without_user.missing())
        env1 = self.evidence(SID)[0]["env"]
        self.assertNotIn("env.ext.cross-site-landing", [h.rule for h in env1.hits])
        self.assertIn("env.ext.cross-site-landing", env1.unknown)
        self.open_visit(sid=OTHER, at_ms=T0 + 60 * S)
        rec2 = with_user.parse(f'{VISITOR_IP} [{(T0 + 59500) / S:.3f}] "GET /demo HTTP/2.0" 200 "{CHROME}" "cross-site" "navigate" "-"')
        self.import_log(with_user.name, [logs.to_json(rec2)], missing=with_user.missing())
        self.assertIn("env.ext.cross-site-landing", [h.rule for h in self.evidence(OTHER)[0]["env"].hits])

    def test_legacy_log_rows_without_logged_field(self):
        self.open_visit(sid=SID, at_ms=T0)
        self.open_visit(sid=OTHER, at_ms=T0 + 60 * S)
        self.con.execute("INSERT INTO requests(session_id, recv_ms, seq, pv, facts) VALUES(?,?,NULL,?,?)",
                         (SID, T0 - 500, PV1, json.dumps({"source": "log", "format": "nginx-agentcake",
                                                          "headers": [["user-agent", CHROME], ["sec-fetch-site", "cross-site"],
                                                                      ["sec-fetch-mode", "navigate"]]})))
        self.con.execute("INSERT INTO requests(session_id, recv_ms, seq, pv, facts) VALUES(?,?,NULL,?,?)",
                         (OTHER, T0 + 59500, PV1, json.dumps({"source": "log", "format": "nginx-custom",
                                                              "headers": [["user-agent", CHROME], ["sec-fetch-site", "cross-site"],
                                                                          ["sec-fetch-mode", "navigate"],
                                                                          ["sec-ch-ua", '"HeadlessChrome";v="149"']]})))
        self.con.commit()
        self.assertIn("env.ext.cross-site-landing", [h.rule for h in self.evidence(SID)[0]["env"].hits])
        env_custom = self.evidence(OTHER)[0]["env"]
        self.assertNotIn("env.ext.cross-site-landing", [h.rule for h in env_custom.hits])
        self.assertIn("env.ext.cross-site-landing", env_custom.unknown)
        self.assertIn("env.auto.headless-ua-server", [h.rule for h in env_custom.hits])

    def test_middleware_token_takes_precedence_over_log_row_per_page_view(self):
        token = self.token(T0, sf={"s": "none", "m": "navigate", "d": "document", "u": "?1"})
        self.open_visit(sid=SID, pv=PV1, n=1, at_ms=T0, token=token)
        self.open_visit(sid=SID, pv=PV2, n=2, at_ms=T0 + 10 * S)
        self.import_log("nginx-agentcake", [
            self.log_rec(at_ms=T0 - 500, **{"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}),
            self.log_rec(at_ms=T0 + 9500, **{"sec-ch-ua": '"HeadlessChrome";v="149"', "sec-fetch-dest": "document"}),
        ])
        env = self.evidence(SID)[0]["env"]
        self.assertNotIn("env.ext.cross-site-landing", [h.rule for h in env.hits] + list(env.unknown))
        hit = next((h for h in env.hits if h.rule == "env.auto.headless-ua-server"), None)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.pages, (1,))

    def test_a_log_in_a_format_without_sec_purpose_leaves_referrer_on_direct_open_unknown(self):
        """A page a search engine prefetched or prerendered says none and keeps its referrer, but says Sec-Purpose.
        The format recommended up to 0.6.4 does not record Sec-Purpose, so only the middleware's token can decide
        the rule there."""
        self.searched_visit(SID, T0)
        self.import_log("nginx-agentcake", [self.log_rec(at_ms=T0 - 500, **self.DIRECT)],
                        logged=log_formats.named("nginx-agentcake").headers_sent())
        logged = self.evidence(SID)[0]["env"]
        self.assertNotIn(REFERRER_RULE, [h.rule for h in logged.hits])
        self.assertIn(REFERRER_RULE, logged.unknown)
        token = self.token(T0 + 60 * S, sf={"s": "none", "m": "navigate", "d": "document"})
        self.searched_visit(OTHER, T0 + 60 * S, token=token)
        self.assertIn(REFERRER_RULE, [h.rule for h in self.evidence(OTHER)[0]["env"].hits])

    def test_a_log_that_records_sec_purpose_decides_referrer_on_direct_open_as_the_token_does(self):
        for i, fmt in enumerate(("nginx-agentcake-2", "apache-agentcake-2", "caddy-json")):
            sid, at = f"{i}5" * 16, T0 + i * 60 * S
            self.searched_visit(sid, at)
            self.import_log(fmt, [self.log_rec(at_ms=at - 500, **self.DIRECT)],
                            logged=log_formats.named(fmt).headers_sent())
            with self.subTest(format=fmt):
                self.assertIn(REFERRER_RULE, [h.rule for h in self.evidence(sid)[0]["env"].hits])

    def test_a_prefetch_in_the_log_is_no_visit_yet_as_in_the_token(self):
        """Its line says Sec-Purpose: the rule misses, and verdict rule 0 does not use the page's server half: not
        its User-Agent, not its environment hits (here HeadlessChrome in Sec-CH-UA)."""
        self.searched_visit(SID, T0)
        prefetch = dict(self.DIRECT, **{"sec-purpose": "prefetch", "sec-ch-ua": '"HeadlessChrome";v="149"'})
        self.import_log("nginx-agentcake-2", [self.log_rec(at_ms=T0 - 500, **prefetch)],
                        logged=log_formats.named("nginx-agentcake-2").headers_sent())
        case = self.evidence(SID)[0]
        self.assertNotIn(REFERRER_RULE, [h.rule for h in case["env"].hits] + list(case["env"].unknown))
        self.assertEqual(case["pages"][0]["sp"], "prefetch")
        _, no_server, reasons = verdict.exclusion(case["pages"], verdict.load_settings())
        self.assertEqual((no_server, [r["id"] for r in reasons]), ({0}, ["exclude.prefetch"]))
        self.assertEqual(case["user_agents"]["server"], [])
        decided = verdict.decide(case)
        self.assertNotIn("env.auto.headless-ua-server", [r["id"] for r in decided["reasons"]])

    def test_a_prefetch_line_against_a_token_without_one_leaves_the_rule_unknown_and_the_token_counts(self):
        """The token is the request that served the page. A line is matched by address, User-Agent and time: it can be
        a prefetch of the same page made before that request, or that request through a server in front that logs
        Sec-Purpose and does not pass it on. So the page's server half counts (its Signature-Agent claim, HeadlessChrome
        in its Sec-CH-UA), the line's own facts do not (its claim), and the rule that needs no Sec-Purpose is unknown
        on that page. A token whose Sec-Purpose is there but empty does not say prefetch either."""
        for i, purpose in enumerate(({}, {"sp": ""})):
            sid, at = f"{i}7" * 16, T0 + i * 60 * S
            token = self.token(at, sf={"s": "none", "m": "navigate", "d": "document"},
                               ch={"ua": '"HeadlessChrome";v="149"'}, sg={"a": '"https://token.example"'}, **purpose)
            self.open_visit(sid=sid, at_ms=at, env=self.SEARCHED, signals=[dict(self.DELIVERY[0], t=at + 6)],
                            token=token)
            prefetch = dict(self.DIRECT, **{"sec-purpose": "prefetch", "signature-agent": '"https://line.example"'})
            self.import_log("nginx-agentcake-2", [self.log_rec(at_ms=at - 500, **prefetch)],
                            logged=log_formats.named("nginx-agentcake-2").headers_sent())
            case = self.evidence(sid)[0]
            reasons = [r["id"] for r in verdict.decide(case)["reasons"]]
            with self.subTest(token=purpose):
                self.assertEqual(case["pages"][0]["sp"], purpose.get("sp"))
                self.assertEqual(verdict.exclusion(case["pages"], verdict.load_settings())[1], set())
                self.assertIn(REFERRER_RULE, case["env"].unknown)
                self.assertNotIn(REFERRER_RULE, reasons)
                self.assertIn("env.auto.headless-ua-server", reasons)
                self.assertEqual(list(case["signatures"]), ["server"])

    def test_a_page_that_says_it_was_requested_in_advance_counts_none_of_its_server_data(self):
        """The page says a prefetch delivered it, or that it was prerendered, while its token says no Sec-Purpose (a
        server in front dropped it) and its line says prefetch: the request that served it was made in advance, which
        ever request the line is. Verdict rule 0 counts none of its server data, token and line alike (HeadlessChrome
        in the token's Sec-CH-UA, the token's and the line's Signature-Agent claims), with its own reason, and the rule
        that needs no Sec-Purpose does not hold: unknown on the prerendered page, a miss on the prefetched one, whose
        delivery type it reads."""
        prefetched = {"docInterception": {"deliveryType": "navigational-prefetch"}}
        for i, (record, page, said) in enumerate(((prefetched, {}, "prefetch"),
                                                  ({}, {"prerendering": True}, "prerender"))):
            sid, at = f"{i}8" * 16, T0 + i * 60 * S
            token = self.token(at, sf={"s": "none", "m": "navigate", "d": "document"},
                               ch={"ua": '"HeadlessChrome";v="149"'}, sg={"a": '"https://token.example"'})
            self.open_visit(sid=sid, at_ms=at, env=self.SEARCHED, signals=[dict(self.DELIVERY[0], t=at + 6, **record)],
                            token=token, **page)
            prefetch = dict(self.DIRECT, **{"sec-purpose": "prefetch", "signature-agent": '"https://line.example"'})
            self.import_log("nginx-agentcake-2", [self.log_rec(at_ms=at - 500, **prefetch)],
                            logged=log_formats.named("nginx-agentcake-2").headers_sent())
            case = self.evidence(sid)[0]
            decided = verdict.decide(case)["reasons"]
            reasons = [r["id"] for r in decided]
            with self.subTest(page=record or page):
                self.assertEqual((case["pages"][0]["sp"], case["pages"][0]["in_advance"]), (None, said))
                self.assertEqual(verdict.exclusion(case["pages"], verdict.load_settings())[1], {0})
                reason = next(r for r in decided if r["id"] == "exclude.prefetch-page")
                self.assertEqual((reason["source"], reason["facts"]), ("page", {"page": 1, "purpose": said}))
                self.assertNotIn("exclude.prefetch", reasons)
                self.assertNotIn("env.auto.headless-ua-server", reasons)
                self.assertEqual((case["user_agents"]["server"], case["signatures"]), ([], {}))
                self.assertNotIn(REFERRER_RULE, [h.rule for h in case["env"].hits] + reasons)
                self.assertEqual(REFERRER_RULE in case["env"].unknown, bool(page))

    def test_a_page_that_says_it_was_requested_in_advance_counts_none_of_its_line_without_a_token(self):
        """No token: the line matched to the page says no Sec-Purpose (the line alone is no dispute) and makes a
        Signature-Agent claim, with HeadlessChrome in its Sec-CH-UA, while the page says a prefetch delivered it or that
        it was prerendered. Only the page's own report leaves the line's facts out: no claim, no HeadlessChrome hit."""
        prefetched = {"docInterception": {"deliveryType": "navigational-prefetch"}}
        for i, (record, page, said) in enumerate(((prefetched, {}, "prefetch"),
                                                  ({}, {"prerendering": True}, "prerender"))):
            sid, at = f"{i}7" * 16, T0 + i * 60 * S
            self.open_visit(sid=sid, at_ms=at, env=self.SEARCHED, signals=[dict(self.DELIVERY[0], t=at + 6, **record)],
                            **page)
            signed = dict(self.DIRECT, **{"signature-agent": '"https://line.example"',
                                          "sec-ch-ua": '"HeadlessChrome";v="149"'})
            self.import_log("nginx-agentcake-2", [self.log_rec(at_ms=at - 500, **signed)],
                            logged=log_formats.named("nginx-agentcake-2").headers_sent())
            case = self.evidence(sid)[0]
            reasons = [r["id"] for r in verdict.decide(case)["reasons"]]
            with self.subTest(page=record or page):
                self.assertEqual(case["pages"][0]["in_advance"], said)
                self.assertIn("exclude.prefetch-page", reasons)
                self.assertNotIn("env.auto.headless-ua-server", reasons)
                self.assertEqual(case["signatures"], {})

    def test_a_prefetch_request_of_a_page_view_without_events_counts_none_of_its_facts(self):
        """Codex review, round 6, item 3: a shown page, and a page view whose upload carried no records, so rule 0
        never sees it. Its request says Sec-Purpose: prefetch, in its matched line or in its token, with a
        Signature-Agent claim and no signature: none of that request's facts count, as for a page with events."""
        claim = '"https://agent.bot.goog"'
        for i, source in enumerate(("line", "token")):
            sid, at = f"{i}4" * 16, T0 + i * 60 * S
            self.open_visit(sid=sid, at_ms=at)
            token = self.token(at + 9 * S, sp="prefetch", sg={"a": claim}) if source == "token" else None
            empty = {"v": 1, "k": KEY, "s": sid, "pv": PV2, "seq": 0, "t": at + 9 * S, "why": "start", "ua": CHROME,
                     "u": "https://shop.example/demo", "wd": False, "e": [], "r": [], "x": [],
                     **({"st": token} if token else {})}
            self.post(empty, at + 9 * S, public=True, **{"User-Agent": CHROME, LB["ip"]: VISITOR_IP})
            if source == "line":
                prefetch = dict(self.DIRECT, **{"sec-purpose": "prefetch", "signature-agent": claim})
                self.import_log("nginx-agentcake-2", [self.log_rec(at_ms=at + 9 * S - 500, **prefetch)],
                                logged=log_formats.named("nginx-agentcake-2").headers_sent())
            case = self.evidence(sid)[0]
            with self.subTest(source=source):
                self.assertEqual(case["signatures"], {})
                self.assertNotEqual(verdict.decide(case)["class"], "agent")

    def test_a_page_that_says_it_was_requested_in_advance_and_has_no_server_data_gets_no_reason(self):
        """There is no server data to leave out: the page has no in_advance, and rule 0 says nothing of it."""
        prefetched = dict(self.DELIVERY[0], docInterception={"deliveryType": "navigational-prefetch"})
        for i, (records, page) in enumerate((([prefetched], {}), (self.DELIVERY, {"prerendering": True}))):
            sid, at = f"{i}3" * 16, T0 + i * 60 * S
            self.open_visit(sid=sid, at_ms=at, env=self.SEARCHED, signals=[dict(records[0], t=at + 6)], **page)
            case = self.evidence(sid)[0]
            with self.subTest(page=page or "prefetched"):
                self.assertNotIn("in_advance", case["pages"][0])
                self.assertEqual(verdict.exclusion(case["pages"], verdict.load_settings()), (set(), set(), []))

    def test_a_page_the_browser_requested_in_advance_leaves_the_rule_unknown_when_its_request_says_no_sec_purpose(self):
        """A prerendered page's request says Sec-Purpose: prefetch;prerender. When its line or its token says none (a
        log filter or a server in front deleted it, or the line is another request for the page), the rule that needs
        no Sec-Purpose is unknown there."""
        for i, source in enumerate(("line", "token")):
            sid, at = f"{i}9" * 16, T0 + i * 60 * S
            token = self.token(at, sf={"s": "none", "m": "navigate", "d": "document"}) if source == "token" else None
            self.open_visit(sid=sid, at_ms=at, env=self.SEARCHED, token=token, prerendering=True,
                            signals=[dict(self.DELIVERY[0], t=at + 6)])
            if source == "line":
                self.import_log("nginx-agentcake-2", [self.log_rec(at_ms=at - 500, **self.DIRECT)],
                                logged=log_formats.named("nginx-agentcake-2").headers_sent())
            case = self.evidence(sid)[0]
            env = case["env"]
            with self.subTest(source=source):
                self.assertNotIn(REFERRER_RULE, [h.rule for h in env.hits])
                self.assertIn(REFERRER_RULE, env.unknown)
                self.assertEqual(case["pages"][0]["in_advance"], "prerender")
                self.assertIn("exclude.prefetch-page", [r["id"] for r in verdict.decide(case)["reasons"]])

    def test_the_rule_quotes_the_page_it_holds_on_when_a_line_disputes_another_pages_token(self):
        """Two pages, each with a token without Sec-Purpose; the line matched to page 1 says prefetch. The rule is
        unknown on page 1 and holds on page 2, with page 2's referrer."""
        sf = {"s": "none", "m": "navigate", "d": "document"}
        for pv, n, at, referrer in ((PV1, 1, T0, "first.example"), (PV2, 2, T0 + 10 * S, "second.example")):
            delivery = [dict(self.DELIVERY[0], t=at + 6)]
            self.open_visit(pv=pv, n=n, at_ms=at, env=dict(self.SEARCHED, referringDomain=referrer), signals=delivery,
                            token=self.token(at, sf=sf))
        prefetch = dict(self.DIRECT, **{"sec-purpose": "prefetch"})
        self.import_log("nginx-agentcake-2", [self.log_rec(at_ms=T0 - 500, **prefetch)],
                        logged=log_formats.named("nginx-agentcake-2").headers_sent())
        case = self.evidence(SID)[0]
        (hit,) = [hit for hit in case["env"].hits if hit.rule == REFERRER_RULE]
        self.assertEqual(hit.pages, (1,))
        self.assertIn("second.example", json.dumps(hit.value))
        self.assertNotIn("first.example", json.dumps(hit.value))
        reason = next(r for r in verdict.decide(case)["reasons"] if r["id"] == REFERRER_RULE)
        self.assertNotIn("first.example", json.dumps(reason))

    def test_a_hit_on_a_prefetched_page_and_one_that_counts_quotes_the_one_that_counts(self):
        """Both pages' requests say HeadlessChrome in their User-Agent, and page 1's token says prefetch: the reason
        quotes page 2's User-Agent, the one rule 0 keeps, never page 1's."""
        sf = {"s": "none", "m": "navigate", "d": "document"}
        for pv, n, at, version, purpose in ((PV1, 1, T0, "148", {"sp": "prefetch"}), (PV2, 2, T0 + 10 * S, "149", {})):
            ua = CHROME.replace("Chrome/157.0.0.0", f"HeadlessChrome/{version}.0.7827.55")
            self.open_visit(pv=pv, n=n, at_ms=at, ua=ua, signals=[dict(self.DELIVERY[0], t=at + 6)],
                            token=self.token(at, ua=ua, sf=sf, **purpose))
        case = self.evidence(SID)[0]
        (hit,) = [hit for hit in case["env"].hits if hit.rule == "env.auto.headless-ua-server"]
        self.assertEqual((hit.pages, len(hit.values)), ((0, 1), 2))
        reason = next(r for r in verdict.decide(case)["reasons"] if r["id"] == "env.auto.headless-ua-server")
        self.assertEqual(reason["pages"], [1])
        self.assertIn("149", json.dumps(reason["value"]))
        self.assertNotIn("148", json.dumps(reason))

    def test_a_rows_sec_purpose_is_cut_where_the_middlewares_token_cuts_it(self):
        """A log line's Sec-Purpose is kept on its row as the middleware's token keeps it (data/edge.json's cut), so
        the two say the same of a page request: 40 characters and then a prefetch is no prefetch in either."""
        cut = load("data/edge.json")["cut"]["sec_purpose"]
        self.searched_visit(SID, T0)
        sent = dict(self.DIRECT, **{"sec-purpose": "x" * cut + ",prefetch"})
        self.import_log("nginx-agentcake-2", [self.log_rec(at_ms=T0 - 500, **sent)],
                        logged=log_formats.named("nginx-agentcake-2").headers_sent())
        (facts,) = [json.loads(text) for (text,) in self.con.execute("SELECT facts FROM requests WHERE seq IS NULL")]
        self.assertEqual(dict(facts["headers"])["sec-purpose"], "x" * cut)
        case = self.evidence(SID)[0]
        self.assertEqual(case["pages"][0]["sp"], "x" * cut)
        self.assertEqual(verdict.exclusion(case["pages"], verdict.load_settings())[1], set())

    def test_a_tokens_sec_purpose_counts_over_a_log_line_without_one(self):
        token = self.token(T0, sf={"s": "none", "m": "navigate", "d": "document"}, sp="prefetch;prerender")
        self.searched_visit(SID, T0, token=token)
        self.import_log("nginx-agentcake-2", [self.log_rec(at_ms=T0 - 500, **self.DIRECT)],
                        logged=log_formats.named("nginx-agentcake-2").headers_sent())
        case = self.evidence(SID)[0]
        self.assertEqual(case["pages"][0]["sp"], "prefetch;prerender")
        self.assertNotIn(REFERRER_RULE, [h.rule for h in case["env"].hits])

    def test_an_import_that_sent_no_logged_list_leaves_sec_purpose_unknown(self):
        """An import before 0.6.5 sent neither Sec-Purpose nor fields.logged, and missed none of the recommended
        fields it knew: on its lines the rule stays unknown, whatever the format it names (Caddy's JSON logs every
        header; a site's own format may log Sec-Purpose, but that import left it out)."""
        for i, fmt in enumerate(("caddy-json", "nginx-custom", "nginx-agentcake")):
            sid, at = f"{i}6" * 16, T0 + i * 60 * S
            self.searched_visit(sid, at)
            self.import_log(fmt, [self.log_rec(at_ms=at - 500, **self.DIRECT)], missing=[])
            env = self.evidence(sid)[0]["env"]
            with self.subTest(format=fmt):
                self.assertNotIn(REFERRER_RULE, [h.rule for h in env.hits])
                self.assertIn(REFERRER_RULE, env.unknown)


if __name__ == "__main__":
    unittest.main()
