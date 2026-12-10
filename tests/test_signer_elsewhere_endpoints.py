"""Where a log line was sent, against its page (owner list B4, 0.6.5; Codex's fifth review of B4).

    python3 -I -m unittest discover -s tests -p test_signer_elsewhere_endpoints.py -v      (from the repository root)

A line is its page view's own only when nothing it says of where it was sent disagrees with the page. A port its Host
gives is read by the page's scheme when the log names no scheme: Host: shop.example:443 is not http://shop.example,
whose port is 80 (#1). A scheme the log names is the page's even when the line has no Host (#1). A host that cannot be
read is no page's, an absolute-form target's empty one too, and also beside a page address that names no host (#2). A
page's mark is of its address as a line's host is compared, in lower case and without its scheme's default port: one
page written two ways is one page, whichever of its uploads comes first (#6).
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from test_signer_elsewhere import LogLines, signing_headers  # noqa: E402
from agentcake import addresses, evidence as stored, log_match, visit_batches  # noqa: E402
from agentcake.log_formats import LogRecord  # noqa: E402


def record(target, host, scheme):
    return LogRecord(1, "198.51.100.23", "GET", target, "HTTP/1.1", 200, host, scheme, {})


class TheLinesEndpoints(unittest.TestCase):
    def test_a_port_the_host_gives_stays_when_the_log_names_no_scheme(self):
        self.assertEqual(log_match._line_hosts(record("/account", "Shop.Example:443", None)),
                         ((None, "shop.example:443"),))
        self.assertEqual(log_match._line_hosts(record("/account", "shop.example", None)), ((None, "shop.example"),))

    def test_a_scheme_the_log_names_stays_without_a_host(self):
        self.assertEqual(log_match._line_hosts(record("/account", None, "HTTP")), (("http", None),))
        self.assertEqual(log_match._line_hosts(record("/account", None, None)), ())

    def test_an_absolute_form_target_with_no_host_cannot_be_read(self):
        self.assertEqual(log_match._line_hosts(record("https:///account", "shop.example", "https")),
                         (("https", addresses.UNREADABLE), ("https", "shop.example")))


class Endpoints(LogLines):
    def imported_as(self, path, at, **fields):
        """(session, facts) of the log rows kept after importing one signed page request of path at `at` (Caddy's JSON
        log), its record's fields set as given: h its Host, sc the scheme the log names, u its target (None: none)."""
        from log_samples import SITE_HOST, Truth
        from test_log_match import IMPORT_AT, envelopes, log_rows, signer_directory
        headers = {"user-agent": self.UA, "sec-fetch-mode": "navigate", "sec-fetch-dest": "document",
                   **signing_headers(True)}
        truth = Truth(at, self.IP, "GET", path, "HTTP/2.0", 200, SITE_HOST, "https", headers)
        [envelope] = envelopes("caddy-json", [(truth, None)])
        for raw in envelope["records"]:
            raw.update({name: value for name, value in fields.items() if value is not None})
            for name in [name for name, value in fields.items() if value is None]:
                raw.pop(name, None)
        log_match.record(self.con, envelope, IMPORT_AT, self.c, directory=signer_directory())
        self.con.commit()
        return [(session, facts) for session, _, _, facts in log_rows(self.con)]

    def kept_apart(self, rows):
        [(_, facts)] = rows
        return stored.WEB_BOT_AUTH_ELSEWHERE in facts and stored.WEB_BOT_AUTH not in facts


class APortTheHostGives(Endpoints):
    """#1: an Apache line names no scheme; its Host's port is still the port it was sent to."""

    def test_port_443_is_not_an_http_pages(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"http://{SITE_HOST}/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h=f"{SITE_HOST}:443", sc=None)))

    def test_it_is_an_https_pages(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        self.assertFalse(self.kept_apart(self.imported_as("/account", T0, h=f"{SITE_HOST}:443", sc=None)))

    def test_no_port_is_no_other_ports_page(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}:8443/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h=SITE_HOST, sc=None)))


