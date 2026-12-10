"""docs/agents.md's table of agents that act in a browser: its heading and first paragraph, its place after all agents
and before all bots with the agents AgentCake can't name yet right after it, its rows by company and then by name with
none lost, the planned section's sentence that names it, and Google's own words in the row of Gemini in Chrome. Split
from test_agents_doc.py.

    python3 -I -m unittest discover -s tests -p test_agents_doc_sections.py -v      (from the repository's folder)
"""
import collections
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from tools import build_agents_doc  # noqa: E402
from test_agents_doc import PAGE, read, shown, tables  # noqa: E402

BROWSER = "Agents that act in a browser"
PLANNED = "Agents AgentCake can't name yet"
FIRST = ("These agents open websites and act for people in a browser, for example to fill in a form, compare products "
         "or buy them. The table shows each way AgentCake names one. For traces, it quotes the reason AgentCake's "
         "pages give. The form comes from the rules that recognize the agent, or else from its kind on the lists.")
MOVES = "An agent moves to the table of agents that act in a browser once AgentCake can name it."
GEMINI = "With auto browse, Gemini in Chrome does multi-step tasks on websites, such as shopping."


class AgentsThatActInABrowser(unittest.TestCase):
    def setUp(self):
        self.page = read(PAGE)
        self.files = build_agents_doc.load()

    def test_the_section_is_named_for_acting_in_a_browser(self):
        self.assertIn(f"## {BROWSER}\n\n{FIRST}\n", self.page)
        self.assertNotIn("## Shopping agents", self.page)

    def test_it_comes_after_all_agents_and_before_all_bots_with_the_agents_not_named_yet(self):
        headings = [line[3:] for line in self.page.splitlines() if line.startswith("## ")]
        start = headings.index("All agents")
        self.assertEqual(headings[start:start + 4], ["All agents", BROWSER, PLANNED, "All bots"])

    def test_its_rows_go_by_company_and_then_by_name_and_none_is_lost(self):
        rows = tables(self.page)[BROWSER]
        ids = self.files["words"]["shopping"]["ids"]
        by_id = {entry["id"]: entry for entry in self.files["names"]["names"]}
        self.assertEqual(len(rows), len(ids))  # a row for each agent the section lists
        self.assertEqual(collections.Counter(shown(row[0]) for row in rows),
                         collections.Counter(by_id[list_id]["name"] for list_id in ids))
        order = [(shown(row[1]).lower(), shown(row[0]).lower()) for row in rows]
        self.assertEqual(order, sorted(order))

    def test_the_agents_not_named_yet_name_the_table_an_agent_moves_to(self):
        self.assertIn(MOVES, self.page)
        self.assertNotIn("moves to the table above", self.page)

    def test_the_row_of_gemini_in_chrome_keeps_googles_words(self):
        row = next(row for row in tables(self.page)[PLANNED] if row[0] == "Gemini in Chrome")
        self.assertTrue(row[2].startswith(GEMINI), row[2][:120])


if __name__ == "__main__":
    unittest.main()
