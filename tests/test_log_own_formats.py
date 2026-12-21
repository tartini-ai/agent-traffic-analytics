"""A line in a site's own log format, read into its fields: agentcake/log_patterns.py.

    python3 -I -m unittest discover -s tests -p test_log_own_formats.py -v      (from the AgentCake folder)

A field AgentCake doesn't read is skipped up to what the format writes after it, as GoAccess skips one, so that a rare
value in it (a list of upstreams, a type with a charset) costs no line. A line that could be read in two ways is not
read. How the format itself is given: test_log_pasted_formats.py.
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from log_reads import AT, AT_MS, FIREFOX, Reads, apache, nginx  # noqa: E402


class TargetsInParts(Reads):
    """A request logged as its parts: the host, the path and the query of one address."""

    def test_the_host_and_the_target_written_as_one_address(self):
        for given, written in (
                ('$remote_addr [$time_local] "$request_method $scheme://$host$request_uri $server_protocol" $status '
                 '"$http_user_agent"', '"GET https://shop.example/a?u=https://x.example/b HTTP/1.1"'),
                ('$remote_addr [$time_local] $request_method $scheme://$http_host$request_uri $status '
                 '"$http_user_agent"', "GET https://shop.example/a?u=https://x.example/b"),
                ('$remote_addr [$time_local] $request_method $host:$server_port$request_uri $status '
                 '"$http_user_agent"', "GET shop.example:443/a?u=https://x.example/b")):
            with self.subTest(given=given):
                self.reads(nginx(given), f'192.0.2.1 [{AT}] {written} 200 "{FIREFOX}"', method="GET",
                           target="/a?u=https://x.example/b", host="shop.example", status=200, agent=FIREFOX)
        for name, host in (("V", "shop.example"), ("v", None)):
            self.reads(apache(f'%a %t "%m %{name}%U%q %H" %>s "%{{User-Agent}}i"'),
                       f'192.0.2.1 [{AT}] "GET shop.example/a?b=c/d HTTP/1.1" 200 "{FIREFOX}"', method="GET",
                       target="/a?b=c/d", host=host, protocol="HTTP/1.1")

    def test_a_target_after_the_host_that_begins_with_no_slash(self):
        """nginx writes - for a request it could not read (a browser speaking TLS to its HTTP port); * is what OPTIONS
        asks of a server as a whole (RFC 9112 3.2.4), Apache's own requests to itself among them."""
        own = nginx('$remote_addr [$time_local] "$request_method $scheme://$http_host$request_uri $server_protocol" '
                    '$status "$http_user_agent"')
        self.reads(own, f'192.0.2.1 [{AT}] "- http://-- -" 400 "-"', method=None, target=None, host=None, status=400)
        self.reads(own, f'192.0.2.1 [{AT}] "- http://shop.example-- -" 505 "-"', target=None,
                   host="shop.example-")
        parts = nginx('$remote_addr [$time_local] $host:$server_port$uri$is_args$args $status "$http_user_agent"; '
                      "$request_method")
        self.reads(parts, f'192.0.2.1 [{AT}] shop.example:80-- 400 "-"; -', method=None, target=None)
        self.reads(parts, f'192.0.2.1 [{AT}] shop.example:80/a?b=1 200 "-"; GET', method="GET", target="/a?b=1")
        self.reads(apache('%a %t %m %V%U%q %>s "%{User-Agent}i"'), f'192.0.2.1 [{AT}] OPTIONS shop.example* 200 "x"',
                   method="OPTIONS", target="*", host="shop.example", agent="x")

    def test_a_target_after_the_host_that_is_a_query_alone(self):
        """GET http://shop.example?a=1 HTTP/1.1 is a request for / (RFC 9112 3.2.2, RFC 9110 4.2.3), for which nginx's
        $request_uri is ?a=1. A host ends at the next / or ? (RFC 3986 3.2)."""
        for escape in ("default", "json"):
            own = nginx(f"""log_format own escape={escape} '$remote_addr [$time_local] $request_method '
                            '"$scheme://$host$request_uri" $host:$server_port$request_uri $status '
                            '"$http_user_agent"';""")
            self.reads(own, f'192.0.2.1 [{AT}] GET "http://shop.example?a=1/b" shop.example:80?a=1/b 200 "x"',
                       method="GET", target="?a=1/b", host="shop.example", status=200, agent="x")

    def test_a_value_that_is_not_there_under_escape_json(self):
        """nginx writes nothing for it then (ngx_http_log_json_variable), not the - it writes otherwise."""
        one = nginx("""log_format j escape=json '{"ip":"$remote_addr","t":"$time_iso8601","m":"$request_method",'
                       '"u":"$scheme://$host$request_uri","s":$status,"a":"$http_user_agent"}';""")
        line = '{"ip":"192.0.2.1","t":"2026-12-20T04:16:42+00:00","m":"%s","u":"http://shop.example%s","s":%s,"a":""}'
        self.reads(one, line % ("", "", 400), method=None, target=None, host="shop.example", status=400, agent=None)
        self.reads(one, line % ("GET", "/a?b=1", 200), method="GET", target="/a?b=1", host="shop.example", status=200)
        self.reads(one, line % ("OPTIONS", "*", 200), method="OPTIONS", target="*", host="shop.example")
        parts = nginx("""log_format j escape=json '{"ip":"$remote_addr","t":"$msec","m":"$request_method",'
                         '"u":"$uri$is_args$args","s":$status,"a":"$http_user_agent"}';""")
        for written in ("/a-", "/a", "/a-?b=1-"):
            self.reads(parts, '{"ip":"192.0.2.1","t":"1797740202.000","m":"GET","u":"%s","s":200,"a":"x"}' % written,
                       target=written)

    def test_a_query_in_a_variable_of_the_site_s_own(self):
        """A map that leaves out a token or an e-mail address writes the query in the place of $args."""
        hosted = nginx('$remote_addr [$time_local] $request_method $host$uri$is_args$args_for_log $status '
                       '"$http_user_agent" $is_args$marked')
        self.reads(hosted, f'192.0.2.1 [{AT}] GET shop.example/a b?c=1 200 "x" ?x y', target="/a%20b?c=1",
                   host="shop.example", agent="x")
        for fields in ("$uri$is_args$args_for_log", "$uri$query_suffix"):
            own = nginx(f'$remote_addr [$time_local] "$request_method {fields} $server_protocol" $status '
                        '"$http_user_agent"')
            for written, target in (("/a?token=***&c=d e", "/a?token=***&c=d e"), ("/a b", "/a%20b"), ("/a-", "/a-"),
                                    ("/a b?c=1", "/a%20b?c=1")):
                with self.subTest(fields=fields, written=written):
                    self.reads(own, f'192.0.2.1 [{AT}] "GET {written} HTTP/1.1" 200 "{FIREFOX}"', method="GET",
                               target=target, protocol="HTTP/1.1")

    def test_the_path_and_the_query_of_nginx(self):
        """nginx writes - for the $args of a request without a query, right after the path."""
        for fields in ("$uri$is_args$args", "$document_uri$is_args$query_string"):
            own = nginx(f'$remote_addr [$time_local] $request_method "{fields}" $status "$http_user_agent"')
            for written, target in (("/a?b=1&c=2", "/a?b=1&c=2"), ("/a-", "/a"), ("/a--", "/a-"), ("/a", "/a")):
                with self.subTest(fields=fields, written=written):
                    self.reads(own, f'192.0.2.1 [{AT}] GET "{written}" 200 "{FIREFOX}"', target=target)

    def test_a_decoded_path_is_written_as_the_browser_writes_it(self):
        """%U and $uri log the path with its escapes undone: /a%20b as /a b. The page of a visit has its escapes."""
        apache_parts = apache('%a %t %m "%U" "%q" %H %>s "%{User-Agent}i"')
        bare = apache('%a %t %m %U%q %H %>s "%{User-Agent}i"')
        uri = nginx('$remote_addr [$time_local] $request_method "$uri" $status "$http_user_agent"')
        for written, target in (("/a b", "/a%20b"), ("/caf\\xc3\\xa9", "/caf%C3%A9"), ('/\\"q\\"', "/%22q%22"),
                                ("/100%", "/100%25"), ("/a b c", "/a%20b%20c"), ("/a-b_c~d!e", "/a-b_c~d!e"),
                                ("/a\\\\b", "/a%5Cb"), ("/a\\x5Cb", "/a%5Cb"),  # a \ typed in an address becomes a /
                                ("/caf\\xe9", "/caf%E9"),  # Latin-1: a byte that is no UTF-8
                                ("/$&'()*+,;=:@[]", "/$&'()*+,;=:@[]")):
            with self.subTest(written=written):
                self.reads(apache_parts, f'192.0.2.1 [{AT}] GET "{written}" "?x=%20" HTTP/1.1 200 "{FIREFOX}"',
                           target=target + "?x=%20", protocol="HTTP/1.1")
                self.reads(bare, f'192.0.2.1 [{AT}] GET {written}?x=%20 HTTP/1.1 200 "{FIREFOX}"',
                           target=target + "?x=%20", protocol="HTTP/1.1")
                self.reads(uri, f'192.0.2.1 [{AT}] GET "{written}" 200 "{FIREFOX}"', target=target)

    def test_a_protocol_with_the_space_a_request_line_ended_in(self):
        own = nginx('$remote_addr [$time_local] $request_method "$request_uri" $server_protocol $status [$http_host] '
                    '"$http_user_agent" $sent_http_content_type')
        self.reads(own, f'192.0.2.1 [{AT}] GET "/space-at-end" HTTP/1.1  404 [shop.example] "{FIREFOX}" text/html',
                   target="/space-at-end", protocol="HTTP/1.1", status=404, host="shop.example")
        decoded = nginx('$remote_addr [$time_local] "$request_method $uri $server_protocol" $status "$http_user_agent"')
        self.reads(decoded, f'192.0.2.1 [{AT}] "GET /space-at-end HTTP/1.1 " 404 "{FIREFOX}"', target="/space-at-end",
                   protocol="HTTP/1.1")


