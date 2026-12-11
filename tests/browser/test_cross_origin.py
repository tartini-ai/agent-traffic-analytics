"""The subdomain route in a real browser: the website's pages and AgentCake on two origins (cross_origin.mjs).

cross_origin.mjs runs a scratch `agentcake serve` with the subdomain route's settings, behind a stand-in for Caddy, and
has Chromium visit the website (www.example.localhost) and then another site (shop.elsewhere.localhost) whose pages
carry the line the settings API gives; in each visit the front door holds back the answer to cake.js's last batch, as on
a slow machine, and the visit ends once every upload made has its answer. Checked on its report: the line loads cake.js
from public_url, on another origin than the page; every batch is answered 204, the last one too, no upload fails (an
upload of a page already left that the browser never saw answered, never seen to end or seen to fail once the page was
left, counts with AgentCake's answer at the front door: Playwright reports the batches a page sends as it is left
unreliably, and cake.js never reads their answer), none is left parked in sessionStorage, and the console shows no CORS
error; no preflight reaches the front door. The website's visit is kept as the site's and listed; the other site's is
kept too, as another site's, and left out of the session list. At the front door, the truth for every batch that reaches
it, every upload of each batch is answered by AgentCake, with 204, and AgentCake keeps each batch once. Batches are
counted by their key, page view and number (pv:seq), not by upload: a batch cake.js parked goes again when it cannot
know that the first upload arrived (transport.js), so it can reach AgentCake twice, each time answered 204, and
AgentCake keeps one copy (collect_store.py). CaughtWhenBroken checks that this catches a batch never answered and one
answered but never kept, and passes one that reaches AgentCake twice.

Skipped, saying what is missing, without node, playwright-core or a Chromium that starts (see harness.py).
"""
import json
import os
import subprocess
import unittest
from urllib.parse import urlsplit

from . import harness

SCRIPT = os.path.join(harness.HERE, "cross_origin.mjs")
ANSWERED = 204
VISITS = ("site", "other")


def drive(name, *args):
    """cross_origin.mjs run with args, its report in the evidence folder name: the finished run, and the report."""
    lacking = harness.missing()
    if lacking:
        raise unittest.SkipTest("browser tests need " + "; ".join(lacking))
    out = harness.out_dir(name)
    env = dict(os.environ, CAKE_PLAYWRIGHT=harness.playwright_dir())
    done = subprocess.run(["node", SCRIPT, "--out", out, *args], capture_output=True, text=True, encoding="utf-8",
                          timeout=harness.DRIVE_TIMEOUT_S, env=env)
    report = os.path.join(out, "cross-origin.json")
    if not os.path.exists(report):
        raise AssertionError("cross_origin.mjs wrote no report:\n" + done.stdout + done.stderr)
    with open(report, encoding="utf-8") as f:
        return done, json.load(f)


def upload_problems(visit):
    """What in a visit's report breaks "every batch is answered and kept once, and none is left parked": empty when
    nothing does. Counted by batch: a copy of a batch, answered 204 again, is no problem. The front door's record of
    AgentCake's answers is the truth for every batch that reaches it; the browser's own list adds the status it saw,
    since Playwright reports the batches a page sends as it is left unreliably (cross_origin.mjs's answerOf)."""
    browser, door = visit["browser"], visit["front_door"]
    problems = []
    if not browser["uploads"]:
        problems.append("the browser made no upload")
    if (browser["answered"], browser["other_statuses"], browser["failed"]) != (browser["batches"], [], []):
        problems.append(f"the browser: {browser['answered']} of {browser['batches']} batches answered {ANSWERED} "
                        f"({browser['uploads']} uploads), other statuses {browser['other_statuses']}, failed "
                        f"{browser['failed']}; never seen to end: {browser['never_seen_to_end']} (open page view "
                        f"{browser['open_pv']})")
    for key in ("unanswered", "other_answers"):
        if door[key]:
            problems.append(f"at the front door, {key.replace('_', ' ')}: {door[key]}")
    if door["batches"] < browser["batches"]:
        problems.append(f"{door['batches']} batches at the front door, fewer than the browser's {browser['batches']}")
    if visit["agentcake"]["not_kept_once"]:
        problems.append(f"answered {ANSWERED} but not kept once by AgentCake: {visit['agentcake']['not_kept_once']}")
    if browser["parked_at_the_end"]:
        problems.append(f"{browser['parked_at_the_end']} batches left parked")
    if browser["console_cors_errors"]:
        problems.append(f"CORS errors in the console: {browser['console_cors_errors']}")
    return problems


