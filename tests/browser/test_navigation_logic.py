"""cake.js SPA navigation: agentcake/static/src/navigation.js with its real session, transport and startup parts
(session.js, transport.js, cake_main.js), run in Node (tests/browser/navigation_logic.mjs, every other part a
stand-in, with mocked location, fetch, setTimeout and clock).

Silent SPA route changes (pathname changes without a subsequent C.push()) are caught on C.flush('timer') and
C.flush('exit') so the path record arrives in the same batch and resets timer backoff; query-string-only changes emit
no path record. Raw input records pass their event timestamp so path.t never inverts after click.t across layout
reflow, while stale, future, backwards or non-numeric timestamps fall back to C.now(), and rrweb events never step
path.t backwards. C.flush('session') skips navigation.check() to avoid re-entrancy into session rotation, and
C.flush('exit') checks navigation before rescuing in-flight async gzip batches as plain keepalive.

Skipped without node.
"""
import json
import os
import shutil
import subprocess
import unittest

from . import harness

DRIVER = os.path.join(harness.HERE, "navigation_logic.mjs")


def path_records(batch):
    return [r for r in batch["x"] if r["ty"] == "path"]


class NavigationLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise unittest.SkipTest("needs node")
        out = subprocess.run(["node", DRIVER], check=True, capture_output=True, text=True, encoding="utf-8",
                             timeout=60).stdout
        payload = json.loads(out)
        cls.T0 = payload["T0"]
        cls.gzip_query = payload["gzipQuery"]
        cls.cases = payload["cases"]

    def test_silent_spa_route_change_is_flushed_by_timer_and_returns_true(self):
        case = self.cases["silent_flush"]
        self.assertEqual(case["faults"], [])
        self.assertTrue(case["flushed"], "flush('timer') must return true so timer backoff resets")
        self.assertFalse(case["second"], "second flush with no route change must return false")
        self.assertEqual(len(case["batches"]), 1)
        batch = case["batches"][0]
        self.assertTrue(batch["u"].endswith("/pricing"), batch["u"])
        self.assertEqual(path_records(batch), [{"t": self.T0 + 5000, "ty": "path", "p": "/pricing"}])

    def test_query_string_only_change_on_flush_emits_no_path_record(self):
        case = self.cases["query_only"]
        self.assertEqual(case["faults"], [])
        self.assertFalse(case["flushed"])
        self.assertEqual(len(case["batches"]), 1)
        self.assertEqual(case["batches"][0]["u"], "https://shop.example/pricing?tab=2")
        self.assertEqual(path_records(case["batches"][0]), [])
        self.assertEqual([r["ty"] for r in case["batches"][0]["r"]], ["click"])

    def test_raw_input_timestamp_inversion_is_prevented(self):
        case = self.cases["raw_timestamp_order"]
        self.assertEqual(case["faults"], [])
        self.assertEqual(len(case["batches"]), 1)
        batch = case["batches"][0]
        paths = path_records(batch)
        clicks = [r for r in batch["r"] if r["ty"] == "click"]
        self.assertEqual(len(paths), 1)
        self.assertEqual(len(clicks), 1)
        self.assertEqual(paths[0]["p"], "/checkout")
        self.assertEqual(paths[0]["t"], case["clickT"])
        self.assertLessEqual(paths[0]["t"], clicks[0]["t"])

    def test_stale_future_backwards_and_nan_raw_timestamps_fall_back_to_now(self):
        case = self.cases["bogus_raw_timestamp"]
        self.assertEqual(case["faults"], [])
        self.assertEqual(len(case["batches"]), 4)
        got = [(path_records(b)[0]["p"], path_records(b)[0]["t"]) for b in case["batches"]]
        expected_paths = ["/stale", "/future", "/backwards", "/nan"]
        self.assertEqual(got, list(zip(expected_paths, case["expected"])))

    def test_rrweb_event_does_not_step_path_timestamp_backwards(self):
        case = self.cases["rrweb_timestamp"]
        self.assertEqual(case["faults"], [])
        self.assertEqual(len(case["batches"]), 1)
        batch = case["batches"][0]
        paths = path_records(batch)
        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0]["p"], "/app")
        self.assertEqual(paths[0]["t"], case["nowAtMutation"])
        self.assertGreater(paths[0]["t"], case["linkClickT"])

    def test_reentrancy_guard_during_session_restart_and_session_flush(self):
        case = self.cases["reset_reentrancy"]

        active = case["active"]
        self.assertEqual(active["faults"], [])
        self.assertEqual(active["snapshots"], 1)
        self.assertEqual(len(active["duringRestart"]), 1)
        old_batch = active["duringRestart"][0]
        self.assertEqual(old_batch["s"], active["initialSession"])
        self.assertEqual(old_batch["why"], "session")
        self.assertEqual(old_batch["u"], "https://shop.example/", "old session batch must not carry /logged-out")
        self.assertEqual(path_records(old_batch), [], "old session must not receive /logged-out path")
        self.assertEqual(len(active["afterRestart"]), 1)
        new_batch = active["afterRestart"][0]
        self.assertNotEqual(new_batch["s"], active["initialSession"])
        self.assertEqual(new_batch["vid"], "vid2")
        self.assertEqual(new_batch["u"], "https://shop.example/logged-out")
        self.assertEqual([r["why"] for r in new_batch["x"] if r["ty"] == "session"], ["reset"])
        self.assertEqual([r["p"] for r in path_records(new_batch)], ["/logged-out"])

        idle = case["idle"]
        self.assertIsNone(idle["threw"])
        self.assertEqual(idle["faults"], [])
        self.assertEqual(idle["snapshots"], 1, "idle restart must not double-rotate")
        self.assertEqual(len(idle["duringRestart"]), 1)
        self.assertEqual(idle["duringRestart"][0]["s"], idle["initialSession"])
        self.assertEqual(
            idle["duringRestart"][0]["u"],
            "https://shop.example/",
            "idle old session batch must not carry /logged-out",
        )
        self.assertEqual(path_records(idle["duringRestart"][0]), [])
        self.assertEqual(len(idle["afterRestart"]), 1)
        idle_new = idle["afterRestart"][0]
        self.assertNotEqual(idle_new["s"], idle["initialSession"])
        self.assertEqual(idle_new["u"], "https://shop.example/logged-out")
        self.assertEqual([r["why"] for r in idle_new["x"] if r["ty"] == "session"], ["reset"])
        self.assertEqual([r["p"] for r in path_records(idle_new)], ["/logged-out"])

        direct = case["direct"]
        self.assertFalse(direct["sessionFlushed"])
        self.assertEqual(direct["sentOnSessionFlush"], 0)
        self.assertTrue(direct["timerFlushed"])
        self.assertEqual(len(direct["batches"]), 1)
        self.assertEqual([r["p"] for r in path_records(direct["batches"][0])], ["/after-direct"])

    def test_silent_route_change_after_idle_timeout_before_exit_flush(self):
        case = self.cases["idle_exit"]
        exit_t = case["exitT"]

        basic = case["basic"]
        self.assertIsNone(basic["threw"])
        self.assertEqual(basic["faults"], [])
        self.assertTrue(basic["flushed"])
        self.assertEqual(basic["snapshots"], 1)
        self.assertEqual(len(basic["sent"]), 2)
        old_sent, new_sent = basic["sent"]
        self.assertEqual(old_sent["batch"]["s"], basic["initialSession"])
        self.assertEqual(old_sent["batch"]["why"], "session")
        self.assertEqual(
            old_sent["batch"]["u"],
            "https://shop.example/",
            "old session final batch must keep previous route URL, not /after-idle",
        )
        self.assertEqual(path_records(old_sent["batch"]), [])
        self.assertEqual([r["ty"] for r in old_sent["batch"]["r"]], ["click"])
        self.assertNotEqual(new_sent["batch"]["s"], basic["initialSession"])
        self.assertNotEqual(new_sent["batch"]["bs"], basic["initialBrowserSession"])
        self.assertEqual(new_sent["batch"]["why"], "exit")
        self.assertTrue(new_sent["keepalive"])
        self.assertTrue(new_sent["batch"]["u"].endswith("/after-idle"), new_sent["batch"]["u"])
        self.assertEqual([r["why"] for r in new_sent["batch"]["x"] if r["ty"] == "session"], ["idle"])
        self.assertEqual(path_records(new_sent["batch"]), [{"t": exit_t, "ty": "path", "p": "/after-idle"}])

        gzip = case["gzip"]
        self.assertIsNone(gzip["threw"])
        self.assertEqual(gzip["faults"], [])
        self.assertTrue(gzip["flushed"])
        self.assertEqual(gzip["immediateCount"], 2, "old-session async gzip must be rescued synchronously on exit")
        self.assertEqual(gzip["afterAsyncCount"], 2, "rescued gzip must not double-send once compression settles")
        rescued, exited = gzip["immediate"]
        self.assertEqual(rescued["batch"]["s"], gzip["initialSession"])
        self.assertEqual(rescued["batch"]["u"], "https://shop.example/")
        self.assertTrue(rescued["keepalive"])
        self.assertFalse(rescued["url"].endswith(self.gzip_query))
        self.assertNotEqual(exited["batch"]["s"], gzip["initialSession"])
        self.assertEqual(exited["batch"]["why"], "exit")
        self.assertTrue(exited["keepalive"])
        self.assertEqual(exited["batch"]["u"], "https://shop.example/after-idle")
        self.assertEqual(path_records(exited["batch"]), [{"t": exit_t, "ty": "path", "p": "/after-idle"}])

    def test_raw_timestamps_at_or_before_previous_route_input_do_not_steal_events(self):
        case = self.cases["previous_route_raw_guard"]
        nav_click_t = case["navClickT"]

        for name in ("equal", "earlier"):
            sub = case[name]
            self.assertEqual(sub["faults"], [], name)
            self.assertEqual(len(sub["batches"]), 1, name)
            paths = path_records(sub["batches"][0])
            self.assertEqual(len(paths), 1, name)
            self.assertEqual(paths[0]["p"], "/pricing", name)
            self.assertEqual(paths[0]["t"], sub["expectedT"], name)
            self.assertGreater(paths[0]["t"], nav_click_t, name)

        later = case["later"]
        self.assertEqual(later["faults"], [])
        self.assertEqual(len(later["batches"]), 1)
        paths = path_records(later["batches"][0])
        self.assertEqual(
            [(r["p"], r["t"]) for r in paths],
            [("/pricing", later["buyClickT"]), ("/checkout", later["chainedNow"])],
        )
        self.assertGreater(paths[0]["t"], nav_click_t)
        self.assertGreater(paths[1]["t"], later["buyClickT"])

    def test_a_route_seen_in_the_tick_of_the_click_that_started_it_comes_after_the_click(self):
        case = self.cases["same_tick"]
        self.assertEqual(case["faults"], [])
        self.assertEqual(len(case["batches"]), 1)
        batch = case["batches"][0]
        paths = path_records(batch)
        clicks = [r for r in batch["r"] if r["ty"] == "click"]
        self.assertEqual([r["t"] for r in clicks], [case["clickT"]])
        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0]["p"], "/app")
        self.assertGreater(paths[0]["t"], case["clickT"])  # the server puts an action at a route's time on that route
        # one clock step (an epoch-ms float holds 0.1 ms to about 0.0002 ms)
        self.assertAlmostEqual(paths[0]["t"] - case["clickT"], case["step"], places=3)
        # a batch made in that tick carries the new address: it is never timed before its path record
        self.assertGreaterEqual(batch["t"], paths[0]["t"])

    def test_two_routes_seen_in_the_tick_of_one_click_keep_their_order(self):
        case = self.cases["two_routes_same_tick"]
        self.assertEqual(case["faults"], [])
        batch = case["batches"][0]
        paths = [(r["p"], r["t"]) for r in path_records(batch)]
        self.assertEqual([p for p, _ in paths], ["/b", "/c"])
        self.assertGreater(paths[0][1], case["clickT"])
        self.assertGreaterEqual(paths[1][1], paths[0][1])
        self.assertGreaterEqual(batch["t"], paths[1][1])

    def test_a_record_not_kept_leaves_the_session_batch_address_of_the_last_kept_one(self):
        case = self.cases["dropped_record_url"]
        self.assertEqual(case["faults"], [])
        self.assertEqual(len(case["batches"]), 1)
        batch = case["batches"][0]
        self.assertEqual([r["ty"] for r in batch["r"]], ["click"])
        self.assertEqual(batch["e"], [])
        self.assertEqual(batch["u"], "https://shop.example/search?q=one")


if __name__ == "__main__":
    unittest.main()
