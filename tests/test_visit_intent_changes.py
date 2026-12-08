"""agentcake/visit_intent.py: a kept intent goes stale on every write it rests on, and is kept only as it was read.

    python3 -I -m unittest discover -s tests -p test_visit_intent_changes.py -v      (from the AgentCake folder)

Whoever writes, SQLite marks the intent stale (schema.sql): an upload, even one received in the same millisecond as
the last, events added to a tab session (as `agentcake migrate` adds them), a tab judged again or leaving, a new merged
verdict. A tab session that moves to another session or is deleted takes the reasons with it, in a backup too: they can
name its pages. An intent is kept only if nothing it rests on changed while it was found, the session was not made
again under its id, and the settings are still the ones it was found under; the session page keeps it after its read
is over. A session whose intent cannot be found, read or kept still opens; a session the lists leave out is noted once;
a session whose tabs cannot be read holds no older one back, and is read again once a page read it, it changed or the
settings did; a round reads only the stale sessions, through their index, at most its batch (even when every one
that failed changed after the round forgot the failures that held none back), and makes the intents
found under other settings stale a batch at a time, never under settings newer than its own; a session deleted before
it is read takes no other's turn. A tab resumed in another tab session is still one tab.
"""
import contextlib
import copy
import json
import os
import sqlite3
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import visit_rows  # noqa: E402
from test_api_tabs import CLAUDE, FIRST, SECOND, T0, THIRD, VISIT, click, page_record  # noqa: E402
from test_judging import S  # noqa: E402
from test_visit_intent import OTHER_VISIT, IntentCase  # noqa: E402
from agentcake import config, delete_rows, intent, shop_pages, store, streams, visit_intent  # noqa: E402
from agentcake.api import tabs, visits  # noqa: E402

CHECKOUT = "Reached checkout (/checkout). Didn't open the order confirmation page."
FAILED = mock.patch("traceback.print_exc")  # the failures below are on purpose: their tracebacks would only be noise


