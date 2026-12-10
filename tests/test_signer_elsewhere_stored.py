"""Where a log line's signature is kept apart, beyond the line's own match (owner list B4, 0.6.5; the review of B4).

    python3 -I -m unittest discover -s tests -p test_signer_elsewhere_stored.py -v      (from the repository root)

The hosts a line's request names are its absolute-form target's own (a server reads it so: RFC 9112 3.2.2) and its
Host, which the signature is checked with, each with the scheme it came by when the line says (its target's, the
log's): a line is its page view's own only when each is the page view's host, by the page's scheme (where it was sent
beyond its host: tests/test_signer_elsewhere_endpoints.py). A host keeps its
port unless it is its scheme's default (an authority's, RFC 9110 4.2.3), and a name is compared in its ASCII form
(IDNA) where that form writes it back; IDNA 2003 writes some names (ß as ss) as no browser does, and those are
compared as they are. One that cannot be read is no page's. A line matched as its page view's own keeps a mark of
the page it matched ("wba_own"), whatever the length of its path, and is its own while its page view's first URL is
that page: an upload that comes late can make another the first. A line kept before 0.6.5, whose signature counted
whatever page view it matched, is kept apart when its visit is judged again if its path is not its page view's (its
host was not kept), or cannot show it: a path kept as long as its cap may be the start of another. So is a line whose
page view's address was cut at its cap, now as then. One of the
visit's own results is the same as a line's kept apart only when every field is, as JSON writes them (true is not 1, a
field left out is not one given as null). A line kept apart disagrees by both signers it names, the one it claims and
the one that signed. The evaluation's tables keep it with the collector half, whose requests it is read with
(tests/test_signer_elsewhere.py has the rest).
"""
import json
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from test_signer_elsewhere import LogLines  # noqa: E402
from verdict_cases import CHROME_MAC, MANUS, declared, evidence, too_little, verified  # noqa: E402
from test_signer_elsewhere import FORGED  # noqa: E402
from agentcake import addresses, evidence as stored, log_match, visit_batches  # noqa: E402
from agentcake.detect import verdict, webbotauth  # noqa: E402
from agentcake.evaluation import evidence as evidence_builder  # noqa: E402
from agentcake.log_formats import LogRecord  # noqa: E402


def record(target, host):
    return LogRecord(1, "198.51.100.23", "GET", target, "HTTP/2.0", 200, host, "https", {})


class TheLinesHosts(unittest.TestCase):
    def test_an_absolute_form_target_names_its_own_host_and_the_host_too(self):
        """And the scheme the log gives, with no Host too (Codex's fifth review of B4, #1)."""
        self.assertEqual(log_match._line_hosts(record("https://other.example/account", None)),
                         (("https", "other.example"), ("https", None)))
        self.assertEqual(log_match._line_hosts(record("https://Other.Example:8443/a?b=1", "shop.example")),
                         (("https", "other.example:8443"), ("https", "shop.example")))
        self.assertEqual(log_match._line_hosts(record("HTTPS://shop.example/a", "Shop.Example:443")),
                         (("https", "shop.example"),))

    def test_else_its_host_names_it(self):
        """With no Host the scheme the log gives still says where it was sent (Codex's fifth review of B4, #1), and
        an absolute-form target with no host cannot be read (#2)."""
        self.assertEqual(log_match._line_hosts(record("/account", "Shop.Example:443")), (("https", "shop.example"),))
        self.assertEqual(log_match._line_hosts(record("https:///account", "shop.example")),
                         (("https", addresses.UNREADABLE), ("https", "shop.example")))
        self.assertEqual(log_match._line_hosts(record("/account", None)), (("https", None),))

    def test_a_port_not_its_schemes_default_is_the_hosts(self):
        """The signature's @authority keeps it too (httpsig.py): https://shop.example and :8443 are two sites."""
        self.assertEqual(log_match._line_hosts(record("/account", "shop.example:8443")),
                         (("https", "shop.example:8443"),))
        self.assertEqual(log_match._line_hosts(record("http://Shop.Example:80/a", None)),  # sent by https: no page's
                         (("http", "shop.example"), ("https", None)))
        self.assertEqual(log_match._line_hosts(record("http://shop.example:443/a", None)),
                         (("http", "shop.example:443"), ("https", None)))
        self.assertEqual(addresses.host("[2001:DB8::1]:8443", "https"), "[2001:db8::1]:8443")
        self.assertEqual(addresses.host("shop.example:8443"), "shop.example:8443")

    def test_a_host_comes_by_the_scheme_the_line_says(self):
        """A log that names no scheme leaves it unknown: its Host keeps any port it gives, read by the page's scheme
        when it is compared (tests/test_signer_elsewhere_endpoints.py)."""
        plain = LogRecord(1, "198.51.100.23", "GET", "/account", "HTTP/1.1", 200, "shop.example", "HTTP", {})
        self.assertEqual(log_match._line_hosts(plain), (("http", "shop.example"),))
        unknown = LogRecord(1, "198.51.100.23", "GET", "/account", "HTTP/1.1", 200, "shop.example:80", None, {})
        self.assertEqual(log_match._line_hosts(unknown), ((None, "shop.example:80"),))

    def test_an_authority_that_cannot_be_read_is_no_pages(self):
        """Codex's fourth review of B4, #3: a target or a Host given but not readable cannot show it is the page's."""
        for text in ("[broken", ":8080", "shop.example:abc", "[2001:db8::1"):
            with self.subTest(text=text):
                self.assertIs(addresses.host(text, "https"), addresses.UNREADABLE)
        self.assertIsNone(addresses.host("", "https"))
        self.assertIsNone(addresses.host(None, "https"))
        self.assertEqual(log_match._line_hosts(record("https://[broken/account", "shop.example")),
                         (("https", addresses.UNREADABLE), ("https", "shop.example")))

    def test_a_name_is_compared_in_its_ascii_form(self):
        self.assertEqual(addresses.host("bücher.example"), "xn--bcher-kva.example")
        self.assertEqual(addresses.host("XN--BCHER-KVA.example"), "xn--bcher-kva.example")

    def test_one_idna_2003_writes_as_no_browser_does_is_compared_as_it_is(self):
        self.assertEqual(addresses.host("faß.example"), "faß.example")
        self.assertNotEqual(addresses.host("faß.example"), addresses.host("fass.example"))


