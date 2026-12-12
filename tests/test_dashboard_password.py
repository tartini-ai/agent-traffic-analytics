"""The dashboard's account (dashboard_password.py): scrypt, the rules a new password meets, the email address, and where
they are kept.

    python3 -I -m unittest discover -s tests -p test_dashboard_password.py -v      (from the AgentCake folder)

One account, an email address and a password. The password is kept as scrypt's hash (hashlib.scrypt) with the
parameters and the salt it was made with, so that a record made before the parameters in data/login.json were raised
still matches; hashes are compared with hmac.compare_digest. A new password has at least 15 characters, with no rule on
kinds of characters (NIST SP 800-63B-4), and is refused when it holds the product's name, the website's domain, the
dashboard's host name or the account's whole email address, or is one character repeated. The email address is
compared in lower case without the spaces around it. The record is a row of a table of its own in cake.db, out of reach
of a deletion: deleting a session rewrites its id wherever the settings table names it, and a visitor chooses the id.
Setting a password ends every login and clears the failed attempts counted. Matching the email address, changing the
password in Settings and a cake.db a 0.6.5 candidate set up: test_dashboard_account.py.
Most tests make records with tiny scrypt parameters (mock.patch.dict on the loaded data file); one makes a real one.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import long_input  # noqa: E402
from api_client import Client  # noqa: E402
from cake_home import scratch  # noqa: E402
from agentcake import dashboard_password, datafiles, delete, store  # noqa: E402  (api_client puts the repository first)
from agentcake.wording import product  # noqa: E402

NOW_MS = 1_800_000_000_000  # a fixed clock: 2027-01-15
DAY_MS = 86_400_000
CHEAP = {"n": 2, "r": 1, "p": 1}  # scrypt in microseconds, for the tests that only need some record
GOOD = "violet tractor midnight harbour"  # a phrase that meets every rule
EMAIL = "owner@example.com"  # the account's
SETTINGS = {"site_domain": "shop.example.com", "dashboard_url": "https://agentcake.example.com"}


def setUpModule():
    scratch(unittest.addModuleCleanup)


def cheap_scrypt(test):
    patched = mock.patch.dict(datafiles.load("data/login.json")["scrypt"], CHEAP)
    patched.start()
    test.addCleanup(patched.stop)


class Hashing(unittest.TestCase):
    def setUp(self):
        cheap_scrypt(self)

    def test_the_password_matches_the_record_made_from_it(self):
        self.assertTrue(dashboard_password.matches(GOOD, dashboard_password.made(GOOD, NOW_MS, EMAIL)))

    def test_another_password_does_not_match(self):
        record = dashboard_password.made(GOOD, NOW_MS, EMAIL)
        for other in (GOOD + " ", GOOD.upper(), "violet tractor midnight harbou", ""):
            self.assertFalse(dashboard_password.matches(other, record), repr(other))

    def test_a_password_longer_than_max_chars_never_matches_and_is_not_read(self):
        record, most = dashboard_password.made(GOOD, NOW_MS, EMAIL), dashboard_password.settings()["max_chars"]
        with mock.patch.object(unicodedata, "normalize", side_effect=AssertionError("read")):
            self.assertFalse(dashboard_password.matches(GOOD + "x" * most, record))

    def test_a_password_is_checked_in_bounded_time_on_long_input(self):
        record = dashboard_password.made(GOOD, NOW_MS, EMAIL)
        long = "e" + long_input.repeated("\u0301\u0316")  # one letter, then marks of two classes in turn
        right, took = long_input.seconds(dashboard_password.matches, long, record)
        self.assertFalse(right)
        self.assertLess(took, long_input.LONG_INPUT_S)

    def test_the_record_keeps_the_algorithm_its_parameters_its_salt_when_it_was_set_and_the_email(self):
        record = dashboard_password.made(GOOD, NOW_MS, f"  {EMAIL} ")
        self.assertEqual((record.algorithm, record.n, record.r, record.p, record.set_ms, record.email),
                         ("scrypt", CHEAP["n"], CHEAP["r"], CHEAP["p"], NOW_MS, EMAIL))
        self.assertNotIn(GOOD, repr(record))

    def test_each_record_has_a_salt_of_its_own(self):
        first, second = dashboard_password.made(GOOD, NOW_MS, EMAIL), dashboard_password.made(GOOD, NOW_MS, EMAIL)
        self.assertNotEqual(first.salt, second.salt)
        self.assertNotEqual(first.hash, second.hash)

    def test_the_parameters_are_the_data_files(self):
        with mock.patch.dict(datafiles.load("data/login.json")["scrypt"], {"n": 4, "r": 2, "p": 3}):
            record = dashboard_password.made(GOOD, NOW_MS, EMAIL)
        self.assertEqual((record.n, record.r, record.p), (4, 2, 3))

    def test_a_record_made_with_older_parameters_still_matches(self):
        older = dashboard_password.made(GOOD, NOW_MS, EMAIL)
        with mock.patch.dict(datafiles.load("data/login.json")["scrypt"], {"n": 8, "r": 2}):
            self.assertTrue(dashboard_password.matches(GOOD, older))
            self.assertFalse(dashboard_password.matches(GOOD + "!", older))

    def test_a_record_of_another_algorithm_matches_nothing(self):
        record = dashboard_password.made(GOOD, NOW_MS, EMAIL)._replace(algorithm="pbkdf2_sha256")
        self.assertFalse(dashboard_password.matches(GOOD, record))

    def test_hashes_are_compared_in_constant_time(self):
        record = dashboard_password.made(GOOD, NOW_MS, EMAIL)
        with mock.patch.object(dashboard_password.hmac, "compare_digest", return_value=True) as compared:
            self.assertTrue(dashboard_password.matches("anything else entirely", record))
        compared.assert_called_once()

    def test_a_lone_surrogate_is_hashed_like_any_other_character(self):
        """JSON can carry half of a UTF-16 pair (\\ud800), which has no UTF-8: it is hashed all the same, never an
        error, so a login that sends one gets a wrong password, counted (test_api_login.py)."""
        record = dashboard_password.made("\ud800 and the rest of it", NOW_MS, EMAIL)
        self.assertTrue(dashboard_password.matches("\ud800 and the rest of it", record))
        self.assertFalse(dashboard_password.matches("\udc00 and the rest of it", record))

    def test_the_same_text_typed_two_ways_matches(self):
        """é as one character or as e and its accent: a terminal and a browser may type either (NFKC)."""
        composed = "café au lait sur la terrasse"
        decomposed = unicodedata.normalize("NFD", composed)
        self.assertNotEqual(composed, decomposed)
        self.assertTrue(dashboard_password.matches(decomposed, dashboard_password.made(composed, NOW_MS, EMAIL)))


class RealParameters(unittest.TestCase):
    def test_a_record_with_the_shipped_parameters_matches(self):
        """N=2^14, r=8, p=5 (OWASP's set, 16 MiB each): within the memory limit hashlib is given."""
        shipped = datafiles.load("data/login.json")["scrypt"]
        self.assertEqual((shipped["n"], shipped["r"], shipped["p"]), (2 ** 14, 8, 5))
        record = dashboard_password.made(GOOD, NOW_MS, EMAIL)
        self.assertTrue(dashboard_password.matches(GOOD, record))
        self.assertEqual(len(bytes.fromhex(record.hash)), shipped["hash_bytes"])
        self.assertEqual(len(bytes.fromhex(record.salt)), shipped["salt_bytes"])


class NewPassword(unittest.TestCase):
    def problem(self, password, email=EMAIL, **settings):
        return dashboard_password.problem(password, dict(SETTINGS, **settings), email)

    def test_the_whole_email_address_is_refused_with_a_sentence_that_does_not_repeat_it(self):
        for password in (f"{EMAIL}-river-lantern", "OWNER@EXAMPLE.COM river lantern", "owner example com is me"):
            with self.subTest(password=password):
                said = self.problem(password)
                self.assertEqual(said, "The password can't contain your email address.")
                self.assertNotIn(EMAIL, said)

    def test_a_part_of_the_email_address_is_no_refused_word(self):
        """Only the whole address: the part before the @ ("jo" for a short one) would refuse many good passwords."""
        self.assertIsNone(self.problem("jo and the river lantern", email="jo@example.com"))
        self.assertIsNone(self.problem("owner of the river lantern"))

    def test_without_an_email_address_no_word_of_it_is_refused(self):
        self.assertIsNone(self.problem("owner example com river", email=None))

    def test_a_long_phrase_meets_every_rule(self):
        self.assertIsNone(self.problem(GOOD))

    def test_fewer_than_15_characters_are_refused(self):
        self.assertIsNotNone(self.problem("tractor harbou"))  # 14
        self.assertIsNone(self.problem("tractor harbour"))  # 15

    def test_more_than_max_chars_are_refused_as_typed(self):
        most = dashboard_password.settings()["max_chars"]
        self.assertIsNone(self.problem(("violet tractor " * most)[:most]))
        with mock.patch.object(unicodedata, "normalize", side_effect=AssertionError("read")):
            self.assertEqual(self.problem(("violet tractor " * most)[:most + 1]),
                             f"The password can have at most {most:,} characters.")

    def test_characters_are_counted_not_bytes(self):
        self.assertIsNotNone(self.problem("é" * 7 + "猫" * 7))  # 14 characters, 35 bytes of UTF-8
        self.assertIsNone(self.problem("é猫" * 7 + "x"))

    def test_a_character_normalized_into_many_still_counts_as_one(self):
        """NFKC writes some characters as several (U+FDFA as 18, U+3300 as 4): the length is counted both as typed and
        once normalized, and the shorter one must reach min_chars."""
        self.assertIsNotNone(self.problem("\ufdfa"))
        self.assertIsNotNone(self.problem("\u3300\u3301\u3302\u3303"))
        self.assertIsNotNone(self.problem("e\u0301" * 8))  # 16 typed, 8 once normalized
        self.assertIsNone(self.problem("\ufdfa" + "tractor harbour"))

    def test_there_is_no_rule_on_kinds_of_characters(self):
        for password in ("only lower case words", "1234567890123456789", "ONLY UPPER CASE WORDS"):
            self.assertIsNone(self.problem(password), password)

    def test_the_products_name_is_refused_however_it_is_written(self):
        name = product()["name"]
        for password in (f"my {name} dashboard", f"{name.upper()} 2027 yes", "agent-cake every day ok",
                         f"{product()['command']}{product()['command']}"):
            self.assertIsNotNone(self.problem(password), password)

    def test_the_websites_domain_is_refused(self):
        self.assertIsNotNone(self.problem("Shop.Example.Com forever"))
        self.assertIsNotNone(self.problem("shop-example-com forever"))
        self.assertIsNone(self.problem("shop.example.com forever", site_domain=""))

    def test_the_dashboards_host_name_is_refused(self):
        phrase = "stats.example.net is mine"
        self.assertIsNotNone(self.problem(phrase, dashboard_url="https://stats.example.net", site_domain=""))
        self.assertIsNone(self.problem(phrase, dashboard_url="", site_domain=""))

    def test_one_character_repeated_is_refused(self):
        for password in ("a" * 20, " " * 15, "猫" * 16):
            self.assertIsNotNone(self.problem(password), password)

    def test_one_character_repeated_as_typed_is_refused_however_it_normalizes(self):
        """NFKC writes some characters as several (U+2474 as "(1)", U+FDFA as 18, U+3300 as 4): one of them typed
        over and over is still one character repeated."""
        for char in ("\u2474", "\ufdfa", "\u3300"):
            with self.subTest(char=f"U+{ord(char):04X}"):
                self.assertIsNotNone(self.problem(char * 15))


class Availability(unittest.TestCase):
    def test_a_python_without_scrypt_is_told_apart(self):
        """hashlib.scrypt needs Python built with OpenSSL (macOS's /usr/bin/python3, on LibreSSL, has none)."""
        self.assertTrue(dashboard_password.available())
        with mock.patch.object(dashboard_password, "hashlib", spec=["sha256"]):
            self.assertFalse(dashboard_password.available())


class Home(unittest.TestCase):
    def setUp(self):
        cheap_scrypt(self)
        self.home = tempfile.mkdtemp(prefix="agentcake-dashboard-password-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patched = mock.patch.dict(os.environ, {"CAKE_HOME": self.home})
        patched.start(); self.addCleanup(patched.stop)
        self.con = store.db()
        self.addCleanup(self.con.close)

    def set_password(self, password, now_ms=NOW_MS):
        return dashboard_password.replace(self.con, dashboard_password.made(password, now_ms, EMAIL))

    def add_login(self, digest, expires_ms=NOW_MS + DAY_MS):
        self.con.execute("INSERT INTO dashboard_logins(hash, created_ms, expires_ms) VALUES (?, ?, ?)",
                         (digest, NOW_MS, expires_ms))
        self.con.commit()

    def rows(self, table):
        return self.con.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()


class StartsALogin:
    """A connection to cake.db that, just before its first DELETE on dashboard_logins, has another connection start a
    login and commit it: the server logging someone in, in its own process, while the command sets the password."""
    def __init__(self, con, other, digest):
        self.con, self.other, self.digest, self.started = con, other, digest, False

    def execute(self, sql, *args):
        if not self.started and sql.lstrip().upper().startswith("DELETE FROM DASHBOARD_LOGINS"):
            self.started = True
            self.other.execute("INSERT INTO dashboard_logins(hash, created_ms, expires_ms) VALUES (?, ?, ?)",
                               (self.digest, NOW_MS, NOW_MS + DAY_MS))
            self.other.commit()
        return self.con.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self.con, name)


class Storage(Home):
    def test_none_is_set_at_first(self):
        self.assertIsNone(dashboard_password.current(self.con))

    def test_a_password_set_is_read_back(self):
        self.set_password(GOOD)
        record = dashboard_password.current(self.con)
        self.assertTrue(dashboard_password.matches(GOOD, record))
        self.assertEqual((record.set_ms, record.failures), (NOW_MS, 0))

    def test_setting_one_ends_every_login_and_clears_the_wrong_passwords_counted(self):
        self.set_password(GOOD)
        self.con.execute("UPDATE dashboard_password SET failures = 99")
        self.add_login("a" * 64); self.add_login("b" * 64)
        self.assertEqual(self.set_password("another phrase entirely", NOW_MS + 1), 2)
        self.assertEqual(self.rows("dashboard_logins"), [])
        record = dashboard_password.current(self.con)
        self.assertEqual((record.failures, record.logins_ended, record.set_ms), (0, 2, NOW_MS + 1))
        self.assertTrue(dashboard_password.matches("another phrase entirely", record))

    def test_logins_that_had_ended_by_themselves_go_too_but_are_not_counted(self):
        """How many logins setting a password ended (the command prints it, the server's log keeps it): those still
        open then. One whose 14 days were over had ended already; it is deleted all the same."""
        self.set_password(GOOD)
        self.add_login("a" * 64)
        self.add_login("b" * 64, expires_ms=NOW_MS + 1)
        self.assertEqual(self.set_password("another phrase entirely", NOW_MS + 1), 1)
        self.assertEqual(self.rows("dashboard_logins"), [])
        self.assertEqual(dashboard_password.current(self.con).logins_ended, 1)

    def test_a_login_started_while_one_is_set_is_ended_and_counted(self):
        """The logins are counted as they are deleted, in the write that sets the password: one the server starts
        meanwhile is ended and counted with the rest, never ended uncounted."""
        self.set_password(GOOD)
        self.add_login("a" * 64)
        other = store.db()
        self.addCleanup(other.close)
        con = StartsALogin(self.con, other, "b" * 64)
        ended = dashboard_password.replace(con, dashboard_password.made("another phrase entirely", NOW_MS + 1, EMAIL))
        self.assertTrue(con.started)
        self.assertEqual(self.rows("dashboard_logins"), [])
        self.assertEqual((ended, dashboard_password.current(self.con).logins_ended), (2, 2))

    def test_forget_takes_the_password_and_every_login(self):
        self.set_password(GOOD)
        self.add_login("c" * 64)
        dashboard_password.forget(self.con)
        self.assertIsNone(dashboard_password.current(self.con))
        self.assertEqual(self.rows("dashboard_logins"), [])

    def test_the_password_is_in_no_file_of_the_data_folder(self):
        self.set_password(GOOD)
        self.con.close()
        for folder, _, names in os.walk(self.home):
            for name in names:
                with open(os.path.join(folder, name), "rb") as f:
                    self.assertNotIn(GOOD.encode(), f.read(), name)

    def test_a_replaced_hash_is_gone_from_the_database_files(self):
        self.set_password(GOOD)
        old = dashboard_password.current(self.con).hash
        self.set_password("another phrase entirely", NOW_MS + 1)
        for name in os.listdir(self.home):
            if name.startswith("cake.db"):
                with open(os.path.join(self.home, name), "rb") as f:
                    data = f.read()
                self.assertNotIn(old.encode(), data, name)
                self.assertNotIn(bytes.fromhex(old), data, name)


class Deletions(Home):
    """Deleting sessions, one or all, rewrites their ids in the settings table's values; the dashboard's two tables
    are not there, and no session id, whatever a visitor names it, changes them."""
    NAMES = ("scrypt", "salt", "hash", "n", "r", "p", "algorithm", "failures")

    def setUp(self):
        super().setUp()
        self.set_password(GOOD)
        self.add_login("d" * 64)
        for at, sid in enumerate(self.NAMES):
            self.con.execute("INSERT INTO sessions(id, start_ms, end_ms) VALUES (?, ?, ?)", (sid, NOW_MS + at,
                                                                                         NOW_MS + at))
        self.con.commit()
        self.before = (self.rows("dashboard_password"), self.rows("dashboard_logins"))

    def test_deleting_sessions_named_like_its_fields_leaves_both_tables_as_they_were(self):
        delete.delete_sessions(list(self.NAMES), now_ms=NOW_MS + 60_000)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)
        self.assertEqual((self.rows("dashboard_password"), self.rows("dashboard_logins")), self.before)
        self.assertTrue(dashboard_password.matches(GOOD, dashboard_password.current(self.con)))

    def test_delete_all_data_leaves_both_tables_as_they_were(self):
        answer = Client().post("/api/delete", {"all": True})
        self.assertEqual(answer.status, 200, answer.body)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)
        self.assertEqual((self.rows("dashboard_password"), self.rows("dashboard_logins")), self.before)


class NoSessionColumn(Home):
    def test_neither_table_has_a_session_id_column(self):
        """A table with a session_id column is a session's: retention and deletions empty it (store.SESSION_TABLES)."""
        tables = {name for (name,) in self.con.execute(store.SESSION_TABLES)}
        self.assertFalse({"dashboard_password", "dashboard_logins"} & tables)
        for table in ("dashboard_password", "dashboard_logins"):
            with self.assertRaises(sqlite3.OperationalError):
                self.con.execute(f"SELECT session_id FROM {table}")


if __name__ == "__main__":
    unittest.main()
