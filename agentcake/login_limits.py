"""Wrong passwords per address for the dashboard's login (option A, SERVER.md): counted in memory only, under a salted
hash of the address, never the address.

    address_key(salt, address) -> key    an IPv4 address's ip_hash, an IPv6 address's net_hash (its /48), from
                                         netfacts.address_hashes with the visitors' salt (ip_salt.py); SHARED for a
                                         request without an address
    log_name(key) -> str                 how the log names it: the key's first log_hash_hex digits
    AddressLimits()                      the counts of one listener, with the clock passed in to each call:
        wait_ms(key, now_ms) -> int          how long the address still waits before it may try (0: it may)
        failed(key, now_ms)                  one more wrong password from it
        succeeded(key)                       a login from it: its count is gone
        follow(password_id) -> bool          the password in use (its salt, None for none): another one clears every
                                             count; whether it changed (the first one seen is no change)

After address_tries wrong passwords in a row from one address it waits address_wait_minutes (data/login.json: 5 and
15, the values PostHog 1.19.0 gave django-axes), measured from the last of them; then it has its tries again. As in
django-axes, wrong passwords further apart than the wait do not add up, the tries refused while it waits are not
counted (the caller asks wait_ms first), and a login clears the count. Counts that have run out are dropped as new ones
come (oldest first, so each wrong password looks only at those), and memory holds at most the addresses that got a
password wrong within the last wait, a few out of order aside. The dashboard listener
takes the address from X-Cake-Client-IP, which Caddy writes over whatever the browser sent, and only Caddy on this
server can connect to that listener; a request without one did not come through Caddy, and all such requests share
one count. An IPv6 address counts with the rest of its /48, the network netfacts.ip_prefix names: a host commonly holds
a whole /64 or more and can take a new address of it at will. The hash's salt is replaced every ip_salt_days, which
starts the counts of that moment over.
"""
import ipaddress
import threading

from agentcake import netfacts
from agentcake.datafiles import load
from agentcake.units import MS_PER_S, S_PER_MIN

SHARED = ""  # the key of every request without an address: no salted hash is empty
NO_ADDRESS = "-"  # how the log names SHARED
UNSEEN = object()  # the password before the first one seen: None is a password state of its own (none set)


def settings():
    return load("data/login.json")


def address_key(salt, address):
    hashes = netfacts.address_hashes(salt, address) if address else {}
    if not hashes:
        return SHARED
    return hashes["net_hash"] if _ipv6(address) else hashes["ip_hash"]


def log_name(key):
    return key[:settings()["log_hash_hex"]] if key else NO_ADDRESS


class AddressLimits:
    def __init__(self):
        self._counts = {}  # key -> (wrong passwords in a row, the time of the last one)
        self._password = UNSEEN
        self._lock = threading.Lock()  # the listener answers each request in a thread of its own

    def __len__(self):
        return len(self._counts)

    def wait_ms(self, key, now_ms):
        with self._lock:
            count, last_ms = self._counts.get(key, (0, now_ms))
            left = last_ms + _wait_ms() - now_ms
            return left if count >= settings()["address_tries"] and left > 0 else 0

    def failed(self, key, now_ms):
        with self._lock:
            self._drop_run_out(now_ms)
            count, last_ms = self._counts.pop(key, (0, now_ms))  # put back at the end: the counts stay oldest first
            if now_ms - last_ms >= _wait_ms():  # run out behind a newer count (the clock is read before the lock)
                count = 0
            self._counts[key] = (count + 1, now_ms)

    def succeeded(self, key):
        with self._lock:
            self._counts.pop(key, None)

    def follow(self, password_id):
        with self._lock:
            changed = self._password is not UNSEEN and password_id != self._password
            if changed:
                self._counts.clear()
            self._password = password_id
            return changed

    def _drop_run_out(self, now_ms):
        """Forget each count whose last wrong password is a whole wait ago: it waits no more, and the next wrong
        password from it starts again from 1. The counts are kept oldest first (failed), so only the run-out ones at
        the front are looked at: a refused sign-up costs no hashing, and many addresses must not make each wrong
        password look at all of them. One run out behind a newer one (the clock is read before the lock) stays until
        those before it go, and failed counts it from 1 meanwhile; wait_ms never waits on it."""
        wait = _wait_ms()
        while self._counts:
            key, (_, last_ms) = next(iter(self._counts.items()))
            if now_ms - last_ms < wait:
                return
            del self._counts[key]


def _ipv6(address):
    """Whether an address (one netfacts.address_hashes took) is IPv6 of its own, not an IPv4 address written as IPv6."""
    ip = ipaddress.ip_address(address.strip())
    return ip.version == netfacts.IPV6 and ip.ipv4_mapped is None


def _wait_ms():
    return settings()["address_wait_minutes"] * S_PER_MIN * MS_PER_S
