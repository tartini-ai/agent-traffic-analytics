"""What sits in front of AgentCake, told apart by the headers it adds: agentcake/doctor_platforms.py.

    python3 -I -m unittest discover -s tests -p test_doctor_platforms.py -v      (from the AgentCake folder)

Header samples from the platforms' own documentation: a header added to the
self-check's answer counts by name, or by name and a part of its value (Via); a header that reached AgentCake counts by
name, as collect keeps only the names of most. A CDN comes before the load balancer behind it, and what to change comes
from the first platform that has a sentence for it, else the general one; so does what to change when the platform
answers the upload itself with a status it has a sentence for (CloudFront's 403). An upload whose User-Agent came
changed, other than to CloudFront's own name behind CloudFront, was sent on by something else, most often the
website's own code, and what to change is that code. A change that keeps the Host keeps its port too.
tests/test_doctor_public.py runs the same through stand-ins of CloudFront, Cloudflare, nginx, a Google load balancer
and a website's own Go code.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from agentcake import doctor_platforms, doctor_selfcheck, wording  # noqa: E402

PREFIX, SITE_DOMAIN = "/cake", "example.com"


def text(key, **values):
    return wording.text(key, **values)


class Platforms(unittest.TestCase):
    """The platform in front, told apart by the headers it adds."""

    def names(self, answer=(), arrived=()):
        return [platform["name"] for platform in doctor_platforms.identify(answer, arrived)]

    def test_answer_headers_name_cloudfront_cloudflare_and_vercel(self):
        cases = {"CloudFront": [("Via", "1.1 d111111abcdef8.cloudfront.net (CloudFront)")],
                 "Cloudflare": [("CF-RAY", "8c0ffee0-SJC"), ("Server", "cloudflare")],
                 "Vercel": [("X-Vercel-Id", "sfo1::iad1::doctor")]}
        for name, answer in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.names(answer=answer), [name])
        self.assertEqual(self.names(answer=[("X-Amz-Cf-Id", "doctor")]), ["CloudFront"])

    def test_header_names_at_arrival_count_too(self):
        cases = {"CloudFront": ["x-amz-cf-id"], "Cloudflare": ["cf-ray"], "Vercel": ["x-vercel-id"],
                 "Fly.io": ["fly-client-ip"], "Azure Front Door": ["x-azure-ref"],
                 "DigitalOcean App Platform": ["do-connecting-ip"]}
        for name, arrived in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.names(arrived=arrived), [name])

    def test_a_via_header_names_a_platform_only_by_its_value(self):
        self.assertEqual(self.names(arrived=["via"]), [])
        self.assertEqual(self.names(answer=[("Via", "1.1 vegur")]), ["Heroku"])
        self.assertEqual(self.names(answer=[("Via", "1.1 google")]), ["Google Cloud load balancer"])

    def test_a_cdn_comes_before_the_load_balancer_behind_it(self):
        answer = [("Server", "nginx"), ("Via", "1.1 abc.cloudfront.net (CloudFront)")]
        self.assertEqual(self.names(answer=answer), ["CloudFront", "nginx"])

    def test_nothing_known_names_nothing(self):
        self.assertEqual(self.names(answer=[("Server", "BaseHTTP/0.6 Python/3.14")], arrived=["host", "origin"]), [])

    def test_the_change_comes_from_the_first_platform_that_has_one(self):
        found = doctor_platforms.identify([("Via", "1.1 google"), ("Server", "nginx/1.27.3")], ())
        self.assertEqual(doctor_platforms.headers_fix(found, prefix=PREFIX, host=SITE_DOMAIN),
                         text("doctor_public_fix_nginx", prefix=PREFIX, host=SITE_DOMAIN))
        self.assertEqual(doctor_platforms.headers_fix([], prefix=PREFIX, host=SITE_DOMAIN),
                         text("doctor_public_fix_headers", prefix=PREFIX, host=SITE_DOMAIN))

    def test_a_status_a_platform_answers_itself_names_its_change(self):
        """CloudFront answers 403 to a method its behavior doesn't allow; any other status, or another platform's 403,
        gets the general change: the path rule."""
        values = {"prefix": PREFIX, "host": SITE_DOMAIN}
        cloudfront = doctor_platforms.identify([("X-Amz-Cf-Id", "doctor")])
        forward = text("doctor_public_fix_forward", **values)
        self.assertEqual(doctor_platforms.status_fix(cloudfront, 403, **values),
                         text("doctor_public_fix_cloudfront_methods", **values))
        self.assertEqual(doctor_platforms.status_fix(cloudfront, 404, **values), forward)
        self.assertEqual(doctor_platforms.status_fix(doctor_platforms.identify([("Server", "nginx")]), 403, **values),
                         forward)
        self.assertEqual(doctor_platforms.status_fix([], 403, **values), forward)


class UserAgentChanged(unittest.TestCase):
    """A User-Agent that came changed (removed, or another in place of the one sent) was changed by something that
    sends the upload on with a request of its own, most often the website's own code, and what to change is that code:
    the platforms here pass the browser's on, all but CloudFront, which sends its own name in its place when its policy
    does not forward it (data/doctor.json "user_agent"). CloudFront's name keeps CloudFront's change."""
    VALUES = {"prefix": PREFIX, "host": SITE_DOMAIN}
    GO = "Go-http-client/1.1"

    def fix(self, answer, changed):
        return doctor_platforms.headers_fix(doctor_platforms.identify(answer), changed, **self.VALUES)

    def test_a_user_agent_changed_by_another_than_the_platform_names_the_code_that_forwards(self):
        own_code = text("doctor_public_fix_own_code", **self.VALUES)
        platforms = ([("Server", "nginx")], [("Server", "Apache")], [("Server", "Caddy")], [("X-Azure-Ref", "x")],
                     [("CF-Ray", "x")], [("X-Vercel-Id", "x")], [("X-Amz-Cf-Id", "x")])
        for answer in ([], *platforms):
            for changed in ({"User-Agent": self.GO}, {"User-Agent": None},
                            {"Accept-Language": None, "User-Agent": self.GO, "Host": "origin.example.com"}):
                with self.subTest(answer=answer, changed=changed):
                    self.assertEqual(self.fix(answer, changed), own_code)

    def test_cloudfronts_own_name_in_place_of_the_user_agent_keeps_cloudfronts_change(self):
        changed = {"Accept-Language": None, "User-Agent": "Amazon CloudFront", "Host": "origin.example.com"}
        self.assertEqual(self.fix([("X-Amz-Cf-Id", "x")], changed), text("doctor_public_fix_cloudfront", **self.VALUES))

    def test_a_user_agent_that_came_as_sent_keeps_the_platforms_change_or_the_general_one(self):
        self.assertEqual(self.fix([("Server", "nginx")], {"Host": "origin.example.com"}),
                         text("doctor_public_fix_nginx", **self.VALUES))
        self.assertEqual(self.fix([], {"Host": "origin.example.com"}), text("doctor_public_fix_headers", **self.VALUES))


class ChangeByHeader(unittest.TestCase):
    """A platform's change makes it keep the headers data/doctor.json's fix_headers lists: the Host for nginx, Apache,
    Caddy, Vercel and Azure Front Door, all three for CloudFront and Cloudflare. It is the change to make only when each
    header that came changed is among them; else the general one, to forward the browser's original headers."""
    VALUES = {"prefix": PREFIX, "host": SITE_DOMAIN}
    KEEP = {"CloudFront": {"Accept-Language", "User-Agent", "Host"}, "Cloudflare": {"Accept-Language", "User-Agent",
                                                                                   "Host"},
            "Vercel": {"Host"}, "Azure Front Door": {"Host"}, "nginx": {"Host"}, "Apache": {"Host"}, "Caddy": {"Host"}}

    def fix(self, answer, changed):
        return doctor_platforms.headers_fix(doctor_platforms.identify(answer), changed, **self.VALUES)

    def test_a_header_the_platforms_change_does_not_keep_takes_the_general_change(self):
        """Only Accept-Language changed: the general change for it names no Host setting (Codex review, B7 round 5,
        item 15)."""
        general = text("doctor_public_fix_headers", **self.VALUES)
        language = text("doctor_public_fix_language", **self.VALUES)
        self.assertNotIn("Host", language)
        for answer in ([("Server", "Caddy")], [("Server", "nginx")], []):
            self.assertEqual(self.fix(answer, {"Accept-Language": None}), language)
        self.assertEqual(self.fix([("Server", "nginx")], {"Accept-Language": None, "Host": "origin.example.com"}),
                         general)
        self.assertEqual(self.fix([("Server", "Caddy")], {"Host": "origin.example.com"}),
                         text("doctor_public_fix_caddy", **self.VALUES))

    def test_cloudflares_worker_change_is_for_the_same_site_path_only(self):
        """On the public_url subdomain, Cloudflare's own proxy (an orange cloud) keeps the headers: a Host that came
        changed was changed behind it, by the Caddy there, say. Its Worker forwards the site's own path."""
        found = doctor_platforms.identify([("CF-Ray", "x"), ("Server", "Caddy")])
        host = {"Host": "origin.example.com"}
        self.assertEqual(doctor_platforms.headers_fix(found, host, path=False, **self.VALUES),
                         text("doctor_public_fix_caddy", **self.VALUES))
        self.assertEqual(doctor_platforms.headers_fix(found, host, path=True, **self.VALUES),
                         text("doctor_public_fix_cloudflare", **self.VALUES))
        self.assertEqual(doctor_platforms.headers_fix(doctor_platforms.identify([("CF-Ray", "x")]), host, path=False,
                                                      **self.VALUES), text("doctor_public_fix_headers", **self.VALUES))

    def test_each_platforms_change_keeps_the_headers_its_sentence_names(self):
        kept = {platform["name"]: set(platform.get("fix_headers", ())) for platform in doctor_platforms.platforms()
                if platform.get("fix")}
        self.assertEqual(kept, self.KEEP)
        for platform in doctor_platforms.platforms():
            if platform.get("fix"):
                sentence = text(platform["fix"], **self.VALUES)
                for header in self.KEEP[platform["name"]]:
                    self.assertIn(header, sentence, platform["name"])



