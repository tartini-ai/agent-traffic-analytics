"""What a verdict's layers say agrees with what decided it (agentcake/detect/verdict.py _layers and confidence.py).

    python3 -I -m unittest discover -s tests -p test_verdict_layers.py -v      (from the AgentCake folder)

A soft trace counts only with company (verdict_soft.py: another trace, or agent behaviour); a name does not back it.
When a name alone makes the session an agent's, a lone soft trace beside it stays a soft trace alone: the environment
layer is unsure and leans nowhere (detect/confidence.py), not as a counted trace (env_counted).
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from verdict_cases import AGENT_RUN, ANTIGRAVITY, MANUS, behavior, evidence, hit  # noqa: E402
import cake_home  # noqa: E402
from agentcake.detect import env_signals, keydirectory, markers, touch_device, verdict, webbotauth  # noqa: E402

LEAK = "env.auto.cdp-runtime-leak"  # soft: a person with DevTools open has it too


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class SoftTraceBesideAName(unittest.TestCase):
    def test_a_name_does_not_make_a_lone_soft_trace_counted(self):
        alone = verdict.decide(evidence(mode="local", uas=MANUS, hits=[hit(LEAK)]))
        self.assertEqual((alone["class"], alone["name"]), ("agent", "manus"))
        environment = alone["layers"]["environment"]
        self.assertEqual((environment["state"], environment["leans"], environment["percent"]), ("unsure", None, None))
        self.assertEqual(alone["percent"], 90)  # the name alone, self-reported: the soft trace adds nothing

    def test_with_agent_behaviour_it_counts(self):
        backed = verdict.decide(evidence(mode="local", uas=MANUS, hits=[hit(LEAK)],
                                         behavior_result=behavior("agent", AGENT_RUN)))
        self.assertEqual(backed["layers"]["environment"]["state"], "agent")


class SecondRound(unittest.TestCase):
    """Values of another shape and a neutral name, from the review's second round."""

    def test_a_signer_url_whose_port_is_no_port_names_no_signer(self):
        settings = webbotauth.load_settings()
        self.assertIsNone(keydirectory.signer_identifier("https://muse.ai:" + "9" * 5000, settings))
        self.assertIsNone(keydirectory.signer_identifier("https://muse.ai:65536", settings))
        self.assertEqual(keydirectory.signer_identifier("https://muse.ai:443", settings), "muse.ai")

    def test_a_global_scan_finds_names_only(self):
        auto = {"t": 1, "ty": "auto", "globalsAtLoad": {"exposed_installed": [None, 7], "playwright_globals": ["__pw"]}}
        signals = env_signals.from_cake([{"v": 1, "s": "s", "pv": "p", "seq": 0, "t": 1, "x": [auto]}])
        found = signals["pages"][0]["auto"]["globals"]
        self.assertEqual((found["exposed_installed"], found["playwright_globals"]), ([], ["__pw"]))

    def test_a_marks_state_of_true_is_no_one(self):
        """The format's marks say 1 or 0 (Python takes JSON's true for 1): true lights no indicator."""
        records = [{"t": 10, "ty": "markers", "why": "start", "list": "1", "every_ms": 250},
                   {"t": 20, "ty": "marker", "m": "claude-chrome.working", "on": True}]
        self.assertEqual(markers.page_marks(records, until=100)["spans"], [])
        self.assertEqual(len(markers.page_marks([records[0], dict(records[1], on=1)], until=100)["spans"]), 1)

    def test_a_key_of_a_type_that_is_no_text_leaves_the_others_in_the_directory(self):
        good = {"kty": "OKP", "crv": "Ed25519", "x": "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"}
        directory = keydirectory.KeyDirectory({"a.example": [{"kty": []}, good]}, webbotauth.load_settings())
        self.assertIsNotNone(directory)

    def test_a_request_target_no_url_reader_can_read_is_unrebuildable(self):
        from agentcake.detect import httpsig
        with self.assertRaises(httpsig.ComponentError):
            httpsig._split_target("https://[::1/path")

    def test_the_uploads_are_compared_with_the_pages_rule_0_keeps(self):
        env = {"t": 2, "ty": "env", "env": {"userAgent": "UA-1"}}
        batches = [{"v": 1, "s": "s", "pv": "a", "seq": 0, "t": 1, "x": [{"t": 1, "ty": "page", "n": 1}]},
                   {"v": 1, "s": "s", "pv": "b", "seq": 0, "t": 2, "x": [{"t": 2, "ty": "page", "n": 2}, env]}]
        uploads = [{"headers": {"user-agent": ["UA-1"], "sec-fetch-mode": ["cors"]}}]
        signals = env_signals.from_cake(batches, uploads, left_out={"b"})
        self.assertIsNone((signals.get("collect") or {}).get("ua_as_page"))

    def test_a_mobile_hint_that_is_not_true_is_no_phone(self):
        page = {"env": {"uaData": {"mobile": "false"}, "anyPointer": ["fine"]}}
        self.assertFalse(touch_device.claimed([page]))
        self.assertTrue(touch_device.claimed([{"env": {"uaData": {"mobile": True}, "anyPointer": ["fine"]}}]))

    def test_a_browsers_own_name_beside_a_tool_takes_no_confidence_from_the_tool(self):
        # one of the uploads came with the page's own User-Agent: the uploads' claims count (the owner's O15 (b))
        uas = {"page": [ANTIGRAVITY], "collector": [ANTIGRAVITY, "curl/8.0"], "server": []}
        found = verdict.decide(evidence(mode="local", uas=uas))
        self.assertEqual(found["class"], "agent")
        self.assertNotEqual(found["confidence"], "unsure")



