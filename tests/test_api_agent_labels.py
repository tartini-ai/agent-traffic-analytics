"""The agents the API names, with the parts of their labels: /api/sessions, /api/session/<id>, /api/overview and
/api/web give, beside an agent's label, its operator (the company whose published agent range the visit came from,
when no name fits) and its form (what the label writes after the name, the operator or Unnamed), so the pages never
take a label apart. The session list's agent filter picks a label, as the dashboard counts it: a product that comes in
more than one form one form at a time, each by its own count; a product's name still picks all of its forms. An agent
judged before its list entry was renamed and since is one agent on every page that counts agents.

    python3 -I -m unittest discover -s tests -p test_api_agent_labels.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import visit_rows  # noqa: E402
from test_api_tabs import CLAUDE, FIRST, SECOND, T0, VISIT, TabsCase, click  # noqa: E402
from test_judging import S  # noqa: E402
from agentcake.detect.verdict_text import agent_label  # noqa: E402

MUSE = {"display_name": "Muse", "name_certainty": "likely", "kind": "cloud-agent"}
MUSE_CLOUD, MUSE_EXTENSION = dict(MUSE, form="cloud_browser"), dict(MUSE, form="extension")
OPENAI = {"display_name": None, "category": "infrastructure", "operator": "OpenAI", "form": None}
# claude-agent as a tab judged before 0.6.5 kept it (its User-Agent token, verified by Anthropic's published range) and
# as a tab judged since keeps it (lists.Lists.named)
CLAUDE_AGENT = {"display_name": "Claude-Agent", "name_certainty": "certain", "kind": "cloud-agent"}
CLAUDE_DUET = dict(CLAUDE_AGENT, display_name="Claude Duet", name_certainty="likely")
OPENAI_CLOUD = dict(OPENAI, form="cloud_browser")
AUTOMATED = {"display_name": None, "category": "automated"}
NOTHING_MORE = {"display_name": None, "category": "local_agent"}
# each agent's (operator, form): a named agent has no operator, and a form only when its product comes in more than one
PARTS = ((MUSE_CLOUD, (None, "cloud_browser")), (OPENAI_CLOUD, ("OpenAI", "cloud_browser")), (OPENAI, ("OpenAI", None)),
         (AUTOMATED, (None, "automated")), (NOTHING_MORE, (None, None)), (dict(CLAUDE, form="extension"), (None, None)))


class LabelsCase(TabsCase):
    def sessions(self, *details):
        """A session of one tab for each detail, an Agent session its agent acted in, a minute apart."""
        for index, detail in enumerate(details):
            sid, start = f"{index + 1:032x}", T0 + index * 60 * S
            self.tab(sid, start, "/", [click(start + S), click(start + 4 * S)])
            self.judged(sid, "agent", detail, runs=[(start, start + 5 * S, "agent")])
        visit_rows.alone(self.con)
        visit_rows.refreshed(self.con)  # the collector made each its session as it arrived: its class is the tab's now

    def expected(self):
        return {agent_label(detail): parts for detail, parts in PARTS}


class Parts(LabelsCase):
    def test_each_row_of_the_session_list_gives_its_agents_operator_and_form(self):
        self.sessions(*(detail for detail, _ in PARTS))
        rows = self.get("/api/sessions", "sessions")["results"]
        self.assertEqual({row["agent_label"]: (row["agent_operator"], row["agent_form"]) for row in rows}, self.expected())

    def test_the_dashboards_agents_and_top_agents_give_them_too(self):
        self.sessions(*(detail for detail, _ in PARTS))
        seen = self.get("/api/overview", "overview")["agents_seen"]
        self.assertEqual({agent["label"]: (agent["operator"], agent["form"]) for agent in seen}, self.expected())
        top = self.get("/api/web", "web")["agents"]
        self.assertEqual({agent["label"]: (agent["operator"], agent["form"]) for agent in top}, self.expected())

    def test_a_session_page_its_tabs_and_its_agents_give_them_too(self):
        self.tab(FIRST, T0, "/", [click(T0 + S)])
        self.tab(SECOND, T0 + 20 * S, "/shop", [click(T0 + 22 * S)])
        self.judged(FIRST, "agent", OPENAI_CLOUD, runs=[(T0, T0 + 2 * S, "agent")])
        self.judged(SECOND, "agent", AUTOMATED, runs=[(T0 + 20 * S, T0 + 23 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        both = [("OpenAI", "cloud_browser"), (None, "automated")]
        self.assertEqual([(tab["agent_operator"], tab["agent_form"]) for tab in detail["tabs"]], both)
        self.assertEqual([(agent["operator"], agent["form"]) for agent in detail["session"]["agents"]], both)
        session, by_label = detail["session"], {tab["agent_label"]: (tab["agent_operator"], tab["agent_form"]) for tab in detail["tabs"]}
        self.assertEqual((session["agent_operator"], session["agent_form"]), by_label[session["agent_label"]],
                         "the parts of the agent its verdict names")


class AcrossTabs(LabelsCase):
    def test_two_agents_in_two_tabs_are_both_named_and_each_counts_the_session(self):
        self.two_tabs()
        self.judged(FIRST, "agent", AUTOMATED)
        self.judged(SECOND, "agent", CLAUDE)
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        row = self.get("/api/sessions", "sessions")["results"][0]
        claude = {"name": "Claude in Chrome", "label": "Claude in Chrome", "category": None, "operator": None, "form": None}
        automated = {"name": None, "label": agent_label(AUTOMATED), "category": "automated", "operator": None,
                     "form": "automated"}
        self.assertEqual(row["agents"], [dict(claude, certainty="likely"), dict(automated, certainty=None)])
        self.assertEqual(row["agent"], "Claude in Chrome", "a named agent first")
        seen = self.get("/api/overview", "overview")["agents_seen"]
        self.assertEqual(sorted(seen, key=lambda agent: agent["label"]), [dict(claude, sessions=1), dict(automated, sessions=1)])

    def test_a_tab_judged_before_its_agent_was_renamed_names_the_same_agent(self):
        # one agent, called by its name now, verified as the older tab's range verified it
        self.two_tabs()
        self.judged(FIRST, "agent", CLAUDE_AGENT)
        self.judged(SECOND, "agent", CLAUDE_DUET)
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        row = self.get("/api/sessions", "sessions")["results"][0]
        self.assertEqual((row.get("agents"), row["agent"], row["certainty"]), (None, "Claude Duet", "verified"))
        session = self.get(f"/api/session/{VISIT}", "session")["session"]
        self.assertEqual((session.get("agents"), session["agent"], session["certainty"]),
                         (None, "Claude Duet", "verified"))

    def test_the_tab_whose_range_verified_the_name_makes_it_verified_whichever_tab_came_first(self):
        self.two_tabs()
        self.judged(FIRST, "agent", CLAUDE_DUET)
        self.judged(SECOND, "agent", CLAUDE_AGENT)
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        row = self.get("/api/sessions", "sessions")["results"][0]
        self.assertEqual((row.get("agents"), row["agent"], row["certainty"]), (None, "Claude Duet", "verified"))


class Renamed(LabelsCase):
    """claude-agent judged before 0.6.5 renamed it (Claude-Agent) and since (Claude Duet): a session of one tab with
    each name, and a visit with a tab of each, are three sessions of one agent, each counted once, by its name now."""

    def setUp(self):
        super().setUp()
        self.sessions(CLAUDE_AGENT, CLAUDE_DUET)
        self.two_tabs()
        self.judged(FIRST, "agent", CLAUDE_AGENT)
        self.judged(SECOND, "agent", CLAUDE_DUET)
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])

    def test_each_session_names_it_by_its_name_now_and_each_tab_by_its_own(self):
        rows = self.get("/api/sessions", "sessions")["results"]
        self.assertEqual([row["agent"] for row in rows], ["Claude Duet"] * 3)
        tabs = self.get(f"/api/session/{VISIT}", "session")["tabs"]
        self.assertEqual([tab["agent_label"] for tab in tabs], ["Claude-Agent", "Claude Duet"])

    def test_the_dashboard_counts_it_as_one_agent(self):
        duet = {"name": "Claude Duet", "label": "Claude Duet", "category": None, "operator": None, "form": None}
        self.assertEqual(self.get("/api/overview", "overview")["agents_seen"], [dict(duet, sessions=3)])

    def test_the_session_list_offers_it_once_and_its_name_picks_all_its_sessions(self):
        listed = self.get("/api/sessions", "sessions", agent="Claude Duet")
        self.assertEqual((listed["agent_names"], listed["total"]), (["Claude Duet"], 3))

    def test_the_top_agents_count_it_as_one_agent(self):
        top = self.get("/api/web", "web")["agents"]
        self.assertEqual([(agent["label"], agent["sessions"]) for agent in top], [("Claude Duet", 3)])


class SharedName(LabelsCase):
    """Claude Code, the name two list entries have now (claude-code, claude-code-mcp-client), and Claude-Code, the name
    a tab judged before claude-code had it would keep: one agent, as the pages call both Claude Code."""

    def setUp(self):
        super().setUp()
        self.sessions(dict(CLAUDE_AGENT, display_name="Claude-Code"), dict(CLAUDE_AGENT, display_name="Claude Code"))

    def test_the_dashboard_counts_one_agent(self):
        code = {"name": "Claude Code", "label": "Claude Code", "category": None, "operator": None, "form": None}
        self.assertEqual(self.get("/api/overview", "overview")["agents_seen"], [dict(code, sessions=2)])

    def test_the_session_list_offers_it_once_and_its_name_picks_both_sessions(self):
        listed = self.get("/api/sessions", "sessions", agent="Claude Code")
        self.assertEqual((listed["agent_names"], listed["total"]), (["Claude Code"], 2))


class AgentFilter(LabelsCase):
    def test_it_lists_each_named_agents_label_by_its_own_count(self):
        self.sessions(MUSE_CLOUD, MUSE_EXTENSION, MUSE_EXTENSION, MUSE_EXTENSION, CLAUDE, CLAUDE, *[AUTOMATED] * 4)
        self.assertEqual(self.get("/api/sessions", "sessions")["agent_names"],
                         [agent_label(MUSE_EXTENSION), "Claude in Chrome", agent_label(MUSE_CLOUD)])

    def test_a_label_picks_that_form_and_a_products_name_all_of_its_forms(self):
        self.sessions(MUSE_CLOUD, MUSE_EXTENSION, MUSE_EXTENSION, CLAUDE)
        for agent, total in ((agent_label(MUSE_CLOUD), 1), (agent_label(MUSE_EXTENSION), 2), ("Muse", 3),
                             ("Claude in Chrome", 1)):
            self.assertEqual(self.get("/api/sessions", "sessions", agent=agent)["total"], total, agent)

    def test_a_label_no_name_fits_picks_none_as_none_is_offered(self):
        self.sessions(AUTOMATED, CLAUDE)
        self.assertEqual(self.get("/api/sessions", "sessions", agent=agent_label(AUTOMATED))["total"], 0)


if __name__ == "__main__":
    unittest.main()