class ProxyWords(unittest.TestCase):
    VALUES = {"prefix": PREFIX, "host": SITE_DOMAIN}

    def test_nginxs_change_puts_the_host_line_with_the_other_proxy_set_header_lines(self):
        """A location that sets one proxy_set_header of its own no longer inherits the server's (X-Cake-Client-IP, the
        line that clears X-Cake-JA4): the Host line goes where the others for the path are."""
        self.assertIn("next to the other proxy_set_header lines", text("doctor_public_fix_nginx", **self.VALUES))

    def test_cloudfronts_change_forwards_the_viewers_headers_but_the_x_cake_ones(self):
        """AllViewer forwards a visitor's own X-Cake-JA4 too, which AgentCake trusts with trust_lb: CloudFront's change
        is a policy with all viewer headers except the X-Cake- ones."""
        fix = text("doctor_public_fix_cloudfront", **self.VALUES)
        self.assertIn("all viewer headers except the X-Cake- ones", fix)
        self.assertNotIn("AllViewer", fix)

    def test_caddys_change_says_not_every_caddy_replaces_the_host(self):
        """Whether Caddy replaces the Host for an HTTPS upstream depends on its version."""
        fix = text("doctor_public_fix_caddy", **self.VALUES)
        self.assertNotIn("Caddy replaces the Host header", fix)
        self.assertIn("Some Caddy versions", fix)