class ChangesCase(IntentCase):
    def home_visit(self, received=None):
        """An agent opens the shop's home page and clicks once."""
        self.view(FIRST, 1, T0, "/", [click(T0 + S)], received=received)
        self.judged(FIRST, "agent", CLAUDE, runs=[(T0, T0 + 3 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1")])

    def order_visit(self):
        """Two tabs: the shop's home page, then checkout and the order confirmation page in the other."""
        self.view(FIRST, 1, T0, "/", [click(T0 + S)])
        self.view(SECOND, 1, T0 + 2 * S, "/checkout", [click(T0 + 3 * S)])
        self.view(SECOND, 2, T0 + 4 * S, "/checkout/success", [click(T0 + 5 * S)])
        self.judged(FIRST, "agent", CLAUDE, runs=[(T0, T0 + S, "agent")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 2 * S, T0 + 5 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])

    def shop_visits(self, count):
        """count one-tab sessions that open the shop and its cart, an hour apart, the oldest first."""
        made = list(zip((FIRST, SECOND, THIRD, "d" * 32), (VISIT, OTHER_VISIT, "9" * 32, "8" * 32)))[:count]
        for n, (sid, visit) in enumerate(made):
            self.shop_visit(sid, visit, T0 + n * 3600 * S)

    def batch_of(self, size):
        """data/intent.json's refresh batch is size while the test runs."""
        rules = copy.deepcopy(intent.load_rules())
        rules["refresh"]["batch"] = size
        patcher = mock.patch.object(intent, "load_rules", return_value=rules)
        patcher.start()
        self.addCleanup(patcher.stop)

    def detail(self):
        return self.get(f"/api/session/{VISIT}", "session")

    def kept_row(self, con=None):
        return (con or self.con).execute("SELECT intent, intent_detail, intent_basis FROM visits WHERE id=?",
                                         (VISIT,)).fetchone()

    def kept_texts(self):
        return [reason["text"] for reason in json.loads(self.kept_row()[1])["reasons"]]

    def read(self, visit=VISIT):
        """What the session page reads, on a connection of its own: (verdict, turns, tabs)."""
        con = visits.connect()
        self.addCleanup(con.close)
        verdict, turns = con.execute(f"SELECT {visits.VERDICT}, {visits.TURN} FROM {visits.SESSIONS} WHERE v.id = ?",
                                     (visit,)).fetchone()
        return con, verdict, turns, tabs.parts(con, [visit])[visit]


class EveryWriteMakesItStale(ChangesCase):
    def test_an_upload_received_in_the_same_millisecond_as_the_last(self):
        self.home_visit(received=T0 + 3 * S)
        self.assertNotEqual(self.detail()["intent"]["key"], "shopping")
        self.view(FIRST, 2, T0 + 2 * S, "/cart", [click(T0 + 3 * S)], received=T0 + 3 * S)
        self.assertEqual(self.detail()["intent"]["key"], "shopping")

    def test_events_added_to_a_tab_session_as_agentcake_migrate_adds_them(self):
        self.home_visit()
        self.assertNotEqual(self.detail()["intent"]["key"], "shopping")
        streams.append(self.con, FIRST, "env", [(T0 + 2 * S, page_record(T0 + 2 * S, "/cart"), FIRST[:16] + "2" * 16)])
        self.con.commit()
        self.assertEqual(self.detail()["intent"]["key"], "shopping")

    def test_a_tab_that_leaves_the_session(self):
        self.view(FIRST, 1, T0, "/", [click(T0 + S)])
        self.view(SECOND, 1, T0 + 2 * S, "/cart", [click(T0 + 3 * S)])
        self.judged(FIRST, "agent", CLAUDE, runs=[(T0, T0 + S, "agent")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 2 * S, T0 + 3 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        self.assertEqual(self.detail()["intent"]["key"], "shopping")
        self.con.execute("UPDATE session_web SET visit_id=NULL WHERE session_id=?", (SECOND,))  # the cart's tab leaves
        self.con.commit()
        self.assertNotEqual(self.detail()["intent"]["key"], "shopping")

    def test_a_tab_that_moves_to_another_session_takes_the_reasons_its_pages_gave(self):
        self.order_visit()
        self.detail()
        self.assertIn("/checkout/success", self.kept_row()[1])
        self.con.execute("UPDATE session_web SET visit_id=? WHERE session_id=?", (OTHER_VISIT, SECOND))
        self.con.commit()
        self.assertEqual(self.kept_row(), (None, None, None), "nor has a backup made from now on")

    def test_a_deleted_tab_session_takes_the_reasons_its_pages_gave_in_a_backup_too(self):
        self.order_visit()
        self.detail()
        self.assertIn("/checkout/success", self.kept_row()[1])
        backup = sqlite3.connect(os.path.join(os.environ["CAKE_HOME"], "backup.db"))  # as delete_backups.py opens one
        self.addCleanup(backup.close)
        self.con.backup(backup)
        for con in (backup, self.con):
            delete_rows.delete_plain(con, SECOND)  # its visit's row stays: in the backup it is named after no deletion
            con.commit()
            self.assertEqual(self.kept_row(con), (None, None, None))


class ItIsKeptOnlyAsItWasRead(ChangesCase):
    def test_not_after_an_upload_while_it_was_found(self):
        self.shop_visit()
        found = intent.decide

        def upload_meanwhile(*args, **kwargs):
            out = found(*args, **kwargs)
            self.view(FIRST, 3, T0 + 5 * S, "/checkout")
            return out

        with mock.patch.object(intent, "decide", side_effect=upload_meanwhile):
            self.assertEqual(visit_intent.refresh(time.monotonic() + 60), 1)
        self.assertIsNone(self.kept(), "found from what was there before the upload")
        self.assertEqual(visit_intent.refresh(time.monotonic() + 60), 1)
        self.assertEqual(self.kept_texts()[0], CHECKOUT)

    def test_not_after_the_session_was_made_again_under_its_id(self):
        self.shop_visit()
        found = intent.decide

        def made_again(*args, **kwargs):
            out = found(*args, **kwargs)
            self.con.execute("DELETE FROM visits WHERE id=?", (VISIT,))
            self.con.commit()  # what the tab gets while its session has no row changes no row
            streams.append(self.con, FIRST, "env",
                           [(T0 + 5 * S, page_record(T0 + 5 * S, "/checkout"), FIRST[:16] + "3" * 16)])
            self.con.commit()
            visit_rows.joined(self.con, VISIT, [(FIRST, "w1")])
            return out

        with mock.patch.object(intent, "decide", side_effect=made_again):
            visit_intent.refresh(time.monotonic() + 60)
        self.assertIsNone(self.kept(), "a session made again starts from a revision no earlier row had")
        visit_intent.refresh(time.monotonic() + 60)
        self.assertEqual(self.kept_texts()[0], CHECKOUT)

    def test_not_under_settings_changed_since_even_after_a_round_kept_the_newer_one(self):
        self.shop_visit()
        con, verdict, turns, parts = self.read()
        with visits.snapshot(con):
            found, pending = visit_intent.fresh(con, VISIT, verdict, turns, parts)
        self.assertEqual(found["key"], "shopping")
        config.save_user(shop_cart_paths="/basket")  # the owner's cart is /basket: /cart is no cart page here
        visit_intent.refresh(time.monotonic() + 60)
        self.assertEqual(self.kept(), "browsing")
        visit_intent.keep(pending)
        self.assertEqual(self.kept(), "browsing")

    def test_a_round_that_began_under_older_settings_leaves_one_kept_under_the_newer_alone(self):
        config.save_user(shop_cart_paths="/cart")
        self.shop_visit()
        older = visit_intent._start(shop_pages.parts(config.load_cfg()))
        visit_intent.refresh(time.monotonic() + 60)
        config.save_user(shop_cart_paths="/basket")
        self.assertEqual(self.detail()["intent"]["key"], "browsing")
        newer, start, seen = self.kept_row()[2], visit_intent._start, []

        def began_under_the_older(kinds):  # the round read the settings just before they changed
            seen.append(kinds)
            return older if len(seen) == 1 else start(kinds)

        with mock.patch.object(visit_intent, "_start", side_effect=began_under_the_older):
            visit_intent.refresh(time.monotonic() + 60)
        self.assertEqual(self.kept_row()[2], newer)

    def test_the_session_page_keeps_it_after_its_read_is_over(self):
        self.shop_visit()
        reads, writes = [0], []
        snapshot, locked = visits.snapshot, store.locked

        @contextlib.contextmanager
        def counted(con):
            reads[0] += 1
            try:
                with snapshot(con) as inside:
                    yield inside
            finally:
                reads[0] -= 1

        def seen(work):
            writes.append(reads[0])
            return locked(work)

        with mock.patch.object(visits, "snapshot", counted), mock.patch.object(store, "locked", seen):
            self.detail()
        self.assertEqual((set(writes), self.kept()), ({0}, "shopping"), "every write once no read is open")


class WhenItCannotBeFound(ChangesCase):
    def test_the_session_still_opens_with_the_intent_the_list_shows(self):
        self.shop_visit()
        failing = mock.patch.object(intent, "decide", side_effect=ValueError("an address no rule reads"))
        with failing, FAILED:
            body = self.detail()
        self.assertEqual((body["intent"], body["session"]["intent"]), (None, None), "never found: none")
        kept = self.detail()["intent"]
        self.view(FIRST, 3, T0 + 5 * S, "/checkout")
        with failing, FAILED:
            body = self.detail()
        self.assertEqual((body["intent"], body["session"]["intent"]), (kept, {"key": "shopping", "label": "Shopping"}))

    def test_a_kept_intent_that_cannot_be_read_is_found_again(self):
        self.shop_visit()
        self.con.execute("UPDATE visits SET intent='shopping', intent_detail='{\"reasons\": [', intent_basis=NULL "
                         "WHERE id=?", (VISIT,))
        self.con.commit()
        with FAILED:
            self.assertEqual(self.detail()["intent"]["key"], "shopping")

    def test_the_session_still_opens_when_its_intent_cannot_be_kept(self):
        self.shop_visit()
        with mock.patch.object(visit_intent, "_keep", side_effect=sqlite3.OperationalError("database is locked")), \
                FAILED:
            self.assertEqual(self.detail()["intent"]["key"], "shopping")
        self.assertIsNone(self.kept(), "the next page or round keeps it")

    def test_one_a_page_read_since_is_tried_again_when_the_settings_come_back(self):
        config.save_user(shop_cart_paths="/cart")
        self.shop_visit()
        with mock.patch.object(visit_intent, "facts", side_effect=ValueError("a verdict detail that is no text")), FAILED:
            self.assertEqual(visit_intent.refresh(time.monotonic() + 60), 1)
        config.save_user(shop_cart_paths="/basket")
        self.assertEqual(self.detail()["intent"]["key"], "browsing", "its chunks read well again")
        config.save_user(shop_cart_paths="/cart")
        self.assertEqual(visit_intent.refresh(time.monotonic() + 60), 1)
        self.assertEqual(self.kept(), "shopping")

    def test_a_failure_is_forgotten_once_its_session_is_gone(self):
        self.shop_visit()
        with mock.patch.object(visit_intent, "facts", side_effect=ValueError("a verdict detail that is no text")), FAILED:
            visit_intent.refresh(time.monotonic() + 60)
        self.assertEqual(list(visit_intent._failed), [VISIT])
        self.con.execute("DELETE FROM visits WHERE id=?", (VISIT,))
        self.con.commit()
        visit_intent.refresh(time.monotonic() + 60)
        self.assertEqual(visit_intent._failed, {}, "nothing it remembers makes a later round read more")

    def test_a_session_whose_tabs_cannot_be_read_holds_no_older_one_back(self):
        self.shop_visit()
        self.about_visit()  # the newest
        read = tabs.parts

        def parts(con, ids):
            if OTHER_VISIT in ids:
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "a verdict_detail that is no text")
            return read(con, ids)

        with mock.patch.object(tabs, "parts", side_effect=parts), FAILED:
            self.assertEqual(visit_intent.refresh(time.monotonic() + 60), 2)
        self.assertEqual((self.kept(OTHER_VISIT), self.kept(VISIT)), (None, "shopping"))

    def test_a_session_the_lists_leave_out_is_noted_once_without_one(self):
        self.shop_visit()
        self.con.execute("UPDATE sessions SET origin='other' WHERE id=?", (FIRST,))  # another site's upload after all
        self.con.commit()
        self.assertEqual(visit_intent.refresh(time.monotonic() + 60), 1)
        self.assertEqual(visit_intent.refresh(time.monotonic() + 60), 0, "not read again until it changes")
        self.assertIsNone(self.kept())


class WhatARoundReads(ChangesCase):
    def test_only_the_stale_sessions_through_their_index(self):
        plan = " ".join(row[-1] for row in self.con.execute(f"EXPLAIN QUERY PLAN {visit_intent.STALE}", (10,)))
        self.assertIn("visits_intent", plan)
        self.assertNotIn("TEMP B-TREE", plan, "in the index's order: nothing to sort")
        self.shop_visit()
        self.about_visit()
        visit_intent.refresh(time.monotonic() + 60)
        with mock.patch.object(tabs, "parts", wraps=tabs.parts) as read:
            self.assertEqual(visit_intent.refresh(time.monotonic() + 60), 0)
            self.view(SECOND, 3, T0 + 3605 * S, "/cart")
            self.assertEqual(visit_intent.refresh(time.monotonic() + 60), 1)
        self.assertEqual([call.args[1] for call in read.call_args_list], [[OTHER_VISIT]])

    def test_it_reads_no_more_than_its_batch_however_many_failed(self):
        self.shop_visits(4)
        self.batch_of(2)
        forget = visit_intent._forget

        def changed_after(con, start):  # an upload to each that failed lands once the round forgot what holds none back
            forget(con, start)
            for visit_id in list(visit_intent._failed):
                self.con.execute("INSERT INTO intent_changed(visit_id) VALUES (?)", (visit_id,))  # what triggers do
            self.con.commit()

        failing = mock.patch.object(visit_intent, "facts", side_effect=ValueError("a verdict detail that is no text"))
        with failing as read, FAILED:
            visit_intent.refresh(time.monotonic() + 60)
            visit_intent.refresh(time.monotonic() + 60)
            self.assertEqual(read.call_count, 4, "two each round")
            with mock.patch.object(visit_intent, "_forget", changed_after):
                visit_intent.refresh(time.monotonic() + 60)
            self.assertEqual(read.call_count, 6, "all four changed: two of them this round, the batch")
            config.save_user(shop_cart_paths="/basket")  # new settings: each is tried again
            visit_intent.refresh(time.monotonic() + 60)
        self.assertEqual(read.call_count, 8)

    def test_other_settings_make_them_stale_a_batch_at_a_time(self):
        self.shop_visits(4)
        self.batch_of(2)
        visit_intent.refresh(time.monotonic() + 60)
        visit_intent.refresh(time.monotonic() + 60)
        config.save_user(shop_cart_paths="/basket")
        changes, locked = [], store.locked

        def counted(work):
            def counting(con):
                before = con.total_changes
                try:
                    return work(con)
                finally:
                    changes.append(con.total_changes - before)
            return locked(counting)

        with mock.patch.object(store, "locked", counted):
            visit_intent.refresh(time.monotonic() + 60)
        self.assertLessEqual(max(changes), 2, "the lock uploads wait for is held for a batch at most")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM visits WHERE intent_basis IS NULL").fetchone()[0], 2)

    def test_a_session_deleted_before_it_is_read_takes_no_others_turn(self):
        self.shop_visit()
        self.about_visit()  # the newest
        read = visit_intent._read

        def deleted_first(con, visit_id, kinds):
            if visit_id == OTHER_VISIT:
                self.con.execute("DELETE FROM visits WHERE id=?", (OTHER_VISIT,))
                self.con.commit()
            return read(con, visit_id, kinds)

        with mock.patch.object(visit_intent, "_read", side_effect=deleted_first):
            self.assertEqual(visit_intent.refresh(time.monotonic() - 1), 1, "time is up: one is computed even so")
        self.assertEqual(self.kept(), "shopping")

    def test_the_facts_carry_each_pages_and_actions_tab_and_time_and_the_sessions_length(self):
        self.view(FIRST, 1, T0, "/", [click(T0 + S)])
        self.view(SECOND, 1, T0 + 2 * S, "/cart", [click(T0 + 3 * S)])
        self.view(SECOND, 2, T0 + 4 * S, "/checkout", [click(T0 + 5 * S)])
        self.judged(FIRST, "human", runs=[(T0, T0 + S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 2 * S, T0 + 5 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        con, verdict, _, parts = self.read()
        pages, actions, length = visit_intent.facts(con, parts, verdict)
        self.assertEqual([(page["path"], page["tab"], page["t"]) for page in pages],
                         [("/", 1, 0), ("/cart", 2, 2 * S), ("/checkout", 2, 4 * S)], "t: unrounded, on the same clock")
        self.assertEqual([(action["tab"], action["t"]) for action in actions], [(1, S), (2, 3 * S), (2, 5 * S)])
        self.assertEqual(length, tabs.clock(parts)[1])

    def test_a_tab_resumed_in_another_tab_session_is_still_one_tab(self):
        # the agent clicks in the shop's tab, the person in another; the shop's tab, resumed as a new tab session,
        # opens the cart: the agent's click led there
        self.view(FIRST, 1, T0, "/", [click(T0 + S)])
        self.view(THIRD, 1, T0 + 2 * S, "/about", [click(T0 + 3 * S)])
        self.view(SECOND, 1, T0 + 4 * S, "/cart")
        self.judged(FIRST, "agent", CLAUDE, runs=[(T0, T0 + S, "agent")])
        self.judged(THIRD, "human", runs=[(T0 + 2 * S, T0 + 3 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 4 * S, T0 + 5 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (THIRD, "w2"), (SECOND, "w1")])
        self.assertEqual(self.texts(self.detail())[0], "The agent opened the cart (/cart). Didn't reach checkout.")


if __name__ == "__main__":
    unittest.main()
