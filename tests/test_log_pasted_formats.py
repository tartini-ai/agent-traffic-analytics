"""A site's own log format, given as its web server's configuration holds it: agentcake/log_templates.py.

    python3 -I -m unittest discover -s tests -p test_log_pasted_formats.py -v      (from the AgentCake folder)

The string is read by that server's own rules: nginx's quotes, escapes and comments (ngx_conf_read_token), Apache's
quotes and escapes (ap_getword_conf), its modifiers, {arguments} and ^ directives in any order (mod_log_config).
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from log_reads import AT, FIREFOX, Reads, apache, nginx  # noqa: E402


class ConfigurationSyntax(Reads):
    """The string as the configuration holds it, or the directive pasted whole."""

    def test_nginx_quotes_escapes_comments_and_the_parameters(self):
        line = f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "{FIREFOX}"'
        for given in (
                '''log_format own '$remote_addr [$time_local] "$request" ' '$status "$http_user_agent"';''',
                r'''log_format own "$remote_addr [$time_local] \"$request\" $status \"$http_user_agent\"";''',
                r"""log_format own '$remote_addr [$time_local] \"$request\" $status "$http_user_agent"';""",
                '''log_format own escape=default '$remote_addr [$time_local] "$request" $status "$http_user_agent"';''',
                '''# the site's own format
                   log_format own '$remote_addr [$time_local] '  # the visitor's address
                                  '"$request" $status "$http_user_agent"';
                   access_log '/var/log/nginx/own.log' own;''',
                '''log_format\town\n\t'${remote_addr} [$time_local] "$request" $status "${http_user_agent}"'\n;''',
                '''own '$remote_addr [$time_local] "$request" ' '$status "$http_user_agent"';''',
                '''$remote_addr [$time_local] "$request" $status "$http_user_agent"'''):
            with self.subTest(given=given):
                self.reads(nginx(given), line, method="GET", target="/a", status=200, agent=FIREFOX)

    def test_a_directive_pasted_with_the_comments_around_it(self):
        """A comment is no part of the format: after its last string, or above it and naming log_format. A directive
        that is commented out, as nginx.conf has it as it ships, is the one that is meant when no other is given."""
        first, second = "'$remote_addr [$time_local] \"$request\" '", "'$status \"$http_user_agent\"'"
        line = f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "{FIREFOX}"'
        for given in (
                f"log_format own {first} {second} # ours",
                f"log_format own {first}\n               {second}  # the status and the agent\n               ;",
                f"log_format own {first}\n               {second}\n########################\n;",
                f"log_format own {first} # the visitor's\n {second};",
                f"# our log_format for AgentCake\nlog_format own {first} {second};",
                f"access_log off; # no log_format $here\r\nlog_format own {first} {second};",
                f"log_format own escape=default {first}  # log_format main '$msec'\n {second};",
                f"log_format site#1 {first} {second};",
                f"    #log_format  main  {first}\n    #                  {second};\n\n    #access_log  a.log  main;",
                f"access_log '/var/log/nginx/a.log' combined;\n#log_format main {first}\n#  {second};",
                f"# log_format main {first}\n# {second};",
                f"# our own\n{first}\n{second};"):
            with self.subTest(given=given):
                self.reads(nginx(given), line, method="GET", target="/a", status=200, agent=FIREFOX)
        for quote in "'", '"':  # in a string it is one of the format's characters
            own = nginx(f"log_format own {quote}$remote_addr # $msec # $request # $status # $http_user_agent{quote};")
            self.reads(own, "192.0.2.1 # 1797740202.000 # GET /a HTTP/1.1 # 200 # x", target="/a", agent="x")

    @unittest.skipIf(os.name == "nt", "SERVER.md's commands are for a POSIX shell")
    def test_a_directive_given_as_server_md_says(self):
        """The shell hands it over whole: an nginx directive has quotes of both kinds and a $ in front of each name."""
        line = f'192.0.2.1 - - [{AT}] "GET /a HTTP/1.1" 200 "{FIREFOX}"'
        with open(os.path.join(os.path.dirname(TESTS), "SERVER.md"), encoding="utf-8") as manual:
            options = re.findall(r"`--(nginx|apache)-format ([^`]+)`", manual.read())
        self.assertEqual([server for server, _ in options], ["nginx", "apache"])
        for (_, given), read, directive in zip(options, (nginx, apache), (
                """log_format own '$remote_addr - $remote_user [$time_local] "$request" '  # the visitor's\n"""
                """               '$status "$http_user_agent"';\n""",
                r'''LogFormat "%h %l %u %t \"%r\" %>s \"%{User-Agent}i\"" own''' + "\n")):
            with self.subTest(given=given), tempfile.TemporaryDirectory() as folder:
                with open(os.path.join(folder, "own.conf"), "w", encoding="utf-8") as file:
                    file.write(directive)
                command = f"printf %s {re.sub('<[^>]*>', lambda _, directive=directive: directive, given)}"
                handed = subprocess.run(["sh", "-c", command], cwd=folder, capture_output=True, encoding="utf-8",
                                        check=True)
                self.reads(read(handed.stdout), line, target="/a", status=200, agent=FIREFOX)

    def test_the_strings_of_a_format_pasted_with_the_name_of_a_setting(self):
        """ingress-nginx has the format in its ConfigMap, a container in a variable: the quotes are not the format's."""
        line = f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "{FIREFOX}"'
        for name in ("log-format-upstream: ", "data:\n  log-format-upstream:   ", "LOG_FORMAT=", "own ",
                     "own escape=default "):
            with self.subTest(name=name):
                self.reads(nginx(f"""{name}'$remote_addr [$time_local] "$request" $status "$http_user_agent"'"""), line,
                           method="GET", target="/a", status=200, agent=FIREFOX)
        raw = nginx("""own escape=none '$remote_addr [$time_local] "$request" $status "$http_user_agent"';""")
        self.reads(raw, f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "Bot "quoted" \\x41"', agent='Bot "quoted" \\x41')
        quotes = nginx("$remote_addr [$time_local] '$request' $status '$http_user_agent'")  # the format's own
        self.reads(quotes, f"192.0.2.1 [{AT}] 'GET /a HTTP/1.1' 200 '{FIREFOX}'", target="/a", agent=FIREFOX)
        quotes = nginx("{ 'ip': '$remote_addr', 't': '$msec', 'r': '$request', 's': '$status', "
                       "'a': '$http_user_agent' }")
        self.reads(quotes, "{ 'ip': '192.0.2.1', 't': '1797740202.000', 'r': 'GET /a HTTP/1.1', 's': '200', 'a': 'x' }",
                   target="/a", agent="x")

    def test_tabs_between_the_fields(self):
        """A value's own tab is escaped (\\\\x09 in nginx, \\\\t in Apache), so a tab always ends a field."""
        line = f"192.0.2.1\t{AT}\tGET /a HTTP/1.1\t200\t{FIREFOX}"
        for given in (r"log_format tabs '$remote_addr\t$time_local\t$request\t$status\t$http_user_agent';",
                      r"$remote_addr\t$time_local\t$request\t$status\t$http_user_agent",
                      "$remote_addr\t$time_local\t$request\t$status\t$http_user_agent"):
            with self.subTest(given=given):
                self.reads(nginx(given), line, method="GET", target="/a", status=200, agent=FIREFOX)
        line = f"192.0.2.1\t[{AT}]\tGET /a HTTP/1.1\t200\t{FIREFOX}"
        for given in (r'LogFormat "%a\t%t\t%r\t%>s\t%{User-Agent}i" tabs', r"%a\t%t\t%r\t%>s\t%{User-Agent}i",
                      "%a\t%t\t%r\t%>s\t%{User-Agent}i"):
            with self.subTest(given=given):
                self.reads(apache(given), line, method="GET", target="/a", status=200, agent=FIREFOX)

    def test_nginx_escape_none_writes_a_value_as_it_came(self):
        own = nginx("""log_format raw escape=none '$remote_addr [$time_local] "$request" $status '
                       '"$http_user_agent"';""")
        for agent in (FIREFOX, 'Bot "quoted" x', "back\\slash \\x41"):
            self.reads(own, f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "{agent}"', target="/a", agent=agent)

    def test_nginx_escape_json(self):
        own = nginx('''log_format json escape=json '{"ip":"$remote_addr","t":"$time_iso8601","r":"$request",'
                       '"s":$status,"ua":"$http_user_agent","up":"$upstream_addr"}';''')
        self.reads(own, '{"ip":"192.0.2.1","t":"2026-12-20T04:16:42+00:00","r":"GET /a HTTP/1.1","s":200,'
                        '"ua":"Bot \\"quoted\\" caf\u00e9 \\\\x41","up":"198.51.100.1:80, 198.51.100.2:80"}',
                   target="/a", agent='Bot "quoted" caf\u00e9 \\x41')

    def test_apache_quotes_continued_lines_and_a_string_that_begins_with_a_quote(self):
        line = f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "{FIREFOX}"'
        for given in (r'LogFormat "%a %t \"%r\" %>s \"%{User-Agent}i\"" own',
                      r'logformat "%a %t \"%r\" %>s \"%{User-Agent}i\""',
                      '''LogFormat '%a %t "%r" %>s "%{User-Agent}i"' own''',
                      'LogFormat "%a %t \\"%r\\" \\\n%>s \\"%{User-Agent}i\\"" own',
                      r'"%a %t \"%r\" %>s \"%{User-Agent}i\"" own', r'"%a %t \"%r\" %>s \"%{User-Agent}i\""',
                      r'%a %t \"%r\" %>s \"%{User-Agent}i\"', '%a %t "%r" %>s "%{User-Agent}i"'):
            with self.subTest(given=given):
                self.reads(apache(given), line, method="GET", target="/a", status=200, agent=FIREFOX)
        for own, line in ((apache('"%a","%t","%r","%>s","%{User-Agent}i"'),
                           f'"192.0.2.1","[{AT}]","GET /a HTTP/1.1","200","{FIREFOX}"'),
                          (nginx('"$remote_addr" "$time_local" "$request" "$status" "$http_user_agent"'),
                           f'"192.0.2.1" "{AT}" "GET /a HTTP/1.1" "200" "{FIREFOX}"')):
            self.reads(own, line, method="GET", target="/a", status=200, agent=FIREFOX)

    def test_apache_directives_with_a_caret_and_modifiers_in_any_order(self):
        """%^FB is the time to the first byte, %{Name}^ti and ^to a trailer; %{User-Agent}>i and %>{User-Agent}i are
        one (mod_log_config.c, parse_log_item)."""
        own = apache('%a %t "%r" %>s "%{User-Agent}>i" %^FB "%{X-Sum}^ti" "%{X-Sum}^to" %{Host}!200i %D')
        self.assertIn("host", own.missing())  # logged for some statuses only
        self.reads(own, f'192.0.2.1 [{AT}] "GET /a HTTP/1.1" 200 "{FIREFOX}" 2683 "-" "a b" - 1534',
                   target="/a", agent=FIREFOX, host=None)


if __name__ == "__main__":
    unittest.main()