class Names(unittest.TestCase):
    def test_a_long_chain_is_named_by_its_first_platforms_and_how_many_more(self):
        """Codex review, B7 round 5: CloudFront, Cloudflare, a load balancer and nginx made a line of 55 words."""
        four = doctor_platforms.identify([("X-Amz-Cf-Id", "x"), ("CF-Ray", "x"), ("Via", "1.1 google"),
                                          ("Server", "nginx")])
        self.assertEqual(len(four), 4)
        first = ", ".join(platform["name"] for platform in four[:2])
        self.assertEqual(doctor_platforms.names(four), text("doctor_public_platforms_more", count=2, platforms=first))
        self.assertEqual(doctor_platforms.names(four[:3]), ", ".join(platform["name"] for platform in four[:3]))

    def test_a_chain_is_named_in_full_when_that_takes_fewer_words(self):
        """Codex review, B7 round 6, item 8: "Fly.io, nginx" is two words, "and 2 more" three."""
        four = doctor_platforms.identify([("X-Amz-Cf-Id", "x"), ("X-Azure-Ref", "x"), ("Fly-Request-Id", "x"),
                                          ("Server", "nginx")])
        self.assertEqual(doctor_platforms.names(four), "CloudFront, Azure Front Door, Fly.io, nginx")


class AddressWords(unittest.TestCase):
    VALUES = {"prefix": PREFIX, "host": SITE_DOMAIN}

    def test_with_proxy_hops_set_the_address_changes_name_it_and_count_the_proxies(self):
        """Codex review, B7 round 5, item 14: with proxy_hops 1, X-Cake-Client-IP is not read and 1 is what is set
        already, so neither the general change nor Cloudflare's says to write that header or to set 1: they name the
        value and say to count the proxies that add to X-Forwarded-For; and so does the change for no address."""
        cloudflare = doctor_platforms.identify([("CF-Ray", "x")])
        for found in ([], cloudflare):
            fix = doctor_platforms.address_fix(found, True, hops=1, **self.VALUES)
            with self.subTest(found=[platform["name"] for platform in found]):
                self.assertEqual(fix, text("doctor_public_fix_address_hops", hops=1, **self.VALUES))
                self.assertNotIn("proxy_hops to 1", fix)
        self.assertIn("proxy_hops 1", text("doctor_public_fix_address_hops", hops=1, **self.VALUES))
        none = doctor_selfcheck.address_check({"trust_lb": True, "proxy_hops": 2}, {}, [], True,
                                              dict(self.VALUES, hops=2))
        self.assertIn(text("doctor_public_fix_address_hops", hops=2, **self.VALUES), none[2])

    def test_cloudflares_changes_are_for_a_worker_when_there_is_one(self):
        """Codex review, B7 round 5, item 13: Cloudflare may proxy the whole site to a server that forwards the path
        itself, with no Worker."""
        for key in ("doctor_public_fix_cloudflare", "doctor_public_fix_cloudflare_address"):
            self.assertIn("If a Worker forwards", text(key, **self.VALUES))

    def test_the_same_site_address_change_sets_proxy_hops_to_match_the_header_it_reads(self):
        """AgentCake reads X-Cake-Client-IP only with proxy_hops 0, and with proxy_hops N the N-th address of
        X-Forwarded-For from the right (netfacts.py): the change says so, and counts the proxies that add to it."""
        fix = text("doctor_public_fix_address_path", prefix=PREFIX, host=SITE_DOMAIN)
        for said in ("X-Cake-Client-IP", "proxy_hops to 0", "add to X-Forwarded-For"):
            self.assertIn(said, fix)


class HostWithItsPort(unittest.TestCase):
    """doctor compares the Host whole, and Web Bot Auth's @authority signs it with any port other than the default one.
    nginx's $host and Caddy's {host} give the name alone, so a site on another port would still fail; $http_host and
    {hostport} give the Host as the browser sent it."""

    def test_the_nginx_caddy_and_general_changes_keep_the_hosts_port(self):
        for key, keeps, drops in (("doctor_public_fix_nginx", "$http_host;", "$host;"),
                                  ("doctor_public_fix_headers", "$http_host;", "$host;"),
                                  ("doctor_public_fix_caddy", "Host {hostport}", "{host}")):
            fix = text(key, host=SITE_DOMAIN, prefix=PREFIX)
            with self.subTest(key=key):
                self.assertIn(keeps, fix)
                self.assertNotIn(drops, fix)


if __name__ == "__main__":
    unittest.main()
