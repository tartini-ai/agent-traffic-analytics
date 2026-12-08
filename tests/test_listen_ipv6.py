"""public_listen with an IPv6 address (server.make_listeners): the public listener gets an IPv6 socket. [::], all of
this computer's addresses, takes IPv4 connections too, as 0.0.0.0 takes all of IPv4's; another IPv6 address takes that
address; an IPv4 address is bound as before.

    python3 -I -m unittest discover -s tests -p test_listen_ipv6.py -v      (from the AgentCake folder)

Each listener is on a port the system picks (port 0), and a test connects to it: a listening socket takes the
connection whether or not it is served yet. Where this computer cannot listen on ::1 (a Python without IPv6, or IPv6
turned off), the IPv6 tests are skipped and say why; where its IPv6 sockets cannot take IPv4 too (no dual stack), so is
the IPv4 half of [::].
"""
import os
import socket
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agentcake import server  # noqa: E402

CONNECT_TIMEOUT_S = 5


def why_no_ipv6():
    """Why this computer cannot listen on ::1, or None where it can."""
    if not socket.has_ipv6:
        return "this Python was built without IPv6"
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind(("::1", 0))
    except OSError as error:
        return f"this computer cannot listen on ::1 ({error})"
    return None


NO_IPV6 = why_no_ipv6()


def taken(host, port):
    """Whether a connection to host:port is taken."""
    try:
        with socket.create_connection((host, port), timeout=CONNECT_TIMEOUT_S):
            return True
    except OSError:
        return False


class PublicListen(unittest.TestCase):
    def public(self, listen):
        """The public listener make_listeners binds for public_listen listen, and its port."""
        local, public = server.make_listeners({"port": 0, "public_listen": listen})
        self.addCleanup(local.server_close)
        self.addCleanup(public.server_close)
        return public, public.server_address[1]

    @unittest.skipIf(NO_IPV6, NO_IPV6)
    def test_all_addresses_take_ipv6_and_ipv4_as_0_0_0_0_does(self):
        public, port = self.public("[::]:0")
        self.assertEqual(public.address_family, socket.AF_INET6)
        self.assertTrue(taken("::1", port), "IPv6")
        if not socket.has_dualstack_ipv6():
            self.skipTest("this computer's IPv6 sockets cannot take IPv4 too (no dual stack)")
        self.assertTrue(taken("127.0.0.1", port), "IPv4 too, on Windows as well (its own default is IPv6 alone)")

    @unittest.skipIf(NO_IPV6, NO_IPV6)
    def test_another_ipv6_address_is_listened_on(self):
        public, port = self.public("[::1]:0")
        self.assertEqual(public.address_family, socket.AF_INET6)
        self.assertTrue(taken("::1", port))

    def test_an_ipv4_address_is_bound_as_before(self):
        public, port = self.public("127.0.0.1:0")
        self.assertEqual(public.address_family, socket.AF_INET)
        self.assertTrue(taken("127.0.0.1", port))


if __name__ == "__main__":
    unittest.main()
