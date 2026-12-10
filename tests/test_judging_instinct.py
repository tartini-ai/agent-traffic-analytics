"""Instinct's cloud computer (agentcake/data/env_rules.json): a page opened by a program that gave it a referrer, and
the machine the page reports.

    python3 -I -m unittest discover -s tests -p test_judging_instinct.py -v      (from the repository root)

A page request that a person's browser makes on its own (an address typed, a bookmark, history) says Sec-Fetch-Site
none and carries no referrer; a click from another site says cross-site and carries it; a reload, back, forward and a
restored tab keep what the first request said; a page a search engine prefetched says none and has its referrer, but
says Sec-Purpose and reports the navigational-prefetch delivery type (Chrome for Testing 1228, 2026-11-30). A program that opens a page and
gives it a referrer (the DevTools protocol's Page.navigate with a referrer, Playwright's goto with referer) makes the
one request that says none and has a referrer: Instinct's two tabs on a test shop did, the first page of each saying
it came from a search engine. env.auto.referrer-on-direct-open reads that from the page's server half and its
environment record, in a Chromium on a computer without a touch screen only. Paths a person may take there are
untested (a browser's side panel, an app that embeds Chromium), so the trace is soft: it says an agent is here only
with another trace or with agent behaviour, and alone, beside human-looking actions, it leaves a Human. Where it counts,
actions the model scores as a person's outweigh it (verdict.py rule 9): a Human again, the trace still listed.

The machine (Linux, Google Chrome 139+, SwiftShader's Subzero renderer, 1920 x 1080 with 1048 px available, 4 cores,
8 GB) is AgentCake's only record of Instinct's computer, one session: env.cloud.instinct-computer only names an agent
the other layers found (weak, name-only), so a person on such a machine stays what the other layers make them.
The records below have the recorded session's shape and values (a browser's, no visitor's data).
"""
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from test_api_session_agree import near_even  # noqa: E402
from test_judging import SID, T0, JudgingCase, clicks, visit_batch  # noqa: E402
from verdict_cases import AGENT_RUN, behavior, evidence, hit, run  # noqa: E402
import cake_home  # noqa: E402
from agentcake import edge_secret, edge_token, judging  # noqa: E402
from agentcake.detect import model, verdict, verdict_text  # noqa: E402

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36"
BRANDS = (("Not:A-Brand", "8"), ("Chromium", "156"), ("Google Chrome", "156"))
GPU = "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)"
SCREEN = {"w": 1920, "h": 1080, "aw": 1920, "ah": 1048, "cd": 24}
MACHINE = (4, 8)  # processor cores, memory in GB
DIRECT = {"s": "none", "m": "navigate", "d": "document", "u": "?1"}  # an address the browser opened itself
REFERRER_RULE, MACHINE_RULE = "env.auto.referrer-on-direct-open", "env.cloud.instinct-computer"
SEARCH = "search.example"


