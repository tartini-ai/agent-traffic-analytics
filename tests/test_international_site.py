"""A website whose name is beyond ASCII, such as bücher.example, and a page address typed as the address bar shows it.

    python3 -I -m unittest discover -s tests -p test_international_site.py -v      (from the AgentCake folder)

Browsers write such a name in its ASCII form, xn--bcher-kva.example, in every address and header (the URL standard's
domain to ASCII, https://url.spec.whatwg.org/#concept-domain-to-ascii). site_domain keeps it as typed, and whatever
compares it with what a browser sent, or goes to the website itself, reads it as sent (agentcake/site_origin.py): the
uploads of the website's pages, the name signers sign for, doctor's self-check and the script tags it accepts.
"""
import http.client
import os
import sys
import tempfile
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
import long_input  # noqa: E402
from agentcake import collect, config, doctor_live, doctor_public, doctor_site, site_origin, site_setup  # noqa: E402
from agentcake.site_origin import OTHER, SITE  # noqa: E402
from doctor_live_fixtures import HTTPPage  # noqa: E402

# site_domain as typed: its pages' host in Firefox 157, WebKit 27.2 and Chromium 149 (IANA's test names among them)
TYPED = {
    "b\u00fccher.example": "xn--bcher-kva.example",
    "www.B\u00dcCHER.example": "xn--bcher-kva.example",
    "bu\u0308cher.example:8443": "xn--bcher-kva.example",  # the u and its two dots as two characters (macOS)
    "stra\u00dfe.example": "xn--strae-oqa.example",  # its own name since IDNA 2008, not strasse
    "STRA\u1e9eE.example": "xn--strae-oqa.example",
    "\u039f\u0394\u039f\u03a3.example": "xn--pxavbq.example",
    "\u03bf\u03b4\u03bf\u03c2.example": "xn--pxavbm.example",  # a final sigma is a letter of its own
    "\u03f2.example": "xn--4xa.example",
    "\u4f8b\u5b50.\u6d4b\u8bd5": "xn--fsqu00a.xn--0zwm56d",
    "\u4f8b\u3048\u3002\u30c6\u30b9\u30c8": "xn--r8jz45g.xn--zckzah",  # the dot of a Japanese keyboard
    "\uc2e4\ub840.\ud14c\uc2a4\ud2b8": "xn--9n2bp8q.xn--9t4b11yi5a",
    "\u0645\u062b\u0627\u0644.\u0625\u062e\u062a\u0628\u0627\u0631": "xn--mgbh0fb.xn--kgbechtv",
    "\u0909\u0926\u093e\u0939\u0930\u0923.\u092d\u093e\u0930\u0924": "xn--p1b6ci4b4b3a.xn--h2brj9c",  # vowel signs
    "\u0646\u0627\u0645\u0647\u200c\u0627\u06cc.example": "xn--mgba3gch31f060k.example",  # a joiner in the word
    "\uff53\uff48\uff4f\uff50.example": "shop.example",  # full-width letters
    "i\u2764\ufe0f.example": "xn--i-7iq.example",  # an emoji as a phone types it
}
NAME, SENT, PREFIX = "B\u00fccher.example", "xn--bcher-kva.example", "/cake"


def classify(domain, batch_url=None, origin=None):
    headers = http.client.HTTPMessage()
    if origin:
        headers["Origin"] = origin
    return site_origin.classify(headers, batch_url, {"site_domain": domain}, True)


class Uploads(unittest.TestCase):
    def test_the_websites_pages_are_its_own(self):
        for typed, sent in TYPED.items():
            with self.subTest(typed=ascii(typed)):
                for host in (sent, f"www.{sent}:8443"):
                    self.assertEqual(classify(typed, origin="https://" + host), SITE)
                self.assertEqual(classify(typed, origin="https://xn--nxasmq6b.example"), OTHER)
                self.assertEqual(classify(sent, batch_url=f"https://{typed.lower()}/"), SITE)

    def test_an_origin_is_read_in_bounded_time_on_long_input(self):
        for label in ("\u00e9", "\u00e9.", "\u00bc", "\ufdfa."):
            for where in ("origin", "batch_url"):
                found, took = long_input.seconds(
                    lambda: classify(NAME, **{where: "https://" + long_input.repeated(label)}))
                self.assertEqual(found, OTHER)
                self.assertLess(took, long_input.LONG_INPUT_S, (ascii(label), where))

    def test_signers_sign_for_the_name_as_sent(self):
        self.assertEqual(collect.site_authorities({"site_domain": NAME}), [SENT, "www." + SENT])