class AbsoluteTarget(LogLines):
    def test_a_line_whose_target_names_another_host_is_kept_apart(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, "https://other.example/account", T0)
        self.assertNotIn(stored.WEB_BOT_AUTH, facts)
        self.assertIn(stored.WEB_BOT_AUTH_ELSEWHERE, facts)

    def test_a_line_whose_target_and_host_disagree_is_kept_apart(self):
        """Its target names the page view's host and its Host another, which the signature was checked with."""
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported("other.example", f"https://{SITE_HOST}/account", T0)
        self.assertNotIn(stored.WEB_BOT_AUTH, facts)
        self.assertIn(stored.WEB_BOT_AUTH_ELSEWHERE, facts)

    def test_one_that_names_its_page_views_host_counts(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, f"https://{SITE_HOST}/account", T0)
        self.assertIn(stored.WEB_BOT_AUTH, facts)


class AnotherPort(LogLines):
    def test_a_line_on_another_port_of_the_host_is_kept_apart(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(f"{SITE_HOST}:8443", "/account", T0)
        self.assertNotIn(stored.WEB_BOT_AUTH, facts)
        self.assertIn(stored.WEB_BOT_AUTH_ELSEWHERE, facts)

    def test_its_schemes_default_port_is_the_same_host(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(f"{SITE_HOST}:443", "/account", T0)
        self.assertEqual(facts[stored.WEB_BOT_AUTH]["outcome"], "verified")


class AnotherScheme(LogLines):
    """Codex's fourth review of B4, #3: http://shop.example (port 80) and https://shop.example (port 443) are two
    endpoints of one host."""

    def test_a_line_over_plain_http_is_kept_apart_from_an_https_page(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, "/account", T0, scheme="http")
        self.assertNotIn(stored.WEB_BOT_AUTH, facts)
        self.assertIn(stored.WEB_BOT_AUTH_ELSEWHERE, facts)

    def test_one_over_http_is_an_http_pages_own(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"http://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, "/account", T0, scheme="http")
        self.assertIn(stored.WEB_BOT_AUTH, facts)


class AnUnreadableHost(LogLines):
    def test_a_line_whose_target_names_a_host_that_cannot_be_read_is_kept_apart(self):
        """Its path and Host are the page view's, its absolute-form target's host cannot be read (#3 too)."""
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, "https://[broken/account", T0)
        self.assertNotIn(stored.WEB_BOT_AUTH, facts)
        self.assertIn(stored.WEB_BOT_AUTH_ELSEWHERE, facts)

    def test_a_line_whose_host_cannot_be_read_is_kept_apart(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        [(_, facts)] = self.imported("[broken", "/account", T0)
        self.assertNotIn(stored.WEB_BOT_AUTH, facts)
        self.assertIn(stored.WEB_BOT_AUTH_ELSEWHERE, facts)


class AFreshMatch(LogLines):
    def test_a_line_of_its_page_views_path_as_long_as_the_cap_counts_when_judged(self):
        """Matched on import with its whole path, as long as the cap its path is kept at: its own when judged too."""
        from agentcake.datafiles import sizes
        from log_samples import SITE_HOST
        from test_log_match import T0
        long = "/" + "a" * (sizes()["max_chars"]["token_path"] - 1)
        self.visit(f"https://{SITE_HOST}{long}", T0 + 2000)
        [(_, facts)] = self.imported(SITE_HOST, long, T0)
        self.assertEqual(facts[stored.WEB_BOT_AUTH_OWN], visit_batches.page_mark(addresses.split(
            f"https://{SITE_HOST}{long}")))
        self.assertEqual(list(self.signatures()), ["collector"])


class ALateUpload(LogLines):
    """A page view's first URL is that of its first upload (by seq): one the network held back can come after a line
    was matched and make another page the first. A line matched as its page view's own is its own while the page view's
    first URL is the page it matched (Codex's fourth review of B4, #1)."""

    def judged(self):
        from agentcake.detect import verdict as judge
        found, _, _ = stored.session_evidence(self.con, "s1", self.c)
        return judge.decide(found)["class"]

    def test_a_line_matched_to_a_page_a_late_upload_replaced_is_kept_apart(self):
        """A signature that does not verify, of /cart, the page view's first URL when it came; /account came late,
        as the page view's first upload: counted it is an Agent (impersonation), kept apart Too little data."""
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/cart", T0 + 2000, seq=1)
        [(_, facts)] = self.imported(SITE_HOST, "/cart", T0, signed=FORGED)
        self.assertIn(stored.WEB_BOT_AUTH_OWN, facts)
        self.assertEqual((list(self.signatures()), self.judged()), (["collector"], "agent"))
        self.visit(f"https://{SITE_HOST}/account", T0 + 2500, seq=0)
        self.assertEqual((list(self.signatures()), self.judged()), (["elsewhere"], "too_little_data"))

    def test_one_whose_page_a_late_upload_kept_stays_its_own(self):
        """The late upload's URL is the same page with another query, which no line is matched by."""
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/cart?step=2", T0 + 2000, seq=1)
        self.imported(SITE_HOST, "/cart", T0)
        self.visit(f"https://{SITE_HOST}/cart?step=1", T0 + 2500, seq=0)
        self.assertEqual(list(self.signatures()), ["collector"])


class KeptBefore065(LogLines):
    """0.6.4 kept every matched line's result under "wba", its own, and no more: the stored rows are written back so."""

    def as_before(self):
        for rowid, text in self.con.execute("SELECT rowid, facts FROM requests WHERE seq IS NULL").fetchall():
            facts = json.loads(text)
            if stored.WEB_BOT_AUTH_ELSEWHERE in facts or stored.WEB_BOT_AUTH_OWN in facts:
                apart = facts.pop(stored.WEB_BOT_AUTH_ELSEWHERE, None)
                facts[stored.WEB_BOT_AUTH] = apart or facts[stored.WEB_BOT_AUTH]
                facts.pop(stored.WEB_BOT_AUTH_OWN, None)
                self.con.execute("UPDATE requests SET facts=? WHERE rowid=?", (json.dumps(facts), rowid))
        self.con.commit()

    def test_a_line_of_another_path_is_kept_apart_when_judged_again(self):
        from log_samples import SIGNER_HOST, SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        self.imported(SITE_HOST, "/research", T0)
        self.as_before()
        found = self.signatures()
        self.assertEqual((list(found), found["elsewhere"].signer), (["elsewhere"], SIGNER_HOST))

    def test_a_line_whose_kept_path_was_cut_is_kept_apart_when_judged_again(self):
        """Its path goes on after the cap it was kept at, where its page view's ends: what was kept is the page's
        path, and only its length tells that the line's may be another (Opus's review of B4, #6)."""
        from agentcake.datafiles import sizes
        from log_samples import SITE_HOST
        from test_log_match import T0
        long = "/" + "a" * (sizes()["max_chars"]["token_path"] - 1)
        self.visit(f"https://{SITE_HOST}{long}", T0 + 2000)
        self.imported(SITE_HOST, f"{long}/research", T0)
        self.as_before()
        self.assertEqual(list(self.signatures()), ["elsewhere"])

    def test_a_line_whose_kept_path_is_as_long_as_the_cap_is_kept_apart_when_judged_again(self):
        """Its path may be the start of a longer one: which page view's own it was is not known."""
        from agentcake.datafiles import sizes
        from log_samples import SITE_HOST
        from test_log_match import T0
        long = "/" + "a" * (sizes()["max_chars"]["token_path"] - 1)
        self.visit(f"https://{SITE_HOST}{long}", T0 + 2000)
        self.imported(SITE_HOST, long, T0)
        self.as_before()
        self.assertEqual(list(self.signatures()), ["elsewhere"])

    def test_a_line_of_its_page_views_path_counts_as_before(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        self.imported(SITE_HOST, "/account", T0)
        self.as_before()
        self.assertEqual(list(self.signatures()), ["collector"])


class ACutAddress(LogLines):
    def test_a_line_of_the_path_a_cut_address_shows_is_kept_apart(self):
        """The page view's address was cut at its cap: the path it shows may be the start of a longer one."""
        from agentcake import addresses
        from agentcake.datafiles import sizes
        from log_samples import SITE_HOST
        from test_log_match import T0
        url = f"https://{SITE_HOST}/" + "a" * sizes()["max_chars"]["url"]
        self.visit(url, T0 + 2000)
        shown = addresses.split(url[:sizes()["max_chars"]["url"]]).path
        [(_, facts)] = self.imported(SITE_HOST, shown, T0)
        self.assertNotIn(stored.WEB_BOT_AUTH, facts)
        self.assertIn(stored.WEB_BOT_AUTH_ELSEWHERE, facts)


def result(alg):
    return {"outcome": "declared", "code": "unsupported-algorithm", "signer": "api.manus.im", "keyid": "k1",
            "label": "sig1", "via": None, "claimed": "api.manus.im", "facts": {"alg": alg}}


class SameInEveryField(unittest.TestCase):
    def test_true_is_not_1(self):
        facts = [{stored.WEB_BOT_AUTH_ELSEWHERE: result(True)}, {stored.WEB_BOT_AUTH: result(1)}]
        self.assertEqual(list(stored._signatures(facts, {}, 0)), ["elsewhere"])
        facts = [{stored.WEB_BOT_AUTH_ELSEWHERE: result(1)}, {stored.WEB_BOT_AUTH: result(1)}]
        self.assertEqual(list(stored._signatures(facts, {}, 0)), ["collector"])

    def test_a_field_left_out_is_not_one_given_as_null(self):
        own = {name: value for name, value in result(1).items() if name != "via"}
        facts = [{stored.WEB_BOT_AUTH_ELSEWHERE: result(1)}, {stored.WEB_BOT_AUTH: own}]
        self.assertEqual(list(stored._signatures(facts, {}, 0)), ["elsewhere"])


class BothSigners(unittest.TestCase):
    def test_the_signer_that_signed_disagrees_too(self):
        """A line verified by ChatGPT's key while its Signature-Agent, not covered, claims Manus: kept apart, both
        names disagree with the page's Manus, so no name is agreed on."""
        line = webbotauth.Verification(webbotauth.VERIFIED, "verified-by-key", "chatgpt.com", "key-1", "sig1",
                                       webbotauth.BY_KEY, "api.manus.im", {"covers": '"@authority"'})
        found = verdict.decide(evidence(uas=MANUS, signatures={"elsewhere": line}, behavior_result=too_little()))
        self.assertEqual((found["class"], found["name"]), ("too_little_data", None))
        [disagree] = [r for r in found["reasons"] if r["id"] == "name.disagree"]
        self.assertIn("chatgpt", disagree["facts"]["names"])


class TheEvaluationsHalves(unittest.TestCase):
    def test_a_line_kept_apart_is_read_with_the_collector_half(self):
        case = evidence(uas=CHROME_MAC, signatures={"elsewhere": verified("chatgpt.com"),
                                                    "server": declared("api.manus.im")})
        for halves, kept in ((["page", "collector", "server"], ["elsewhere", "server"]),
                             (["collector"], ["elsewhere"]), (["page", "server"], ["server"]), (["page"], [])):
            with self.subTest(halves=halves):
                self.assertEqual(list(evidence_builder.keep(case, halves=halves)["signatures"]), kept)


if __name__ == "__main__":
    unittest.main()