def instinct_env(referrer=SEARCH, brands=BRANDS, screen=SCREEN, machine=MACHINE, mobile=False, touch_points=0):
    """The page's environment record as Instinct's browser reported it (referrer: the referring domain)."""
    return {"userAgent": UA, "platform": "Linux x86_64", "vendor": "Google Inc.", "languages": ["en-US", "en"],
            "screen": dict(screen), "webgl": {"vendor": "Google Inc. (Google)", "renderer": GPU},
            "hardwareConcurrency": machine[0], "deviceMemory": machine[1], "referringDomain": referrer,
            "maxTouchPoints": touch_points,
            "hasFocus": True, "visibilityState": "visible",
            "uaData": None if brands is None else {"brands": [{"brand": b, "version": v} for b, v in brands],
                                                   "platform": "Linux", "mobile": mobile}}


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class InstinctsPages(JudgingCase):
    def token(self, sf, purpose=None):
        if not edge_secret.srv_secret():
            edge_secret.create_secret()
        return edge_token.sign_payload(edge_secret.srv_secret(), {"v": 1, "id": f"tok-{T0}", "t": T0, "p": "/shop",
                                                                  "sf": sf, "sp": purpose, "ua": UA})

    def judged(self, env, sf=DIRECT, n_clicks=8, purpose=None, delivery=""):
        body = visit_batch(0, T0, clicks(n_clicks, T0), ua=UA)
        body["x"] += [{"t": T0 + 3, "ty": "env", "env": env},
                      {"t": T0 + 4, "ty": "auto", "docInterception": {"deliveryType": delivery}}]
        if sf is not None:
            body["st"] = self.token(sf, purpose)
        self.post(body, T0)
        judging.on_open(SID, T0 + 1000)
        verdict_class, name, reasons = self.row("verdict_class", "agent_name", "reasons")
        return verdict_class, name, {reason["id"] for reason in json.loads(reasons)}

    def test_a_page_a_program_opened_on_instincts_machine_is_an_agent_named_instinct(self):
        """Instinct's first tab: pages opened, no action taken. The trace backs the cloud machine's soft rule."""
        verdict_class, name, ids = self.judged(instinct_env(), n_clicks=0)
        self.assertLessEqual({REFERRER_RULE, MACHINE_RULE}, ids)
        self.assertEqual((verdict_class, name), ("agent", "instinct"))

    def test_with_clicks_scored_near_even_it_is_human_and_agent_named_instinct(self):
        """A soft trace says an agent is here but does not overrule the behaviour: a long human-looking run stays."""
        with mock.patch.object(model, "judge_session", return_value=near_even(T0)):
            verdict_class, name, ids = self.judged(instinct_env())
        self.assertIn(REFERRER_RULE, ids)
        self.assertEqual((verdict_class, name), ("mixed", "instinct"))

    def test_with_clicks_the_model_scores_as_a_persons_it_is_a_human(self):
        """They outweigh the trace and the machine (an agent's chance under 50%: verdict.py rule 9), which stay listed."""
        verdict_class, name, ids = self.judged(instinct_env())
        self.assertLessEqual({REFERRER_RULE, MACHINE_RULE, "behavior.outweighs"}, ids)
        self.assertEqual((verdict_class, name), ("human", None))

    def test_the_machine_names_with_the_product_rule_method_not_an_extensions(self):
        self.judged(instinct_env(), n_clicks=0)
        detail = json.loads(self.row("verdict_detail")[0])
        self.assertEqual((detail["name_method"], detail["name_certainty"]), ("product-rule", "likely"))

    def test_the_name_puts_it_in_the_ai_row_as_a_cloud_browser(self):
        """The program's trace alone would say Automated browser; the name says what the agent is: a cloud agent,
        AI in a real browser, shown as Instinct · Cloud browser. A wrong name on the same machine image would still be
        a cloud browser."""
        self.judged(instinct_env(), n_clicks=0)
        agent_row = self.row("agent_row")[0]
        detail = json.loads(self.row("verdict_detail")[0])
        self.assertEqual((agent_row, detail["form"]), ("ai", "cloud_browser"))
        self.assertEqual(verdict_text.agent_label(detail), "Instinct · Cloud browser")

    def test_an_address_typed_or_a_bookmark_has_no_referrer(self):
        verdict_class, name, ids = self.judged(instinct_env(referrer=""))
        self.assertNotIn(REFERRER_RULE, ids)

    def test_a_click_from_another_site_reload_or_back_say_cross_site(self):
        crossed = dict(DIRECT, s="cross-site")
        _, _, ids = self.judged(instinct_env(), sf=crossed)
        self.assertNotIn(REFERRER_RULE, ids)

    def test_a_page_a_search_engine_prefetched_is_left_out(self):
        """Chrome for Testing 1228: a page a search page prefetched with speculation rules says none and keeps the
        search page as its referrer, but its request says Sec-Purpose: prefetch and the page the navigational-prefetch
        delivery type. Either one leaves the page out."""
        for purpose, delivery in (("prefetch", "navigational-prefetch"), ("prefetch", ""), (None, "navigational-prefetch"),
                                  ("prefetch;anonymous-client-ip", "")):
            with self.subTest(purpose=purpose, delivery=delivery):
                self.setUp()
                _, _, ids = self.judged(instinct_env(), purpose=purpose, delivery=delivery)
                self.assertNotIn(REFERRER_RULE, ids)

    def test_a_page_without_its_server_half_says_nothing(self):
        _, _, ids = self.judged(instinct_env(), sf=None)
        self.assertNotIn(REFERRER_RULE, ids)

    def test_touch_screens_and_brandless_browsers_are_left_out(self):
        """A phone, a tablet (whose userAgentData does not say mobile) and a computer with a touch screen: Chrome there
        opens Discover articles and links an app hands to Custom Tabs itself. A browser without userAgentData (Safari,
        Firefox) says nothing about being one."""
        for env in (instinct_env(mobile=True, touch_points=5), instinct_env(touch_points=5),
                    instinct_env(touch_points=10), instinct_env(brands=None)):
            with self.subTest(touch_points=env["maxTouchPoints"], brands=bool(env["uaData"])):
                self.setUp()
                _, _, ids = self.judged(env)
                self.assertNotIn(REFERRER_RULE, ids)

    def test_on_its_machine_without_the_referrer_human_looking_actions_name_no_one(self):
        """The machine alone is a name-only trace: the person-looking clicks stay a Human's, unnamed."""
        verdict_class, name, ids = self.judged(instinct_env(referrer=""), sf=dict(DIRECT, s="same-origin"))
        self.assertIn(MACHINE_RULE, ids)
        self.assertEqual((verdict_class, name), ("human", None))

    def test_another_machine_is_not_instincts(self):
        for screen, machine, brands in ((dict(SCREEN, h=1200, ah=1159), MACHINE, BRANDS),
                                        (SCREEN, (6, 16), BRANDS), (SCREEN, MACHINE, (("Chromium", "156"),)),
                                        (dict(SCREEN, ah=1040), MACHINE, BRANDS)):
            with self.subTest(screen=screen, machine=machine, brands=brands):
                self.setUp()
                _, name, ids = self.judged(instinct_env(screen=screen, machine=machine, brands=brands))
                self.assertNotIn(MACHINE_RULE, ids)
                self.assertNotEqual(name, "instinct")


