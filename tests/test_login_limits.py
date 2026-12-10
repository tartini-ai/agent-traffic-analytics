"""Wrong passwords per address (login_limits.py): counted in memory only, under a salted hash of the address.

    python3 -I -m unittest discover -s tests -p test_login_limits.py -v      (from the AgentCake folder)

After address_tries wrong passwords in a row from one address, it waits address_wait_minutes before it may try again
(5 and 15, as PostHog 1.19.0 set django-axes); wrong passwords further apart than the wait do not add up, and a login
from the address clears its count. A new password clears every count. The address itself is never kept: its count is
under the salted hash netfacts.address_hashes makes with the visitors' salt, and requests without an address (no
X-Cake-Client-IP: none came through Caddy) share one count. The clock is passed in.
"""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentcake import datafiles, login_limits  # noqa: E402

NOW_MS = 1_800_000_000_000  # a fixed clock: 2027-01-15
MINUTE_MS = 60_000
LOGIN = datafiles.load("data/login.json")
TRIES, WAIT_MS = LOGIN["address_tries"], LOGIN["address_wait_minutes"] * MINUTE_MS
SALT = bytes(range(32))
ADDRESS, OTHER = "203.0.113.7", "198.51.100.23"  # documentation addresses (RFC 5737)


class Waiting(unittest.TestCase):
    def setUp(self):
        self.limits = login_limits.AddressLimits()
        self.key = login_limits.address_key(SALT, ADDRESS)

    def fail(self, times, now_ms=NOW_MS, key=None):
        for _ in range(times):
            self.limits.failed(key or self.key, now_ms)

    def test_the_numbers_are_five_tries_and_fifteen_minutes(self):
        self.assertEqual((TRIES, LOGIN["address_wait_minutes"]), (5, 15))

    def test_an_address_may_try_until_its_fifth_wrong_password_in_a_row(self):
        self.fail(TRIES - 1)
        self.assertEqual(self.limits.wait_ms(self.key, NOW_MS), 0)
        self.fail(1)
        self.assertEqual(self.limits.wait_ms(self.key, NOW_MS), WAIT_MS)

    def test_it_waits_fifteen_minutes_from_its_last_wrong_password(self):
        self.fail(TRIES)
        self.assertEqual(self.limits.wait_ms(self.key, NOW_MS + MINUTE_MS), WAIT_MS - MINUTE_MS)
        self.assertEqual(self.limits.wait_ms(self.key, NOW_MS + WAIT_MS - 1), 1)
        self.assertEqual(self.limits.wait_ms(self.key, NOW_MS + WAIT_MS), 0)

    def test_after_the_wait_it_has_its_tries_again(self):
        self.fail(TRIES)
        later = NOW_MS + WAIT_MS
        self.fail(TRIES - 1, later)
        self.assertEqual(self.limits.wait_ms(self.key, later), 0)
        self.fail(1, later)
        self.assertEqual(self.limits.wait_ms(self.key, later), WAIT_MS)

    def test_the_numbers_are_the_data_files(self):
        with mock.patch.dict(datafiles.load("data/login.json"), {"address_tries": 2, "address_wait_minutes": 1}):
            self.fail(2)
            self.assertEqual(self.limits.wait_ms(self.key, NOW_MS), MINUTE_MS)

    def test_wrong_passwords_further_apart_than_the_wait_do_not_add_up(self):
        for attempt in range(TRIES * 2):
            self.fail(1, NOW_MS + attempt * WAIT_MS)
            self.assertEqual(self.limits.wait_ms(self.key, NOW_MS + attempt * WAIT_MS), 0, attempt)

    def test_a_login_clears_the_addresss_count(self):
        self.fail(TRIES - 1)
        self.limits.succeeded(self.key)
        self.fail(TRIES - 1)
        self.assertEqual(self.limits.wait_ms(self.key, NOW_MS), 0)

    def test_another_address_has_its_own_count(self):
        self.fail(TRIES)
        other = login_limits.address_key(SALT, OTHER)
        self.assertEqual(self.limits.wait_ms(other, NOW_MS), 0)

    def test_a_new_password_clears_every_count(self):
        self.assertFalse(self.limits.follow("first salt"), "the first password seen is no change")
        self.fail(TRIES)
        self.assertFalse(self.limits.follow("first salt"))
        self.assertEqual(self.limits.wait_ms(self.key, NOW_MS), WAIT_MS)
        self.assertTrue(self.limits.follow("second salt"))
        self.assertEqual(self.limits.wait_ms(self.key, NOW_MS), 0)

    def test_a_password_set_where_there_was_none_is_a_change(self):
        self.assertFalse(self.limits.follow(None), "the first state seen is no change")
        self.assertTrue(self.limits.follow("first salt"))
        self.assertFalse(self.limits.follow("first salt"))

    def test_counts_older_than_the_wait_are_dropped(self):
        for number in range(TRIES * 4):
            self.limits.failed(login_limits.address_key(SALT, f"203.0.113.{number}"), NOW_MS)
        self.assertEqual(len(self.limits), TRIES * 4)
        self.fail(1, NOW_MS + WAIT_MS)
        self.assertEqual(len(self.limits), 1)

    def test_a_wrong_password_takes_no_longer_with_many_addresses_counted(self):
        """The counts are kept oldest first, so a wrong password drops the run-out ones from the front and looks at no
        other: a refused sign-up costs no hashing, and 100,000 addresses counted within the wait must not make each
        one look at all of them (1,000 wrong passwords: about a millisecond, against seconds for a look at every
        count each time)."""
        many = 100_000
        self.limits._counts.update((f"key{number}", (1, NOW_MS + number)) for number in range(many))
        started = time.perf_counter()
        for number in range(1000):
            self.limits.failed(f"new{number}", NOW_MS + many)
        elapsed = time.perf_counter() - started
        if elapsed >= 0.5:  # self.fail is this class's own: raise as an assertion would
            raise self.failureException(f"1,000 wrong passwords took {elapsed:.2f} s")
        self.assertEqual(len(self.limits), many + 1000)
        self.limits.failed(self.key, NOW_MS + WAIT_MS + many - 1)  # every older count has run out by then, no new one
        self.assertEqual(list(self.limits._counts)[-1001:], [f"new{number}" for number in range(1000)] + [self.key])
        self.assertEqual(len(self.limits), 1001)

    def test_a_count_run_out_behind_a_newer_one_starts_again_from_one(self):
        """The clock is read before the lock, so two counts can be kept a little out of order: one that has run out
        behind a newer one still counts from 1, and waits for nothing meanwhile."""
        other = login_limits.address_key(SALT, OTHER)
        self.fail(TRIES, NOW_MS + 10)
        self.limits.failed(other, NOW_MS + 20)
        self.limits.failed(other, NOW_MS)  # read before the lock, written after: an older time at the back
        self.assertEqual(self.limits.wait_ms(self.key, NOW_MS + 10 + WAIT_MS), 0)
        self.fail(1, NOW_MS + 10 + WAIT_MS)
        self.assertEqual(self.limits._counts[self.key], (1, NOW_MS + 10 + WAIT_MS))