class SixthRound(unittest.TestCase):
    """From the review's sixth round."""

    def test_the_evaluation_reads_no_name_from_a_server_half_rule_0_does_not_use(self):
        """A page request a browser made to prefetch says nothing of the visitor: the server leaves its User-Agent
        out (rule 0), and the evaluation now does too."""
        from agentcake.evaluation import evidence as evaluation_evidence
        page = {"env": {"userAgent": "Mozilla/5.0 Chrome/157.0.0.0"},
                "nav": {"headers": {"sec-purpose": "prefetch", "user-agent": "Manus-User/1.0"}}}
        built = evaluation_evidence.from_signals({"pages": [page]})
        self.assertNotIn("Manus-User/1.0", built["user_agents"].get("server") or [])

    def test_the_evaluation_reads_no_server_half_of_a_page_that_reports_a_prefetch_delivered_it(self):
        """A page that reports that a prefetch delivered it, its request saying no Sec-Purpose (deleted on the way):
        as the stored sessions' judge does (agentcake/evidence.py's in_advance), the evaluation's uses none of its
        server half. The same page without that report keeps it."""
        from agentcake.evaluation import evidence as evaluation_evidence
        page = {"env": {"userAgent": "Mozilla/5.0 Chrome/157.0.0.0"},
                "nav": {"headers": {"user-agent": "Manus-User/1.0"}}}
        reported = dict(page, auto={"docInterception": {"deliveryType": "navigational-prefetch"}})
        built = evaluation_evidence.from_signals({"pages": [reported]})
        self.assertEqual(built["pages"][0].get("in_advance"), "prefetch")
        self.assertNotIn("Manus-User/1.0", built["user_agents"].get("server") or [])
        self.assertIn("Manus-User/1.0", evaluation_evidence.from_signals({"pages": [page]})["user_agents"]["server"])

    def test_the_evaluation_reads_a_pages_reports_as_the_stored_judge_does_and_each_half_on_its_own(self):
        """Codex review, round 6, items 9, 11 and 13: a page's merged reports (env_signals._auto) that say a prefetch
        delivered it, or disagree, leave its server half out, its User-Agent and the server signature with it. Judged
        without the page half, which holds those reports, the server half counts as it does alone; and with neither
        half, no page reason is given."""
        from agentcake.detect import interception
        from agentcake.evaluation import evidence as evaluation_evidence
        for reports, said in (([{"deliveryType": "navigational-prefetch"}], "prefetch"),
                              ([{"deliveryType": "navigational-prefetch"}, {"deliveryType": ""}], "unsure")):
            page = {"env": {"userAgent": "Mozilla/5.0 Chrome/157.0.0.0"}, "auto": interception.settled(reports),
                    "nav": {"headers": {"user-agent": "Manus-User/1.0"}}}
            built = evaluation_evidence.from_signals({"pages": [page]}, signatures={"server": {"claim": "seen"}})
            alone = evaluation_evidence.keep(built, halves=["server"])
            uploads = evaluation_evidence.keep(built, halves=["collector"])
            with self.subTest(said=said):
                self.assertEqual(built["pages"][0].get("in_advance"), said)
                self.assertNotIn("Manus-User/1.0", built["user_agents"].get("server") or [])
                self.assertNotIn("server", built["signatures"])
                self.assertNotIn("in_advance", alone["pages"][0])
                self.assertIn("Manus-User/1.0", alone["user_agents"]["server"])
                self.assertIn("server", alone["signatures"])
                self.assertFalse([r for r in verdict.decide(uploads)["reasons"] if r["id"].startswith("exclude.")])


if __name__ == "__main__":
    unittest.main()
