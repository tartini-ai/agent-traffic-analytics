"""How the names list settles what its sources say about one name, without the internet: a PostHog pattern fix joins
the entry another source has, a company PostHog gives as "Unknown" is none (as ai.robots.txt's blanks are), and only a
decision on the kind settles a disagreement between sources.

    python3 -I -m unittest discover -s tests -v      (from the cake folder)

The small fixed world of tests/test_lists_build.py stands in for GitHub and the operators' servers.
"""
import unittest
from unittest import mock

from test_lists_build import NOW, POSTHOG, ROBOTS, fetcher, recipe, world

from agentcake.detect import lists_build


class NamesBuildTest(unittest.TestCase):
    def setUp(self):
        self.sources = recipe()
        self.kinds = lists_build.read_recipe()[1]
        files = lists_build.build(self.sources, self.kinds, fetcher(world(self.sources)), None, NOW)
        self.names = {entry["id"]: entry for entry in files["names.json"]["names"]}

    def test_a_posthog_pattern_fix_can_join_the_entry_another_source_has(self):
        self.assertIn("uptimerobot", self.names)
        self.sources["names"]["posthog"]["patterns"]["UptimeRobot"] = {"id": "curl", "reason": "a test of the join"}
        files = lists_build.build(self.sources, self.kinds, fetcher(world(self.sources)), None, NOW)
        names = {entry["id"]: entry for entry in files["names.json"]["names"]}
        self.assertNotIn("uptimerobot", names)
        self.assertEqual(names["curl"]["sources"], ["botscent", "posthog"])
        self.assertIn({"match": "word", "text": "UptimeRobot", "source": "posthog"}, names["curl"]["patterns"])

    def test_a_posthog_unknown_company_is_no_company(self):
        unknown = POSTHOG.replace('BotDefinition("UptimeRobot", "monitoring", "Bot", "UptimeRobot")',
                                  'BotDefinition("UptimeRobot", "monitoring", "Bot", "Unknown")')
        self.assertNotEqual(unknown, POSTHOG)
        with mock.patch("test_lists_build.POSTHOG", unknown):
            files = lists_build.build(self.sources, self.kinds, fetcher(world(self.sources)), None, NOW)
        names = {entry["id"]: entry for entry in files["names.json"]["names"]}
        self.assertIsNone(names["uptimerobot"]["operator"])  # as ai.robots.txt's "Unclear at this time."
        self.assertEqual(self.names["uptimerobot"]["operator"], "UptimeRobot")

    def test_a_name_another_source_made_from_a_regular_expression_is_joined_not_added(self):
        # ai.robots.txt's OpenCode is the entry PostHog made from a regular expression (whose text no index finds): one
        # name, so THIRD_PARTY.md counts it as joined (second Codex review)
        def robots_counts(robots):
            with mock.patch("test_lists_build.ROBOTS", robots):
                files = lists_build.build(self.sources, self.kinds, fetcher(world(self.sources)), None, NOW)
            return files["names.json"]["sources"]["ai-robots-txt"], {e["id"]: e for e in files["names.json"]["names"]}

        before, _ = robots_counts(ROBOTS)
        after, names = robots_counts(dict(ROBOTS, **{"Claude Desktop": {
            "function": "AI Assistants", "operator": "[Anthropic](https://www.anthropic.com)"}}))
        self.assertEqual(names["claude-desktop"]["sources"], ["posthog", "ai-robots-txt"])
        self.assertEqual((after["named"], after["attached"]), (before["named"], before["attached"] + 1))

    def test_only_a_kind_override_settles_a_disagreement(self):
        chatgpt_user = {"function": "AI Data Scrapers", "operator": "[OpenAI](https://openai.com)"}
        robots = dict(ROBOTS, **{"ChatGPT-User": chatgpt_user})
        overrides = self.sources["names"]["overrides"]
        overrides["chatgpt-user"] = {"operator": "OpenAI", "reason": "OpenAI's own page"}
        for fix, settled in (({}, None), ({"kind": "ai-assistant"}, "OpenAI's own page")):
            overrides["chatgpt-user"].update(fix)
            with mock.patch("test_lists_build.ROBOTS", robots):
                files = lists_build.build(self.sources, self.kinds, fetcher(world(self.sources)), None, NOW)
            dispute = next(d for d in files["names.json"]["disagreements"] if d["id"] == "chatgpt-user")
            self.assertEqual(set(dispute["kinds"]), {"botscent", "ai-robots-txt"})
            self.assertEqual(dispute["settled"], settled, fix)


if __name__ == "__main__":
    unittest.main()