class FieldsWithSpaces(Reads):
    """Values that seldom hold a space, in fields AgentCake doesn't read."""

    def test_ingress_nginx_after_a_retry(self):
        """The default format of Kubernetes' ingress-nginx: $upstream_addr and its kin are lists, separated by ", "
        and " : " (nginx.org/en/docs/http/ngx_http_upstream_module.html), after a request that went to two."""
        own = nginx('$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" '
                    '"$http_user_agent" $request_length $request_time [$proxy_upstream_name] '
                    '[$proxy_alternative_upstream_name] $upstream_addr $upstream_response_length '
                    '$upstream_response_time $upstream_status $req_id')
        for tail in ("198.51.100.1:80 35 0.002 200 0a1b",
                     "198.51.100.1:80, 198.51.100.2:80 0, 35 0.001, 0.002 502, 200 0a1b",
                     "198.51.100.1:80 : 198.51.100.2:80 0 : 35 - : 0.002 502 : 200 0a1b"):
            for user in ("-", "john doe"):
                with self.subTest(tail=tail, user=user):
                    self.reads(own, f'192.0.2.1 - {user} [{AT}] "GET /a HTTP/1.1" 200 35 "-" "{FIREFOX}" 420 0.002 '
                                    f"[default-web-80] [] {tail}", target="/a", status=200, agent=FIREFOX)

    def test_a_type_with_its_charset_an_upstream_list_and_a_forwarded_list(self):
        own = nginx('$http_x_forwarded_for $remote_addr [$time_local] "$request" $status $sent_http_content_type '
                    '"$http_user_agent" $upstream_response_time')
        for forwarded, kind, seconds in (("-", "text/html", "0.002"),
                                         ("203.0.113.5, 198.51.100.1", "text/html; charset=utf-8", "0.001, 0.002")):
            with self.subTest(forwarded=forwarded):
                self.reads(own, f'{forwarded} 192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 {kind} "{FIREFOX}" {seconds}',
                           target="/a", status=200, agent=FIREFOX)

    def test_a_host_after_an_upstream_list(self):
        own = nginx('$remote_addr [$time_local] "$request" $status "$http_user_agent" $upstream_addr $host '
                    "$upstream_cache_status $scheme took:$upstream_response_time")
        for upstreams, took in (("198.51.100.1:80", "0.002"), ("198.51.100.1:80, 198.51.100.2:80", "0.001, 0.002")):
            self.reads(own, f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "{FIREFOX}" {upstreams} shop.example - https '
                            f"took:{took}", host="shop.example", scheme="https")

    def test_numbers_that_look_like_a_status(self):
        """A number has one dot at most, so an address is none; and a protocol has a version."""
        own = nginx('$remote_addr [$time_local] "$request" "$http_user_agent" $content_type $body_bytes_sent '
                    "$request_body $status $server_addr $server_name $server_port $server_protocol $request_time "
                    "$upstream_response_time")
        for took in ("0.002 0.001", "0.002 0.000, 0.001"):
            self.reads(own, f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" "{FIREFOX}" - 153 - 404 198.51.100.1 shop.example 443 '
                            f"HTTP/1.1 {took}", status=404, protocol="HTTP/1.1")

    def test_a_number_below_zero(self):
        """Apache's %D and %T of a request during which the system's clock was set back."""
        own = apache('%a %t "%r" %>s %D %{ms}T "%{User-Agent}i" %T')
        self.reads(own, f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 -1534 -1 "{FIREFOX}" -2', target="/a", status=200,
                   agent=FIREFOX)

    def test_fields_with_nothing_between_them(self):
        """$http3 is empty but for a request over HTTP/3. Where the first of two such fields ends can't be told, which
        does not matter when AgentCake uses neither."""
        own = nginx('$remote_addr [$time_local] "$request" $status "$http_user_agent" "$server_protocol$http3" '
                    "$upstream_status$upstream_addr $scheme")
        for version, upstream in (("HTTP/1.1", "-"), ("HTTP/3.0h3", "200198.51.100.1:80")):
            self.reads(own, f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "{FIREFOX}" "{version}" {upstream} https',
                       target="/a", agent=FIREFOX, scheme="https")

    def test_a_host_in_brackets_that_is_an_ipv6_address(self):
        own = nginx('$remote_addr [$time_local] "$request" $status [$http_host] "$http_user_agent"')
        for host in ("shop.example", "[2001:db8::1]", "[2001:db8::1]:8080"):
            self.reads(own, f'192.0.2.1 [{AT}] "GET / HTTP/1.1" 200 [{host}] "{FIREFOX}"', host=host)

    def test_bars_between_the_fields(self):
        own = nginx("$remote_addr | $time_local | $request | $status | $http_host | $http_user_agent | $http_referer")
        self.reads(own, f"192.0.2.1 | {AT} | GET /a HTTP/1.1 | 200 | shop.example | {FIREFOX} | -", target="/a",
                   status=200, host="shop.example", agent=FIREFOX)


