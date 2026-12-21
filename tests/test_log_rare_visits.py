"""Page requests with rare but legal values, from a web server's log to the visits they opened.

    python3 -I -m unittest discover -s tests -p test_log_rare_visits.py -v      (from the AgentCake folder)

A real `agentcake serve`, with the test as the load balancer and the visitors' browsers, and the logs nginx, Apache and
Caddy write of the same requests. A header's value may hold any byte (RFC 9110 5.5, obs-text): a User-Agent in UTF-8,
or in Latin-1, is the same one on an upload and in a log. A server takes a target and headers of 8,000 bytes and more
(RFC 9110 4.1, RFC 9112 3), and a user name with a space in it (RFC 7617 2). A link-local address is logged with its
zone (RFC 4007 11), which an upload's address comes without. The visits of all of these are found, each by its line.
"""
import json
import os
import re
import sys
import tempfile
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import netfacts  # noqa: E402
from agentcake.units import MS_PER_S  # noqa: E402
from cake_server import SITE_KEY, CakeServer, http, run_cli  # noqa: E402
from log_samples import LINE_WRITERS, SITE_HOST, USER_AGENTS, Truth  # noqa: E402
import temp_folders  # noqa: E402

LB = netfacts.lb_headers()
SERVERS = ("nginx-agentcake-2", "apache-agentcake-2", "caddy-json", "nginx-combined", "apache-combined")
USUAL, MARK = USER_AGENTS[0].encode(), "AgentOfThisLine"
LONG = 7900  # characters: what is left of a line of 8,190 bytes, the limit of Apache's and one nginx buffer
# case: (the User-Agent's bytes, the target, the user name, the address's zone in the log)
CASES = {
    "utf-8": ("Bot/1.0 (caf\u00e9; \u65e5\u672c)".encode(), "/", "-", ""),
    "latin-1": (b"Bot/1.0 (caf\xe9)", "/", "-", ""),
    "quotes": (rb'Bot/1.0 ("a" \b\ c)', "/", "-", ""),
    "long-agent": (b"Bot/1.0 (" + b"x" * LONG + b")", "/", "-", ""),
    "long-target": (USUAL, "/?q=" + "a" * LONG, "-", ""),
    "user": (USUAL, "/", "john doe", ""),
    "zone": (USUAL, "/", "-", "%en0"),
    "bars": (USUAL, "/a|b?c={d}&e=[f]", "-", ""),
}
NOT_LOGGED = {("latin-1", "caddy-json")}  # Caddy's JSON has U+FFFD for bytes that are no UTF-8
CLIENT_NAMED = {"nginx-combined": re.compile(r"^(\S+ - )-"), "apache-combined": re.compile(r"^(\S+ - )-")}


def as_logged(server, agent):
    """The User-Agent's bytes as the server writes them: nginx \\xHH, Apache \\" \\\\ and \\xhh, Caddy JSON."""
    if server == "caddy-json":
        return json.dumps(agent.decode("utf-8", "replace"))[1:-1]
    if server.startswith("nginx"):
        return "".join(chr(b) if 32 <= b <= 126 and b not in b'"\\' else f"\\x{b:02X}" for b in agent)
    return "".join("\\" + chr(b) if b in b'"\\' else chr(b) if 32 <= b <= 126 else f"\\x{b:02x}" for b in agent)


def session_of(server, case):
    return "".join(filter(str.isalnum, server + case))


class RareValues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix="agentcake-rare-logs-")
        cls.addClassCleanup(temp_folders.delete, cls.folder)
        cls.server = CakeServer(trust_lb=True)
        cls.addClassCleanup(cls.server.remove)
        cls.done = {}
        for number, server in enumerate(SERVERS):
            lines = []
            for place, (case, (agent, target, user, zone)) in enumerate(CASES.items(), 1):
                if (case, server) in NOT_LOGGED:
                    continue
                ip = f"fe80::{number}:{place}" if zone else f"198.51.100.{number * 20 + place}"
                cls.visit(session_of(server, case), ip, agent, target)
                truth = Truth(int((time.time() - 1) * MS_PER_S), ip + zone, "GET", target, "HTTP/1.1", 200, SITE_HOST,
                              "https", {"user-agent": MARK, "sec-fetch-dest": "document"})
                line = LINE_WRITERS[server](truth).replace(MARK, as_logged(server, agent))
                lines.append(CLIENT_NAMED[server].sub(rf"\g<1>{user}", line) if server in CLIENT_NAMED else line)
            path = os.path.join(cls.folder, server + ".log")
            with open(path, "w", encoding="utf-8") as log:
                log.writelines(line + "\n" for line in lines)
            cls.done[server] = run_cli(cls.server.env, "logs", "import", path)

    def test_a_log_of_raw_bytes_that_begins_with_a_byte_order_mark(self):
        """nginx's escape=json writes a byte beyond ASCII as it came. A mark (Windows' editors and shells write one) is
        no part of the first line."""
        with open(os.path.join(self.folder, "raw.log"), "wb") as log:
            log.write(b"\xef\xbb\xbf")
            for place, agent in enumerate((b"Bot (caf\xe9)", b"Bot (caf\xc3\xa9)")):
                ip = f"203.0.113.{place + 1}"
                self.visit(f"raw{place}", ip, agent, "/")
                log.write(f"{ip} [{time.time() - 1:.3f}] GET / 200 ".encode() + agent + b"\n")
        done = run_cli(self.server.env, "logs", "import", log.name, "--nginx-format",
                       "log_format raw escape=json '$remote_addr [$msec] $request_method $request_uri $status "
                       "$http_user_agent';")
        self.assertIn("2 page requests sent: 2 matched a visit", done.stdout, done.stderr)
        self.assertIn("0 unreadable", done.stdout)

    @classmethod
    def visit(cls, session, ip, agent, target):
        """The visitor's first upload, as the browser and the load balancer send it."""
        now, shown = int(time.time() * MS_PER_S), {"ty": "page", "n": 1, "nav": "navigate", "vis": "visible"}
        body = json.dumps({"v": 1, "k": SITE_KEY, "s": session, "pv": "pv" + session, "seq": 0, "t": now,
                           "u": f"https://{SITE_HOST}{target}", "ua": agent.decode("utf-8", "replace"), "r": [],
                           "x": [dict(shown, t=now)]}).encode()
        status = http(cls.server.public + "/collect", body, {
            "Content-Type": "text/plain", "User-Agent": agent.decode("latin-1"), LB["ip"]: ip, LB["ja4"]: "",
            LB["proto"]: "HTTP/1.1"}, "POST")[0]
        if status != 204:
            raise AssertionError(f"the visit {session} was not accepted: {status}")

    def test_every_page_request_finds_its_visit(self):
        con = self.server.database()
        try:
            rows = con.execute("SELECT session_id, pv, facts FROM requests WHERE seq IS NULL").fetchall()
        finally:
            con.close()
        found = {session for session, pv, facts in rows if json.loads(facts).get("source") == "log"}
        for server in SERVERS:
            for case in CASES:
                if (case, server) not in NOT_LOGGED:
                    with self.subTest(server=server, case=case):
                        self.assertTrue(session_of(server, case) in found)

    def test_no_line_is_unreadable(self):
        for server in SERVERS:
            with self.subTest(server=server):
                self.assertEqual(self.done[server].returncode, 0, self.done[server].stderr)
                self.assertIn("0 unreadable", self.done[server].stdout)


if __name__ == "__main__":
    unittest.main()
