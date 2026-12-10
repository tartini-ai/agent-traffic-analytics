"""The words of a verdict (agentcake.detect.verdict_text, reasons.json, judging.en.json).

    python3 -I -m unittest discover -s tests -v      (from the repository root)

Every reason the code can give is in reasons.json with a known layer, grade and tone; judging.en.json says what every
class means (the dashboard's "how cake judges", reads the same sentences) and labels every row, verification
and layer (how sure a verdict is, the page says only as its percent); a reason's moments read on the replay's clock
when its start is given; none of the interface text calls a visitor a person, people or a user.
"""
import json, os, re, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from verdict_cases import hit  # noqa: E402
from agentcake import datafiles  # noqa: E402
from agentcake.api import settings as settings_api  # noqa: E402
from agentcake.detect import env_rules, markers, reasons_past, verdict, verdict_text, webbotauth  # noqa: E402
from tools.reasons_past import FACTS_COMMIT  # noqa: E402

DETECT = os.path.join(ROOT, "agentcake", "detect")
CODE_FILES = ("verdict.py", "verdict_exclusion.py", "verdict_identity.py", "verdict_address.py", "verdict_marks.py",
              "verdict_runs.py", "verdict_touch.py", "attribute.py", "crawler.py", "behavior.py", "weak.py")
REASON_ID = re.compile(r"""["']((?:exclude|name|verify|env|behavior|crawler|weak)\.[a-z-]+)["']""")  # not rule ids
LAYERS = {"exclusion", "name", "verify", "environment", "behavior", "weak"}
TONES = {"agent", "human", "none"}
T_EPOCH = 1_794_608_433_697  # a replay's start, epoch ms on the events' clock
FORBIDDEN = re.compile(r"\b(?:person|people)\b|\busers?\b(?!-agent)", re.IGNORECASE)  # the User-Agent header is a name


def texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, inner in value.items():
            if not key.startswith("$"):
                yield from texts(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from texts(inner)


def history_before_facts():
    """Whether this checkout's git history holds FACTS_COMMIT, the commit the wordings of reasons_past.json are
    collected up to: a release folder has no history, and the published repository's begins at a release."""
    if not os.path.exists(os.path.join(ROOT, ".git")):
        return False
    found = subprocess.run(["git", "cat-file", "-e", FACTS_COMMIT + "^{commit}"], cwd=ROOT, capture_output=True)
    return found.returncode == 0


class ReasonsFile(unittest.TestCase):
    def test_every_reason_has_a_known_layer_grade_and_tone(self):
        grades = set(env_rules.load_rules().legend["grades"])
        for reason_id, entry in verdict_text.reasons()["reasons"].items():
            with self.subTest(reason_id):
                self.assertIn(entry["layer"], LAYERS)
                self.assertIn(entry["grade"], grades)
                self.assertIn(entry["tone"], TONES)
                self.assertTrue(entry["text"])

    def test_every_reason_the_code_gives_is_in_the_file(self):
        known = set(verdict_text.reasons()["reasons"])
        used = set()
        for name in CODE_FILES:
            with open(os.path.join(DETECT, name), encoding="utf-8") as f:
                used |= set(REASON_ID.findall(f.read()))
        self.assertTrue(used)
        self.assertEqual(used - known, set())

    def test_facts_fill_the_text_and_unknown_facts_say_so(self):
        filled = verdict_text.reason("behavior.too-little-data", "page", n=2, min=3)
        self.assertEqual((filled["text"], filled["detail"]), ("The behavior model doesn't classify this session because it has too few actions.",
                                                              "The session has 2 actions, and the model needs at least 3."))
        self.assertEqual((filled["layer"], filled["source"], filled["tone"]), ("behavior", "page", "none"))
        self.assertIn("unknown", verdict_text.reason("behavior.too-little-data")["detail"])

    def test_environment_hit_is_worded_by_its_rule(self):
        worded = verdict_text.env_reason(hit("env.auto.webdriver", pages=(0, 2)))
        self.assertEqual(worded["text"], env_rules.load_rules().rule("env.auto.webdriver").title)
        self.assertEqual((worded["layer"], worded["source"], worded["strength"], worded["pages"], worded["tone"]),
                         ("environment", "page", "hard", [0, 2], "agent"))
        self.assertEqual(verdict_text.env_reason(hit("env.ext.viewport-shrink"))["tone"], "none")


def _fill(template, **facts):
    return template.format(**facts)


class KeptFacts(unittest.TestCase):
    """A reason keeps its facts and is worded each time it is shown, so changed words reach old sessions."""

    def test_a_reason_keeps_its_facts_as_json_and_is_worded_from_them(self):
        kept = verdict_text.reason("behavior.too-little-data", "page", 2, n=2, min=3)
        self.assertEqual(kept["facts"], {"n": 2, "min": 3})
        self.assertEqual(json.loads(json.dumps(kept)), kept)
        self.assertEqual(verdict_text.words(dict(kept, text="Old words.", detail=None)), (kept["text"], kept["detail"]))

    def test_facts_that_name_a_phrase_are_worded_with_it(self):
        table = verdict_text.reasons()
        ua = verdict_text.reason("name.ua", "page", "x", half=["page", "server"], name="Claude-User", kind_label="AI agent")
        self.assertIn(f"{table['halves']['page']} and {table['halves']['server']}", ua["detail"])
        crawl = verdict_text.reason("crawler.like", "collector", [], signals=["fixed_interval_visits"], pages=3, every_s=300)
        self.assertIn(verdict_text.duration(300), crawl["detail"])
        mark = verdict_text.reason("behavior.indicator", "page", [], marker="comet.overlay", from_ms=42000, to_ms=None)
        self.assertIn(markers.words("comet.overlay", 42000, None), mark["text"])
        result = webbotauth.Verification("verified", "verified", signer="chatgpt.com", keyid="k1")
        signed = verdict_text.reason("verify.signature", "collector", "chatgpt.com", signature=webbotauth.as_facts(result))
        self.assertIn(webbotauth.explain(result), signed["text"])
        tool = verdict_text.reason("name.tool", None, "x", name="Playwright", method="automation-trace")
        self.assertIn(table["methods"]["automation-trace"], tool["detail"])

    def test_a_hand_off_says_its_moment_on_the_replays_clock(self):
        """The moment the reason keeps in its value, from the replay's start when it is given (the timeline's mark
        is at value minus that start too), else from the visit's start its facts keep."""
        replay_start, handoff_at = T_EPOCH, T_EPOCH + 47_927
        kept = verdict_text.reason("behavior.handoff", "page", handoff_at, to="human", at=39, **{"from": "agent"})
        self.assertEqual(verdict_text.words(kept, replay_start)[0], "The human took over from the agent at 0:47.")
        self.assertEqual(verdict_text.words(kept)[0], "The human took over from the agent at 0:39.")

    def test_an_indicators_reason_names_it_and_gives_no_time(self):
        """The summary alone says when the agent was active; the indicator's span stays in the reason's value."""
        for to in (T_EPOCH + 33_200, None):
            kept = verdict_text.reason("behavior.indicator", "page", [T_EPOCH + 16_500, to], marker="comet.overlay",
                                       from_ms=8_000, to_ms=None if to is None else 24_700)
            text, detail = verdict_text.words(kept, T_EPOCH)
            self.assertEqual((text, detail), verdict_text.words(kept))
            self.assertEqual(text, "All actions while Comet's agent indicator was visible count as agent actions.")
            self.assertNotRegex(text + detail, r"\d:\d\d")
            self.assertEqual(kept["value"], [T_EPOCH + 16_500, to])

    def test_an_indicators_tail_names_it_and_gives_no_time(self):
        kept = verdict_text.reason("behavior.indicator-tail", "page", [T_EPOCH + 16_500, T_EPOCH + 33_200,
                                                                      T_EPOCH + 28_300],
                                   marker="claude-chrome.working", from_ms=8_000, to_ms=24_700, until_ms=19_800)
        text, detail = verdict_text.words(kept, T_EPOCH)
        self.assertEqual((text, detail), verdict_text.words(kept))
        self.assertEqual(text, "Actions while Claude in Chrome's working indicator was visible count as agent actions "
                               "until the agent stopped.")
        self.assertNotRegex(text + detail, r"\d:\d\d")

    def test_an_environment_hit_is_worded_by_its_rule_whatever_it_was_kept_with(self):
        rule = env_rules.load_rules().rule("env.auto.webdriver")
        self.assertEqual(verdict_text.words({"id": rule.id, "text": "old title"}), (rule.title, rule.detail))

    def test_a_reason_kept_with_its_text_only_gets_its_facts_back_from_it(self):
        past = reasons_past._past()
        old = _fill(past["reasons"]["behavior.too-little-data"][0], n=2, min=3)
        today = verdict_text.reason("behavior.too-little-data", "page", 2, n=2, min=3)
        self.assertEqual(verdict_text.words({"id": "behavior.too-little-data", "text": old}), (today["text"], today["detail"]))
        span = _fill(past["spans"]["closed"][0], **{"from": "00:42", "to": "01:15"})
        sentence = _fill(past["reasons"]["behavior.indicator"][0], words=_fill(past["markers"]["comet.overlay"][0], span=span))
        self.assertEqual(reasons_past.facts({"id": "behavior.indicator", "text": sentence}),
                         {"marker": "comet.overlay", "from_ms": 42000, "to_ms": 75000})
        halves = f"{past['halves']['page'][0]} and {past['halves']['server'][0]}"
        ua = _fill(past["reasons"]["name.ua"][0], half=halves, name="Claude-User", kind_label="AI agent")
        self.assertEqual(reasons_past.facts({"id": "name.ua", "text": ua})["half"], ["page", "server"])

    @unittest.skipUnless(history_before_facts(), "needs the git history from before verdicts kept their facts (a release "
                         "folder has none, and the published repository's begins at a release)")
    def test_every_wording_from_before_facts_were_kept_can_be_read_back(self):
        """A build without the facts commit judged sessions with its own wordings (a branch merged later too)."""
        done = subprocess.run([sys.executable, "-I", "-B", os.path.join(ROOT, "tools", "reasons_past.py"), "--check"],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_quoted_header_is_said_from_the_kept_value(self):
        """A prefetch reason kept by 0.6.4 (its detail said the token, Sec-Purpose: prerender) quotes the header as the
        request sent it, which the reason kept as its value."""
        kept = {"id": "exclude.prefetch", "value": "prefetch;prerender", "facts": {"page": 1, "purpose": "prerender"},
                "text": "Old.", "detail": "Its request included the header Sec-Purpose: prerender."}
        text, detail = verdict_text.words(kept)
        fresh = verdict_text.reason("exclude.prefetch", "server", "prefetch;prerender", page=1, purpose="prerender")
        self.assertEqual((text, detail), (fresh["text"], fresh["detail"]))
        self.assertIn("as a prerender.", detail)
        self.assertIn("Sec-Purpose: prefetch;prerender.", detail)
        self.assertIn("Sec-Purpose: unknown.", verdict_text.words(dict(kept, value=None))[1])

    def test_text_no_wording_makes_keeps_its_words(self):
        self.assertEqual(verdict_text.words({"id": "behavior.agent", "text": "Unknown words."}), ("Unknown words.", None))
        self.assertEqual(verdict_text.words({"id": "no.such-reason", "text": "Kept.", "detail": "d"}), ("Kept.", "d"))
        exclude = verdict_text.reason("exclude.all")
        self.assertEqual(verdict_text.words({"id": "exclude.all", "text": "Old."}), (exclude["text"], exclude["detail"]))


class JudgingFile(unittest.TestCase):
    def test_every_class_level_and_layer_is_worded(self):
        words = verdict_text.judging()
        for key in verdict.JUDGING_KEYS:
            with self.subTest(key):
                self.assertTrue(words["classes"][key]["how"])
        self.assertNotIn("agent_named", words["classes"], "a name is level 3, never a class of its own")
        self.assertNotIn("confidence", words, "the session page says how sure a verdict is as its percent only")
        self.assertEqual(set(words["layers"]), LAYERS)
        # every part is read: the pages' build (web/vite.config.ts), the session summary (classes), the layers' names
        self.assertEqual(set(words) - {"$comment"}, {"title", "counted", "verdicts", "unsure", "evidence", "turns",
                                                     "names", "classes", "layers"})

    def test_the_categories_name_every_value_the_api_gives(self):
        """The verdict (with an Agent session's split) and which agent have a label and a sentence for each value
        data/api.json maps cake's classes to, and Unnamed for an agent no name fits."""
        words, mapped = verdict_text.judging(), datafiles.load("data/api.json")
        self.assertEqual(set(words["verdicts"]), set(mapped["verdicts"].values()))
        self.assertEqual(set(words["turns"]), set(mapped["agent_turns"].values()))
        self.assertNotIn("kinds", words, "no kind is a level of its own: what an agent no name fits is says it")
        certainties = set(mapped["certainty"].values()) | {"unnamed"}
        self.assertEqual(set(words["names"]), certainties | {"kinds", "operator", "forms", "separator"})
        self.assertEqual(set(words["evidence"]), set(mapped["evidence"].values()), "thin evidence marks a Human")
        self.assertTrue(words["unsure"]["label"] and words["unsure"]["about"], "a stretch that couldn't tell")
        names = words["names"]
        for level, entries in (("verdicts", words["verdicts"]), ("turns", words["turns"]),
                               ("evidence", words["evidence"]), ("names", {key: names[key] for key in certainties}),
                               ("kinds", names["kinds"])):
            for key, entry in entries.items():
                with self.subTest(level, key=key):
                    self.assertTrue(entry["label"] and entry["about"])
        self.assertIn("{operator}", names["operator"]["about"])
        self.assertTrue(words["title"] and words["counted"], "the dashboard's categories block and which visits it counts")
        self.assertNotIn("lead", words, "the block says which visits get a session, not that each gets a verdict")

    def test_the_kinds_after_unnamed_are_categories_attribute_gives_and_the_forms_name_them(self):
        """What the pages write after Unnamed (or an operator) is a category attribute.py gives an agent no name fits,
        and a product's forms say theirs with those same words (verdict_text.agent_label)."""
        names = verdict_text.judging()["names"]
        given = {"automated", "extension", "cloud_browser"}  # attribute._seen's answers
        self.assertEqual(set(names["kinds"]), given)
        self.assertLessEqual(set(names["forms"]["kinds"].values()), given)
        self.assertEqual(verdict_text.agent_label({"category": "automated"}), "Unnamed · Automated browser")
        self.assertEqual(verdict_text.agent_label({"category": "local_agent"}), "Unnamed")
        self.assertEqual(verdict_text.agent_label({"category": "infrastructure", "operator": "OpenAI"}), "OpenAI")
        self.assertEqual(verdict_text.agent_label({"category": "infrastructure", "operator": "OpenAI",
                                                   "form": "cloud_browser"}), "OpenAI · Cloud browser")
        self.assertEqual(verdict_text.agent_label({"display_name": "Muse", "kind": "cloud-agent"}),
                         "Muse · Cloud browser")
        self.assertEqual(verdict_text.agent_label({"display_name": "Muse", "kind": "cloud-agent", "form": "extension"}),
                         "Muse · Browser extension", "the rule that named it says its form")
        self.assertEqual(verdict_text.agent_label({"display_name": "ChatGPT", "kind": "cloud-agent"}),
                         "ChatGPT · Cloud browser", "ChatGPT's signed requests come from OpenAI's cloud browser")
        self.assertEqual(verdict_text.agent_label({"display_name": "Grok Bot", "kind": "cloud-agent",
                                                   "form": "cloud_browser"}), "Grok Bot", "one form: the name alone")
        forms = {rule.form for rule in env_rules.load_rules().rules} - {None}
        self.assertLessEqual(forms, given, "a rule's form is one the pages can write")

    def test_too_little_data_does_not_say_its_minimum_can_be_changed(self):
        """The behaviour model's minimum number of actions comes with the release (behavior_model.json): neither
        defaults.json nor the settings page (api/settings.py SAVED) has it, so the class's sentence must not say it can
        be set."""
        self.assertIn("min_actions", datafiles.load("data/behavior_model.json"))
        self.assertNotIn("min_actions", datafiles.load("defaults.json"))
        self.assertNotIn("min_actions", settings_api.SAVED)
        how = verdict_text.judging()["classes"]["too_little_data"]["how"]
        self.assertNotRegex(how, r"(?i)configur")
        self.assertIn("too few actions", how)  # the rule itself is still said

    def test_interface_text_never_says_person_people_or_user(self):
        for name in ("reasons.json", "judging.en.json"):
            with open(os.path.join(ROOT, "agentcake", "data", name), encoding="utf-8") as f:
                data = json.load(f)
            for text in texts(data):
                with self.subTest(name, text=text[:60]):
                    self.assertIsNone(FORBIDDEN.search(text))


if __name__ == "__main__":
    unittest.main()