class OneWayToReadALine(Reads):
    """What could be read in two ways is not read: a visitor's own text never becomes the host, the time or the address
    of the line."""

    def test_a_value_holding_what_separates_the_fields(self):
        own = nginx("$remote_addr | $time_local | $request | $status | $http_user_agent | $http_host | $http_referer")
        line = f"192.0.2.1 | {AT} | GET / HTTP/1.1 | 200 | %s | shop.example | %s"
        self.reads(own, line % (FIREFOX, "-"), host="shop.example")
        for agent, referer in (("Bot | agent.example", "-"), ("Bot", "https://shop.example/a | b")):
            record = own.parse(line % (agent, referer))
            self.assertIn(None if record is None else record.host, (None, "shop.example"))

    def test_a_version_with_zeros_leaves_the_line_two_ways(self):
        """nginx serves HTTP/1.000000001 and logs it as sent. Refused as a version, it would leave only the way a
        visitor wrote into a header: the rest of a line, with another address."""
        own = nginx("$http_x_forwarded_for|$remote_addr|$time_local|$request_method|$request_uri|$server_protocol|"
                    "$status|$http_user_agent")
        for version in ("HTTP/1.1", "HTTP/1.000000001", f"HTTP/1.{'0' * 60}1"):
            line = f"192.0.2.1|{AT}|GET|/a|{version}|200|{FIREFOX}"
            self.reads(own, f"203.0.113.7|{line}", method="GET", target="/a", protocol=version, agent=FIREFOX)
            self.assertIsNone(own.parse(f"x|198.51.100.7|{AT}|GET|/b|HTTP/1.1|200|x|{line}"), version)

    def test_a_line_forged_before_the_address_is_never_read(self):
        """A visitor can write a whole line into a field before the address. It is one way to read the line, and the
        true one is another, also when that has a value its field should not: nginx before 1.21 took a Host and a target
        with a space in them, and later ones log that Host with a 400."""
        forged = f"x|198.51.100.7|{AT}|GET|shop.example|/b|HTTP/1.1|200|"
        parts = ("$http_x_forwarded_for|$remote_addr|$time_local|$request_method|$http_host|$request_uri|"
                 "$server_protocol|$status")
        directives = "%{X-Forwarded-For}i|%a|%{msec}t|%m|%{Host}i|%U%q|%H|%>s"
        for own, line in ((nginx(f"$http_user_agent|{parts}|$upstream_addr"), f"{FIREFOX}|%s|-"),
                          (nginx(f"{parts}|$http_user_agent"), f"%s|{FIREFOX}"),
                          (apache(f"%{{User-Agent}}i|{directives}|%{{Cookie}}i"), f"{FIREFOX}|%s|-"),
                          (apache(f"{directives}|%{{User-Agent}}i"), f"%s|{FIREFOX}")):
            for rest in ("shop.example|/a|HTTP/1.1|200", "a b|/a|HTTP/1.1|400", "shop.example|/a|HTTP/1.000000001|200",
                         "shop.example|/a b|HTTP/1.1|200"):
                with self.subTest(line=line, rest=rest):
                    written = line % f"{forged}|192.0.2.1|{AT}|GET|{rest}"
                    self.assertIsNone(own.parse(written.replace(AT, str(AT_MS)) if own.server == "apache" else written))
            for forwarded in ("-", "203.0.113.5, 198.51.100.1", "198.51.100.7 x"):
                written = line % f"{forwarded}|192.0.2.1|{AT}|GET|shop.example|/a?b=1|HTTP/1.1|200"
                self.reads(own, written.replace(AT, str(AT_MS)) if own.server == "apache" else written, method="GET",
                           target="/a?b=1", host="shop.example", status=200, agent=FIREFOX)

    def test_raw_quotes_under_escape_none(self):
        own = nginx('''log_format raw escape=none '$remote_addr [$time_local] "$request" $status "$http_user_agent" '''
                    '''"$http_host" "$http_referer"';''')
        line = f'192.0.2.1 [{AT}] "GET / HTTP/1.1" 200 "%s" "shop.example" "-"'
        self.reads(own, line % FIREFOX, host="shop.example")
        self.assertIsNone(own.parse(line % 'Bot" "agent.example'))

    def test_two_fields_that_both_may_hold_spaces_are_read_as_single_words_only(self):
        own = nginx('[$time_local] $remote_addr $status $http_user_agent $http_x_campaign "$request"')
        self.reads(own, f'[{AT}] 192.0.2.1 200 curl/8.5.0 - "GET / HTTP/1.1"', agent="curl/8.5.0")
        self.assertIsNone(own.parse(f'[{AT}] 192.0.2.1 200 {FIREFOX} - "GET / HTTP/1.1"'))

    def test_a_format_that_ends_in_a_slash(self):
        """What follows a host is then no target but the line's end."""
        own = nginx('$remote_addr [$time_local] "$request" $status "$http_user_agent" https://$http_host/')
        self.reads(own, f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "{FIREFOX}" https://shop.example/', target="/a",
                   host="shop.example")


