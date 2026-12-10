"""Where a line says it was sent, read as its signature's check reads it (owner list B4, 0.6.5; Codex's eighth review
of B4, #1 to #4 and #6).

    python3 -I -m unittest discover -s tests -p test_signer_elsewhere_authority.py -v      (from the repository root)

A log that writes the Host twice gives the line the Host header as sent (nginx's $http_host, Apache's %{Host}i), the
@authority its client signed, and the name the server gives it ($host, %V) only when the line has no header: never the
two together, whose signature could not be checked (#1) and which could pass the Host's cap (#6). nginx reads a
variable's name in any case: $http_HOST is the Host as sent (#2). A name loses one final dot, an IP literal none, and
a literal's zone stays as written (#3). A host with a character no authority holds names no place; so does a page
address with a tab or a line break, which urlsplit removes before it is read (#4).
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from test_signer_elsewhere_endpoints import Endpoints  # noqa: E402
from agentcake import addresses, evidence as stored, log_formats, logs, visit_batches  # noqa: E402
from agentcake.detect import webbotauth  # noqa: E402

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"
NGINX = '$remote_addr [$msec] "$request" $status $scheme {} "$http_user_agent"'
APACHE = '%a [%{{msec}}t] "%r" %>s {} "%{{User-Agent}}i"'


def nginx(hosts, values, target="/p"):
    line = f'198.51.100.23 [1796000000.000] "GET {target} HTTP/1.1" 200 https {values} "{UA}"'
    return log_formats.from_nginx(NGINX.format(hosts)).parse(line)


def apache(hosts, values, target="/p"):
    line = f'198.51.100.23 [1796000000000] "GET {target} HTTP/1.1" 200 {values} "{UA}"'
    return log_formats.from_apache(APACHE.format(hosts)).parse(line)


def mark(url):
    return visit_batches.page_mark(addresses.split(url))


class TheHostAsSent(unittest.TestCase):
    """#1, #2 and #6: the Host header when the line has it."""

    def test_the_header_in_either_order(self):
        for hosts, values in (('$host "$http_host"', 'shop.example "shop.example:8443"'),
                              ('"$http_host" $host', '"shop.example:8443" shop.example')):
            with self.subTest(hosts=hosts):
                self.assertEqual(nginx(hosts, values).host, "shop.example:8443")
        self.assertEqual(apache('%V "%{Host}i"', 'shop.example "shop.example:8443"').host, "shop.example:8443")

    def test_the_servers_name_when_the_line_has_no_header(self):
        self.assertEqual(nginx('$host "$http_host"', 'shop.example "-"').host, "shop.example")
        self.assertEqual(apache('%V "%{Host}i"', 'shop.example "-"').host, "shop.example")

    def test_one_place_written_two_ways_is_the_host_as_sent(self):
        found = apache('"%{Host}i" %V', '"shop.example:443" shop.example', target="https://shop.example/p")
        self.assertEqual(found.host, "shop.example:443")

    def test_a_long_host_fits_as_before(self):
        name = "a" * 60 + "." + "b" * 60 + ".example"
        found = nginx('$host "$http_host"', f'{name} "{name}:8443"')
        self.assertEqual(found.host, f"{name}:8443")
        self.assertTrue(logs.fits(logs.to_json(found)))

    def test_nginx_reads_a_variables_name_in_any_case(self):
        self.assertEqual(nginx('$host "$http_HOST"', 'shop.example "shop.example:8443"').host, "shop.example:8443")
        self.assertEqual(nginx('"$HTTP_HOST"', '"shop.example:8443"').host, "shop.example:8443")
        self.assertEqual(nginx("$HOST", "shop.example").host, "shop.example")


class TheSignatureCheckedAsSigned(Endpoints):
    """#1: the Host the line gives is the one its signature is checked against."""

    def test_one_place_written_two_ways_verifies(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        page = f"https://{SITE_HOST}/account"
        found = apache('"%{Host}i" %V', f'"{SITE_HOST}:443" {SITE_HOST}', target=page)
        self.visit(page, T0 + 2000)
        [(_, facts)] = self.imported_as("/account", T0, h=found.host, sc=None, u=page)
        self.assertEqual(facts[stored.WEB_BOT_AUTH]["outcome"], webbotauth.VERIFIED)


class AnAuthorityRead(unittest.TestCase):
    """#3 and #4: a host read by an authority's grammar (RFC 3986 3.2.2, RFC 6874 2)."""

    def test_a_name_loses_one_final_dot(self):
        self.assertEqual(addresses.host("shop.example.", "https"), "shop.example")
        self.assertIs(addresses.host("shop.example..", "https"), addresses.UNREADABLE)

    def test_a_literals_zone_stays_as_written(self):
        zone = addresses.host("[fe80::1%25en0]", "https")
        self.assertEqual(zone, "[fe80::1%25en0]")
        self.assertNotEqual(addresses.host("[fe80::1%25en0.]", "https"), zone)
        self.assertNotEqual(addresses.host("[fe80::1%25EN0]", "https"), zone)
        self.assertNotEqual(mark("https://[fe80::1%25en0.]/p"), mark("https://[fe80::1%25en0]/p"))

    def test_a_character_no_authority_holds_names_no_place(self):
        for text in ("bad|host", "shop<example", "shop>example", 'shop"example', "shop{example}", "shop\\example",
                     "shop^example", "shop`example", "shop[1].example", "[2001:db8::1]x", "[2001:db8::1]]",
                     "[fe80::1%25en|0]"):
            with self.subTest(text=text):
                self.assertIs(addresses.host(text, "https"), addresses.UNREADABLE)

    def test_hosts_an_authority_holds_read_as_before(self):
        for text, read in (("shop_1.example", "shop_1.example"), ("xn--bcher-kva.example", "xn--bcher-kva.example"),
                           ("[2001:db8::1]:8443", "[2001:db8::1]:8443"), ("198.51.100.7", "198.51.100.7"),
                           ("Shop.Example:443", "shop.example"), ("bücher.example", "xn--bcher-kva.example")):
            with self.subTest(text=text):
                self.assertEqual(addresses.host(text, "https"), read)


class PagesAndLinesThatNameNoPlace(Endpoints):
    """#3 and #4: kept apart."""

    def test_two_zones_stay_two(self):
        from test_log_match import T0
        self.visit("https://[fe80::1%25en0]/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h="[fe80::1%25en0.]")))

    def test_a_host_with_a_character_no_authority_holds(self):
        from test_log_match import T0
        self.visit("/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h="bad|host")))

    def test_a_page_address_with_a_tab(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST[:3]}\t{SITE_HOST[3:]}/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0)))


if __name__ == "__main__":
    unittest.main()