class AddressKeys(unittest.TestCase):
    def test_the_key_is_a_salted_hash_never_the_address(self):
        key = login_limits.address_key(SALT, ADDRESS)
        self.assertNotIn(ADDRESS, key)
        self.assertEqual(key, login_limits.address_key(SALT, ADDRESS))
        self.assertNotEqual(key, login_limits.address_key(bytes(32), ADDRESS))
        self.assertNotEqual(key, login_limits.address_key(SALT, OTHER))

    def test_an_address_written_two_ways_is_one_key(self):
        self.assertEqual(login_limits.address_key(SALT, "2001:db8::7"),
                         login_limits.address_key(SALT, "2001:0db8:0000::0007"))
        self.assertEqual(login_limits.address_key(SALT, "::ffff:203.0.113.7"), login_limits.address_key(SALT, ADDRESS))

    def test_an_ipv6_address_counts_with_the_rest_of_its_48(self):
        """A host commonly holds a whole /64 of IPv6 or more and can take a new address at will: an IPv6 address counts
        with the rest of its /48 (netfacts.ip_prefix's network, the one net_hash names); an IPv4 address counts alone."""
        key = login_limits.address_key(SALT, "2001:db8:1:2::7")
        self.assertEqual(key, login_limits.address_key(SALT, "2001:db8:1:ffff:aaaa::9"))
        self.assertNotEqual(key, login_limits.address_key(SALT, "2001:db8:2::7"))
        self.assertNotEqual(login_limits.address_key(SALT, ADDRESS), login_limits.address_key(SALT, "203.0.113.8"))

    def test_requests_without_an_address_share_one_count(self):
        limits = login_limits.AddressLimits()
        keys = {login_limits.address_key(SALT, value) for value in (None, "", "not an address", " ")}
        self.assertEqual(keys, {login_limits.SHARED})
        for _ in range(TRIES):
            limits.failed(login_limits.SHARED, NOW_MS)
        self.assertEqual(limits.wait_ms(login_limits.address_key(SALT, None), NOW_MS), WAIT_MS)

    def test_the_log_names_an_address_by_eight_digits_of_its_key(self):
        key = login_limits.address_key(SALT, ADDRESS)
        self.assertEqual(login_limits.log_name(key), key[:LOGIN["log_hash_hex"]])
        self.assertEqual(len(login_limits.log_name(key)), 8)
        self.assertNotEqual(login_limits.log_name(login_limits.SHARED), "")


if __name__ == "__main__":
    unittest.main()
