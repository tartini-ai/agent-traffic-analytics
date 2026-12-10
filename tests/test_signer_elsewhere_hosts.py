"""A host read whole, or not at all (owner list B4, 0.6.5; Codex's seventh review of B4, #1 and #2).

    python3 -I -m unittest discover -s tests -p test_signer_elsewhere_hosts.py -v      (from the repository root)

A line is its page view's own only when what it says of where it was sent is read whole. urlsplit drops a ? or a #
that nothing follows and removes tabs and line breaks, so a Host with one of them, a space or a control character
names no place (#1). A log that writes the Host twice (nginx's $host beside $http_host, Apache's %V beside %{Host}i)
gives the line the Host as sent, with the port $host leaves out (#1; so since Codex's eighth review, whose
test_signer_elsewhere_authority.py has the rest). An IP literal keeps its brackets, as @authority writes it, so a host
reads the same when read again: two IPv6 addresses stay two, and one written with and without its scheme's default
port stays one; a literal that is not an IPv6 address (urlsplit takes [v1.example] for a future one) names no place,
and no page is its DNS name's (#2).
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from test_signer_elsewhere_endpoints import Endpoints  # noqa: E402
from agentcake import addresses, log_formats, log_match, visit_batches  # noqa: E402

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"
NGINX = '$remote_addr [$msec] "$request" $status $scheme {} "$http_user_agent"'
APACHE = '%a [%{{msec}}t] "%r" %>s {} "%{{User-Agent}}i"'


def mark(url):
    return visit_batches.page_mark(addresses.split(url))


class AHostReadWhole(unittest.TestCase):
    """#1: what urlsplit drops or removes."""

    def test_names_no_place(self):
        for text in ("shop.example?", "shop.example#", "shop.\texample", "shop.example\n", "shop.example\r",
                     "shop.example ", " shop.example", "shop.example shop.example:8443", "shop.exa\x00mple",
                     "shop.example\x7f"):
            with self.subTest(text=text):
                self.assertIs(addresses.host(text, "https"), addresses.UNREADABLE)

    def test_a_host_and_a_port_read_as_before(self):
        self.assertEqual(addresses.host("Shop.Example.:443", "https"), "shop.example")
        self.assertEqual(addresses.host("shop.example:8443", "https"), "shop.example:8443")
        self.assertEqual(addresses.host("bücher.example", "https"), "xn--bcher-kva.example")
        self.assertEqual(addresses.host("198.51.100.7:80", "http", default=True), "198.51.100.7:80")


class AHostWithAnEmptyQuery(Endpoints):
    def test_is_no_pages(self):
        from log_samples import SITE_HOST
        from test_log_match import T0
        self.visit(f"https://{SITE_HOST}/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, h=f"{SITE_HOST}?")))


class TheHostLoggedTwice(unittest.TestCase):
    """#1: nginx's $host has no port; $http_host is the Host as sent, which the signature's check reads."""

    def nginx(self, hosts, values, scheme="https"):
        line = f'198.51.100.23 [1796000000.000] "GET /p HTTP/1.1" 200 {scheme} {values} "{UA}"'
        return log_formats.from_nginx(NGINX.format(hosts)).parse(line)

    def read(self, found):
        return log_match._line_hosts(found)

    def test_the_host_as_sent(self):
        found = self.nginx('$host "$http_host"', 'shop.example "shop.example:8443"')
        self.assertEqual(self.read(found), (("https", "shop.example:8443"),))

    def test_in_either_order(self):
        found = self.nginx('"$http_host" $host', '"shop.example:8443" shop.example')
        self.assertEqual(self.read(found), (("https", "shop.example:8443"),))

    def test_one_place_written_two_ways(self):
        found = self.nginx('$host "$http_host"', 'shop.example "Shop.Example:443"')
        self.assertEqual(self.read(found), (("https", "shop.example"),))

    def test_one_given(self):
        found = self.nginx('$host "$http_host"', '- "shop.example:8443"')
        self.assertEqual(self.read(found), (("https", "shop.example:8443"),))

    def test_apache(self):
        line = f'198.51.100.23 [1796000000000] "GET /p HTTP/1.1" 200 shop.example "shop.example:8443" "{UA}"'
        found = log_formats.from_apache(APACHE.format('%V "%{Host}i"')).parse(line)
        self.assertEqual(self.read(found), ((None, "shop.example:8443"),))


class AnIPLiteral(unittest.TestCase):
    """#2: brackets kept, so a host reads the same when read again."""

    def test_keeps_its_brackets(self):
        self.assertEqual(addresses.host("[2001:DB8:0::1]", "https"), "[2001:db8::1]")
        self.assertEqual(addresses.host("[2001:db8::1]:443", "https"), "[2001:db8::1]")
        self.assertEqual(addresses.host("[2001:db8::1]:8443", "https"), "[2001:db8::1]:8443")
        self.assertEqual(addresses.host("[2001:db8::1]", "https", default=True), "[2001:db8::1]:443")

    def test_reads_the_same_read_again(self):
        for text in ("[2001:db8::1]", "[2001:db8::1]:8443", "shop.example", "shop.example:8443", "198.51.100.7"):
            with self.subTest(text=text):
                once = addresses.host(text, "https")
                self.assertEqual(addresses.host(once, "https"), once)
                self.assertNotEqual(addresses.host(once, "https", default=True), addresses.UNREADABLE)

    def test_no_ipv6_address_names_no_place(self):
        self.assertIs(addresses.host("[v1.example]", "https"), addresses.UNREADABLE)
        self.assertNotEqual(mark("https://[v1.example]/account"), mark("https://v1.example/account"))
        self.assertEqual(mark("https://[2001:DB8::1]:443/account"), mark("https://[2001:db8::1]/account"))


class IPv6Pages(Endpoints):
    def test_two_addresses_stay_two(self):
        from test_log_match import T0
        self.visit("/account", T0 + 2000)
        self.assertTrue(self.kept_apart(self.imported_as("/account", T0, u="https://[2001:db8::1]/account",
                                                         h="[2001:db8::2]")))

    def test_one_address_with_its_default_port_stays_one(self):
        from test_log_match import T0
        self.visit("https://[2001:db8::1]/account", T0 + 2000)
        self.assertFalse(self.kept_apart(self.imported_as("/account", T0, u="https://[2001:db8::1]/account",
                                                          h="[2001:db8::1]:443", sc=None)))


if __name__ == "__main__":
    unittest.main()