class CrossOrigin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.done, cls.report = drive("cross-origin")
        cls.visits = {visit["name"]: visit for visit in cls.report["visits"]}

    def test_the_run_ends_cleanly_with_both_visits(self):
        self.assertEqual(self.done.returncode, 0, self.done.stdout + self.done.stderr)
        self.assertEqual(sorted(self.visits), sorted(VISITS))

    def test_the_line_loads_cake_js_from_public_url_on_another_origin_than_the_page(self):
        for name, visit in self.visits.items():
            with self.subTest(visit=name):
                script = urlsplit(visit["script_src"])
                self.assertTrue(script.hostname.startswith("cake."), script.hostname)
                self.assertNotEqual(script.netloc, urlsplit(visit["page"]).netloc)
                self.assertIn(visit["script_src"], self.report["line"])

    def test_every_batch_is_answered_and_kept_once_and_none_is_left_parked(self):
        for name, visit in self.visits.items():
            with self.subTest(visit=name):
                self.assertEqual(upload_problems(visit), [])

    def test_no_preflight(self):
        """cake.js sends text/plain without credentials: a simple request, which a browser sends without asking."""
        for name, visit in self.visits.items():
            with self.subTest(visit=name):
                self.assertNotIn("OPTIONS", visit["front_door"]["by_method"])
                self.assertEqual(visit["browser"]["preflights"], 0)
                self.assertEqual(visit["front_door"]["not_forwarded"], 0)

    def test_the_websites_visit_is_listed_and_another_sites_is_kept_but_left_out(self):
        site, other = self.visits["site"]["agentcake"], self.visits["other"]["agentcake"]
        self.assertEqual((site["session_kept"], site["origin"], site["in_the_session_list"]), (True, "site", True))
        self.assertEqual((other["session_kept"], other["origin"], other["in_the_session_list"]), (True, "other", False))


class CaughtWhenBroken(unittest.TestCase):
    """The check of every batch catches what it guards and counts a copy as the batch it is. In a run whose front door
    (cross_origin.mjs --mutate: the website's visit only) swallows the first batch a page sends as it is left, neither
    passing it on nor answering it, passes another batch on to AgentCake a second time, as a copy of its own, and
    answers a third 204 itself without passing it on, it finds the first unanswered and the third not kept, and takes
    the second, answered twice, 204 each time, and kept once, as a batch like any other. The browser's own list would
    miss all three: Playwright mostly does not report the first at all, the browser sent the second once, and the third
    had its 204. The same visit can bring a copy cake.js sent itself (as CrossOrigin's can), so the copies counted are
    the door's one or more."""

    @classmethod
    def setUpClass(cls):
        cls.done, cls.report = drive("cross-origin-mutated", "--mutate")

    def test_a_batch_never_answered_or_never_kept_fails_the_check_and_one_sent_twice_does_not(self):
        self.assertEqual(self.done.returncode, 0, self.done.stdout + self.done.stderr)
        mutated = self.report["mutated"]
        swallowed, twice, unkept = mutated["swallowed"], mutated["answered_twice"], mutated["answered_by_the_door"]
        self.assertTrue(swallowed and twice and unkept, mutated)
        [visit] = self.report["visits"]
        door, not_kept = visit["front_door"], visit["agentcake"]["not_kept_once"]
        self.assertEqual(door["unanswered"], [swallowed])
        self.assertIn(twice, door["answered_more_than_once"])
        self.assertGreaterEqual(door["copies_of_a_batch_already_sent"], 1)
        self.assertEqual(door["other_answers"], [], "AgentCake answers the copy 204 too")
        self.assertEqual(not_kept, [{"id": unkept, "rows": 0}], "the copy is kept once")
        problems = upload_problems(visit)
        self.assertIn(f"at the front door, unanswered: {[swallowed]}", problems)
        self.assertIn(f"answered {ANSWERED} but not kept once by AgentCake: {not_kept}", problems)
        # a copy is no problem: none names it (the lists in the problems quote each id, so ab12:1 is not ab12:12)
        self.assertFalse([problem for problem in problems if repr(twice) in problem], problems)


if __name__ == "__main__":
    unittest.main()