class ASchemeWithoutAHost(Endpoints):
    """#1: the log names plain HTTP and the line has no Host."""

    def test_it_is_not_an_https_pages(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h=None, sc="http")))

    def test_it_is_an_http_pages(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"http://{SITE_HOST}/account", T0 + 2000)
        self.assertFalse(self.kept_apart(self.imported_as("/account", T0, h=None, sc="http")))


class AHostThatCannotBeRead(Endpoints):
    """#2: an absolute-form target whose host is empty (Caddy logs the target as sent), a Host left open beside a
    page whose address names no host."""

    def test_an_empty_host_of_an_absolute_form_target(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, u="https:///account")))

    def test_beside_a_page_address_with_no_host(self):
        from test_log_match import T0
        self.visit("/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h="[broken")))

    def test_a_readable_one_beside_it_counts_as_before(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit("/account", T0 + 2000)
        self.assertFalse(self.kept_apart(self.imported_as("/account", T0, h=SITE_HOST)))


class OnePageWrittenTwoWays(Endpoints):
    """#6: the mark is of the page's address as a line's host is compared."""

    def test_one_mark(self):
        mark = lambda url: visit_batches.page_mark(addresses.split(url))  # noqa: E731
        self.assertEqual(mark("https://SHOP.example:443/account"), mark("https://shop.example/account"))
        self.assertNotEqual(mark("http://shop.example/account"), mark("https://shop.example/account"))
        self.assertNotEqual(mark("https://shop.example:8443/account"), mark("https://shop.example/account"))
        self.assertNotEqual(mark("https://shop.example/Account"), mark("https://shop.example/account"))

    def test_whichever_upload_comes_first(self):
        """The page view's second upload comes first and the line is matched to it; its first, held back, writes the
        page's host in capitals with its default port: the line stays the visit's own."""
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000, seq=1)
        self.assertFalse(self.kept_apart(self.imported_as("/account", T0)))
        self.visit(f"https://{SITE_HOST.upper()}:443/account", T0 + 2500, seq=0)
        self.assertEqual(list(self.signatures()), ["collector"])


class TheWholeAuthority(unittest.TestCase):
    """Codex's sixth review of B4, #1: a Host, or an absolute-form target's authority, is a host and a port only; one
    that carries a path, a query, a fragment or credentials cannot be read (it names no place a page was sent to)."""

    def test_more_than_a_host_and_a_port(self):
        for text in ("shop.example/ignored", "shop.example/", "shop.example?x", "shop.example#f", "user@shop.example",
                     "user:pw@shop.example"):
            with self.subTest(text=text):
                self.assertIs(addresses.host(text, "https"), addresses.UNREADABLE)
        self.assertEqual(addresses.host("Shop.Example:8443", "https"), "shop.example:8443")


class OnePlaceTheLineNames(Endpoints):
    """Codex's sixth review of B4, #1: what a line says of where it was sent is compared with itself as well as with
    its page, and a page address whose scheme has hosts but names none (https:///account) is no line's page."""

    def test_two_schemes_beside_a_page_address_with_none(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"//{SITE_HOST}/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, u=f"https://{SITE_HOST}/account", sc="http")))

    def test_two_hosts_beside_a_page_address_with_none(self):
        from test_log_match import T0
        self.visit("/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, u="https://a.example/account",
                                                         h="b.example", sc="https")))

    def test_one_host_written_two_ways_beside_it_counts_as_before(self):
        from test_log_match import T0
        self.visit("/account", T0 + 2000)
        self.assertFalse(self.kept_apart(self.imported_as("/account", T0, u="https://a.example/account",
                                                          h="A.example:443", sc=None)))

    def test_a_host_with_a_path(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h=f"{SITE_HOST}/ignored")))

    def test_an_https_page_address_with_no_host(self):
        from test_log_match import T0
        self.visit("https:///account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h="other.example")))

    def test_the_same_with_no_host_from_the_line(self):
        from test_log_match import T0
        self.visit("https:///account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h=None)))


if __name__ == "__main__":
    unittest.main()
