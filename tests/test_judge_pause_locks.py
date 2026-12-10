"""A loop's judgement paused for a page holds what it held (agentcake/judge_pause.py): store.LOCK, any lock taken
in Python code, a module it imports, its read transaction. A page or an upload that waits for one of them has it:
store.LOCK after the judgement, which goes on for it at once; a Python lock or a module once its pauses have lasted
judge_pause_max_ms; the database at once.

    python3 -I -m unittest discover -s tests -p test_judge_pause_locks.py -v      (from the AgentCake folder)
"""
import importlib
import os
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from judge_pause_harness import MONITORING, NOW, PAUSE_MS, SESSIONS, T0, S, PausingBase, batch  # noqa: E402
from test_store_turns import TIMEOUT_S, started, until  # noqa: E402
from agentcake import store  # noqa: E402


@unittest.skipUnless(MONITORING, "sys.monitoring: Python 3.12 and newer")
class PausedJudgementHoldsWhatAPageNeeds(PausingBase):
    def test_a_page_that_waits_for_the_lock_the_paused_judgement_holds_has_it_after_the_judgement(self):
        j = self.judgement
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        took = threading.Event()

        def page():
            with store.serving():
                self.assertTrue(j.paused.wait(TIMEOUT_S))
                j.go.set()
                store.locked(lambda con: con.execute("SELECT 1"))  # the page fills in (web.fill), say
                took.set()
        started(page)
        self.assertTrue(until(took.is_set), "the judgement goes on for the page waiting for the lock")
        thread.join(TIMEOUT_S)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.judged_ms(SESSIONS[0]), NOW)

    def test_an_upload_waiting_for_the_lock_has_it_after_the_paused_judgement(self):
        j = self.judgement
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        stored = threading.Event()
        with store.serving():
            self.assertTrue(j.paused.wait(TIMEOUT_S))
            j.go.set()

            def upload():
                self.post(batch(SESSIONS[2], T0 + 2 * S), T0 + 2 * S)
                stored.set()
            started(upload)
            self.assertTrue(until(stored.is_set), "stored while the page is still answered")
            self.assertTrue(until(j.done.is_set), "after the judgement, which went on for it")
        thread.join(TIMEOUT_S)

    def test_a_page_needing_a_python_lock_the_paused_judgement_holds_has_it_after_the_longest_pause(self):
        self.pause_max_ms(PAUSE_MS)
        j = self.judgement
        held = threading.Lock()  # a module's import lock, a handler's lock: any lock taken in Python code
        inside = j.inside

        def holding():
            with held:
                inside()
        self.enterContext(mock.patch.object(j, "inside", holding))
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        took = threading.Event()

        def page():
            with store.serving():
                self.assertTrue(j.paused.wait(TIMEOUT_S))
                j.go.set()
                if held.acquire(timeout=TIMEOUT_S):
                    held.release()
                    took.set()
        started(page)
        self.assertTrue(until(took.is_set), "no deadlock: the pause ends")
        self.assertTrue(until(lambda: j.pauses))
        self.assertGreaterEqual(j.pauses[0], PAUSE_MS / 1000, "after the longest pause")
        thread.join(TIMEOUT_S)
        self.assertTrue(j.done.is_set())

    def test_a_page_that_imports_a_module_the_paused_judgement_imports_has_it_after_the_longest_pause(self):
        self.pause_max_ms(PAUSE_MS)
        j = self.judgement
        folder = self.enterContext(tempfile.TemporaryDirectory())
        name = "judge_pause_probe_" + os.path.basename(folder).replace("-", "_").lower()
        with open(os.path.join(folder, name + ".py"), "w", encoding="utf-8") as module:
            module.write("from judge_pause_inside import inside\ninside()\n")  # the import holds its module's lock
        self.enterContext(mock.patch.object(sys, "path", [folder] + sys.path))
        sys.modules["judge_pause_inside"] = types.SimpleNamespace(inside=j.inside)
        self.addCleanup(sys.modules.pop, "judge_pause_inside", None)
        self.addCleanup(sys.modules.pop, name, None)
        self.enterContext(mock.patch.object(j, "inside", lambda: importlib.import_module(name)))
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        imported = threading.Event()

        def page():
            with store.serving():
                self.assertTrue(j.paused.wait(TIMEOUT_S))
                j.go.set()
                importlib.import_module(name)  # waits for the judging thread's import of it
                imported.set()
        started(page)
        self.assertTrue(until(imported.is_set), "no deadlock: the pause ends")
        self.assertTrue(j.resumed.is_set())
        thread.join(TIMEOUT_S)
        self.assertTrue(j.done.is_set())

    def test_a_page_reads_the_database_while_the_paused_judgement_reads_it_in_its_transaction(self):
        j = self.judgement
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        with store.serving():
            self.assertTrue(j.paused.wait(TIMEOUT_S))
            con = store.db()
            try:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 2)
            finally:
                con.close()
            self.assertFalse(j.resumed.is_set())
        j.go.set()
        thread.join(TIMEOUT_S)
        self.assertTrue(j.done.is_set())


if __name__ == "__main__":
    unittest.main()