HUMANLIKE = behavior("human", run("human", 0, 90, 20, 0.1))
CLOUD_MACHINE = "env.cloud.linux-swiftshader"


class TheReferrerTraceIsSoft(unittest.TestCase):
    def test_alone_beside_human_looking_actions_it_leaves_a_human(self):
        """The untested ways a person's browser could make the pair (a side panel, an app that embeds Chromium)."""
        result = verdict.decide(evidence(hits=[hit(REFERRER_RULE)], behavior_result=HUMANLIKE))
        self.assertEqual((result["class"], result["name"]), ("human", None))

    def test_with_agent_behaviour_it_is_an_unnamed_automated_browser(self):
        result = verdict.decide(evidence(hits=[hit(REFERRER_RULE)], behavior_result=behavior("agent", AGENT_RUN)))
        self.assertEqual((result["class"], result["row"], result["name"]), ("agent", "automated", None))

    def test_on_a_cloud_machine_it_backs_the_machine_and_the_agent_is_named(self):
        """The software_or_chromium family counts with a trace outside it: Instinct's first tab, which took no action."""
        hits = [hit(REFERRER_RULE), hit(MACHINE_RULE), hit(CLOUD_MACHINE)]
        result = verdict.decide(evidence(hits=hits, behavior_result=behavior("agent", AGENT_RUN)))
        self.assertEqual((result["class"], result["row"], result["name"]), ("agent", "ai", "instinct"))

    def test_a_long_human_looking_run_after_the_agent_makes_human_and_agent(self):
        """Instinct's second tab: the behaviour model finds the agent's part and then a long run it reads as a
        person's (pointer drift after the order form). A soft trace does not overrule it."""
        drift = behavior("agent", AGENT_RUN, run("human", 61, 150, 19, 0.3))
        hits = [hit(REFERRER_RULE), hit(MACHINE_RULE), hit(CLOUD_MACHINE)]
        result = verdict.decide(evidence(hits=hits, behavior_result=drift))
        self.assertEqual((result["class"], result["row"], result["name"]), ("mixed", "ai", "instinct"))
        self.assertEqual([(h["from"], h["to"]) for h in result["handoffs"]], [("agent", "human")])


if __name__ == "__main__":
    unittest.main()
