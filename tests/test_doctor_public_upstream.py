"""`agentcake doctor` on a server whose public address answers 502, 503 or 504, as a reverse proxy does when AgentCake's
public listener does not answer it (doctor_public.this_check): the line says where the Caddyfile's reverse_proxy has to
send requests. That is public_listen's address and port, except where public_listen takes all of this computer's
addresses (0.0.0.0, [::]), which is no address a request can be sent to: there it is this computer's own address on the
same port. That is 127.0.0.1, also for [::] where this server's sockets take IPv4 on an IPv6 address (the public
listener turns IPV6_V6ONLY off there), as a server can be without IPv6's ::1 (net.ipv6.conf.all.disable_ipv6=1);
[::1] where they cannot.

    python3 -I -m unittest discover -s tests -p test_doctor_public_upstream.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agentcake import doctor_public  # noqa: E402
from agentcake.wording import text  # noqa: E402

HOST = "cake.brewbean.example"
URL = f"https://{HOST}/cake/cake.js"
BAD_GATEWAY = 502  # what Caddy answers when nothing answers at reverse_proxy's address (http.client gives an int)


class Upstream(unittest.TestCase):
    def line(self, listen):
        c = {"public_listen": listen, "site_key": "ck_upstream"}
        answer = SimpleNamespace(status=BAD_GATEWAY, body=b"")
        _, verdict, info = doctor_public.this_check(c, URL, answer, {"host": HOST})
        self.assertIs(verdict, False)
        return info

    def test_reverse_proxy_is_told_an_address_a_request_can_go_to(self):
        for listen, upstream in (("127.0.0.1:8080", "127.0.0.1:8080"), ("192.0.2.10:8080", "192.0.2.10:8080"),
                                 ("[::1]:8080", "[::1]:8080"), ("0.0.0.0:8080", "127.0.0.1:8080")):
            with self.subTest(listen):
                self.assertEqual(self.line(listen), text("doctor_public_this_upstream", url=URL, status=BAD_GATEWAY,
                                                         host=HOST, listen=upstream))

    def test_all_of_ipv6s_addresses_are_reached_at_127_0_0_1_where_the_listener_takes_ipv4_too(self):
        for dualstack, upstream in ((True, "127.0.0.1:8080"), (False, "[::1]:8080")):
            with self.subTest(dualstack=dualstack), mock.patch("socket.has_dualstack_ipv6", return_value=dualstack):
                self.assertEqual(self.line("[::]:8080"), text("doctor_public_this_upstream", url=URL,
                                                              status=BAD_GATEWAY, host=HOST, listen=upstream))


if __name__ == "__main__":
    unittest.main()