class Setting(unittest.TestCase):
    def test_a_name_in_any_script_is_kept_as_typed(self):
        for name in TYPED:
            self.assertEqual(config.coerce("site_domain", name), name, ascii(name))
        self.assertEqual(config.coerce("site_domain", f"HTTPS://{NAME}/"), NAME)
        self.assertEqual(config.coerce("site_domain", "Https://shop.example"), "shop.example", "as a phone types it")

    def test_what_no_domain_name_holds_is_refused(self):
        for typed in ("b\u00fccher example.com", "b\u00fccher\u00a0.example", "b\u00fccher.example/shop",
                      "b\u00fccher..example", "b\u00fccher.example:http", "info@b\u00fccher.example",
                      "\u202eb\u00fccher.example", "\u00fc" * 60 + ".example"):
            with self.subTest(typed=ascii(typed)), self.assertRaises(ValueError):
                config.coerce("site_domain", typed)


class Doctor(unittest.TestCase):
    C = dict(config.DEFAULTS, public_listen="0.0.0.0:8080", path_prefix=PREFIX, site_domain=NAME, site_key="ck_i")

    def test_the_self_check_goes_to_the_name_as_sent(self):
        net = object()
        with mock.patch.object(doctor_public, "send_self_check") as send, \
                mock.patch.object(doctor_public, "upload_lines"):
            doctor_public.path_checks(self.C, {}, net)
        send.assert_called_once_with(self.C, {}, net, f"https://{SENT}{PREFIX}/collect", "https://" + SENT)
        self.assertIn(f"https://{SENT}{PREFIX}/", doctor_public.public_header(self.C))

    def test_a_page_may_name_the_script_either_way(self):
        self.assertEqual(site_setup.plugin_address(self.C), f"https://{SENT}{PREFIX}")
        for host in (SENT, "www." + SENT, NAME, NAME.lower(), "www." + NAME):
            self.assertIn(f"https://{host}{PREFIX}/cake.js", doctor_site.script_addresses(self.C), host)


class PageAddress(unittest.TestCase):
    """The page `doctor --url` opens, typed as a browser shows it: its path and query go in UTF-8, percent-encoded."""

    def test_it_opens_as_in_a_browser(self):
        page = HTTPPage(b"<!doctype html><title>shop</title>")
        self.addCleanup(page.close)
        for path in ("/sch\u00f6ne-seite", "/\u5546\u54c1/?q=\u8336", "/a page", "/sch%C3%B6n?a=b&c=%26"):
            with self.subTest(path=ascii(path)):
                self.assertEqual(doctor_live.open_page(f"http://127.0.0.1:{page.port}{path}", {}, 10).status, 200)

    def test_the_address_as_sent(self):
        for typed, sent in (("https://me@stra\u00dfe.example:8443/\u00fc?q=\u00fc%20+",
                             "https://me@xn--strae-oqa.example:8443/%C3%BC?q=%C3%BC%20+"),
                            ("http://[::1]:3000/a?b=c&d=%26", "http://[::1]:3000/a?b=c&d=%26")):
            self.assertEqual(site_origin.url_as_sent(typed), sent)


def setUpModule():
    home = tempfile.TemporaryDirectory(prefix="agentcake-international-")
    unittest.addModuleCleanup(home.cleanup)
    patch = mock.patch.dict(os.environ, {"CAKE_HOME": home.name})
    patch.start()
    unittest.addModuleCleanup(patch.stop)


if __name__ == "__main__":
    unittest.main()
