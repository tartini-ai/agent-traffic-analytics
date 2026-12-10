"""A session's id changes no setting but the one that names sessions (agentcake/delete_rows.py scrub_settings, run by
every deletion and by Delete all data, in cake.db and in its backups).

    python3 -I -m unittest discover -s tests -p test_delete_settings.py -v      (from the AgentCake folder)

A visitor picks its session's id (an upload's s: letters and digits, up to 40). Deleting a session used to replace its
id, as a word, in every setting cake.db keeps, the names of a value's fields included: a session called "salt", once
deleted, left ip_salt as {"deleted": ..., "since_ms": ...}, and every upload with an address and every log import
failed with KeyError until the salt's period ended (ip_salt_days, 30 days by default). Only the setting that names
sessions, `agentcake migrate`'s record of the sessions it could not copy, loses an id now: an entry whose session is
the deleted one, compared whole, becomes DELETED_MARK.
"""
import os
import re
import sqlite3
import sys
import unittest
from contextlib import closing

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_collect import T0, CollectCase, batch  # noqa: E402
from agentcake import chunk_erase, delete, delete_rows, ip_salt, log_report, paths, store, visit_upgrade  # noqa: E402
from agentcake.api import deletion  # noqa: E402
from agentcake.datafiles import sizes  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402

WORD = re.compile(r"[A-Za-z0-9]+")  # what an upload's session id is made of
MOST_ID_CHARS = sizes()["max_chars"]["session_id"]  # the longest session id an upload keeps (upload.py)
ADDRESS = {"X_Cake_Client_IP": "203.0.113.7"}  # the load balancer's header: an upload with an address uses the salt
MIGRATED = "migratedvisit1"  # a session `agentcake migrate` could not copy, which is not deleted here


def rows_of(database, session_id):
    """How many rows of the database name the session: the sessions table's own, and those of every table with a
    session_id column (store.SESSION_TABLES)."""
    with closing(sqlite3.connect(database)) as con:
        tables = [name for (name,) in con.execute(store.SESSION_TABLES)]
        found = con.execute("SELECT COUNT(*) FROM sessions WHERE id=?", (session_id,)).fetchone()[0]
        for table in tables:
            found += con.execute(f"SELECT COUNT(*) FROM {table} WHERE session_id=?", (session_id,)).fetchone()[0]
    return found


class SessionsNamedLikeSettings(CollectCase):
    settings = {"public_listen": "127.0.0.1:9", "path_prefix": "/cake", "trust_lb": True}

    def setUp(self):
        super().setUp()
        self.assertEqual(self.post(batch(), public=True, **ADDRESS).status, 204)  # the salt, made by the first upload
        store.set_setting(self.con, chunk_erase.NOTED, T0, T0)
        store.set_setting(self.con, "registration", {"body": {"email": "owner@example.com", "company": "Example shop",
                                                              "updates": False}, "sent_ms": T0}, T0)
        store.set_setting(self.con, visit_upgrade.KEY, {"total_tabs": 3, "error": "no room for the backup",
                                                        "tried_ms": T0, "waiting": "space"}, T0)
        store.set_setting(self.con, "migration", {"from": "0.3.4", "at_ms": T0, "backup": "backups/cake.db",
                                                  "sessions": 2, "failed": [f"{MIGRATED}: the copy differs"]}, T0)
        self.con.commit()
        log_report.update(self.con, {"run": "importrun", "format": "combined", "fields": {}}, {"records": 1}, T0)
        self.con.commit()

    def kept(self):
        return dict(self.con.execute("SELECT key, value FROM settings").fetchall())

    def test_sessions_named_as_every_word_of_the_settings_change_none_of_them(self):
        words = sorted({word for key, value in self.kept().items() for word in WORD.findall(key + " " + value)
                        if len(word) <= MOST_ID_CHARS and word != MIGRATED})
        self.assertIn("salt", words)
        for seq, word in enumerate(words):
            self.assertEqual(self.post(batch(seq=seq, sid=word), public=True, **ADDRESS).status, 204, word)
        before = self.kept()
        delete.delete_sessions(words, now_ms=T0 + 1000)
        self.assertEqual(self.kept(), before)
        self.assertEqual(self.post(batch(seq=len(words), sid="afterwards1"), public=True, **ADDRESS).status, 204)
        self.assertEqual(ip_salt.current(self.con, T0 + 2000), ip_salt.current(self.con, T0 + 3000))

    def test_a_salt_an_earlier_deletion_damaged_is_made_again(self):
        """A database 0.6.4 damaged (its deletion renamed the salt's field) works again: a row that holds no salt this
        module wrote is no salt, and a new one is made, as at the end of a period. Read at a time inside the damaged
        row's period, which the old code read the salt's field at (KeyError), whatever the clock says; then an
        upload, at the clock's time."""
        store.set_setting(self.con, ip_salt.SETTING, {"deleted": "5c" * 16, "since_ms": T0}, T0)
        self.con.commit()
        salt = ip_salt.current(self.con, T0 + 1000)
        self.assertEqual(store.setting(self.con, ip_salt.SETTING), {"salt": salt.hex(), "since_ms": T0 + 1000})
        store.set_setting(self.con, ip_salt.SETTING, {"deleted": "5c" * 16, "since_ms": T0}, T0)
        self.con.commit()
        self.assertEqual(self.post(batch(seq=1, sid="afterdamage1"), public=True, **ADDRESS).status, 204)
        self.assertEqual(sorted(store.setting(self.con, ip_salt.SETTING)), ["salt", "since_ms"])

    def test_delete_all_data_keeps_the_settings_in_the_database_and_its_backup(self):
        """The settings page's Delete all data deletes every session the way one deletion does, in cake.db and in each
        backup (delete_backups.py): neither loses a setting's field to a session named after it."""
        self.assertEqual(self.post(batch(seq=1, sid="salt"), public=True, **ADDRESS).status, 204)
        backup = os.path.join(paths.home(), SETTINGS["backup_dir"], "cake-20261206-000000Z.db")
        os.makedirs(os.path.dirname(backup))
        with closing(sqlite3.connect(backup)) as copy:
            self.con.backup(copy)
        every = deletion._every_session()
        self.assertIn("salt", every)
        before = self.kept()
        for database in (paths.db_file(), backup):
            self.assertGreater(rows_of(database, "salt"), 0, database)
        delete.delete_sessions(every, now_ms=T0 + 1000)
        self.assertEqual(self.kept(), before)
        with closing(sqlite3.connect(backup)) as copy:
            self.assertEqual(dict(copy.execute("SELECT key, value FROM settings").fetchall()), before)
        for database in (paths.db_file(), backup):
            self.assertEqual(rows_of(database, "salt"), 0, database)
        self.assertEqual(self.post(batch(seq=2, sid="afterwards2"), public=True, **ADDRESS).status, 204)

    def test_the_migration_record_loses_the_deleted_session_whole_and_nothing_else(self):
        store.set_setting(self.con, "migration", {"from": "0.3.4", "at_ms": T0, "failed": [
            f"{MIGRATED}: the copy differs", "othervisit2: no room", f"{MIGRATED}x: a longer id"]}, T0)
        self.con.commit()
        delete_rows.scrub_settings(self.con, [MIGRATED], T0 + 1000)
        self.assertEqual(store.setting(self.con, "migration"), {"from": "0.3.4", "at_ms": T0, "failed": [
            delete_rows.DELETED_MARK, "othervisit2: no room", f"{MIGRATED}x: a longer id"]})


if __name__ == "__main__":
    unittest.main()