class WhichHost(Reads):
    def test_the_host_as_sent_is_read_before_the_server_s_name(self):
        """$host is in lower case and without its port, or the server's own name; $http_host is what a visitor sent."""
        for order in ("$host $http_host", "$http_host $host"):
            own = nginx(f'$remote_addr [$time_local] "$request" $status {order} "$http_user_agent"')
            for sent, host in (("Shop.Example:8443", "Shop.Example:8443"), ("-", "shop.example")):
                line = f'192.0.2.1 [{AT}] "GET / HTTP/1.1" 200 {order} "{FIREFOX}"'
                self.reads(own, line.replace("$http_host", sent).replace("$host", "shop.example"), host=host)


class WhichAddress(Reads):
    """A format with two addresses: the visitor's is read, never the load balancer's, whichever comes first."""

    def test_the_address_after_a_load_balancer(self):
        for given in ('$realip_remote_addr $remote_addr [$time_local] "$request" $status "$http_user_agent"',
                      '$remote_addr [$time_local] "$request" $status "$http_user_agent" $realip_remote_addr'):
            own = nginx(given)
            line = given.replace("$realip_remote_addr", "198.51.100.9").replace("$remote_addr", "192.0.2.1")
            for name, value in (("$time_local", AT), ("$request", "GET / HTTP/1.1"), ("$status", "200"),
                                ("$http_user_agent", FIREFOX)):
                line = line.replace(name, value)
            self.reads(own, line, agent=FIREFOX)
        self.reads(apache('%{c}a %a %t "%r" %>s "%{User-Agent}i"'),
                   f'198.51.100.9 192.0.2.1 [{AT}] "GET / HTTP/1.1" 200 "{FIREFOX}"')

    def test_a_host_name_beside_the_address(self):
        """%h is the client's name with HostnameLookups On; %a is always its address."""
        own = apache('%h %l %u %t "%r" %>s %b "%{User-Agent}i" %a')
        for name in ("host.example", "192.0.2.1"):
            self.reads(own, f'{name} - - [{AT}] "GET / HTTP/1.1" 200 5 "{FIREFOX}" 192.0.2.1')

    def test_the_only_address_there_is(self):
        self.reads(nginx('$realip_remote_addr [$time_local] "$request" $status "$http_user_agent"'),
                   f'192.0.2.1 [{AT}] "GET / HTTP/1.1" 200 "{FIREFOX}"')
        self.reads(apache('%{c}a %t "%r" %>s "%{User-Agent}i"'), f'192.0.2.1 [{AT}] "GET / HTTP/1.1" 200 "{FIREFOX}"')


if __name__ == "__main__":
    unittest.main()
