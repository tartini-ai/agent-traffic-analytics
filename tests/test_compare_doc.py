"""docs/compare.md, which sets AgentCake beside web analytics, bot protection and botscent, keeps every answer sourced.

    python3 -I -m unittest discover -s tests -v      (from the AgentCake folder)

The page asks its fixed questions, each a Markdown table with one row per tool, the same tools in the same order, and
every row answers. An answer about another tool links to that tool's own pages and gives the day they were read, never
a day still to come. AgentCake's answers, and every other link on the page or on the FAQ's way to it, point to files in
this repository and to headings those files have. The names, companies and forms the page gives for agents are the
lists', and the labels it uses are the ones AgentCake shows.
"""
import datetime
import json
import os
import re
import unittest
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
PAGE = os.path.join(DOCS, "compare.md")
QUESTIONS = ["Can you run it yourself, and is it open source?", "Does it find agents in a real browser?",
             "Does it show where a human and an agent took turns?", "Can you replay a visit?",
             "Does it verify Web Bot Auth signatures?", "Does it judge how a visitor moves, types and scrolls?",
             "Can it stop a visitor from reaching your site?", "What does it cost?"]
TOOLS = ["AgentCake", "PostHog", "Google Analytics 4", "Adobe Analytics", "Vercel", "Cloudflare", "HUMAN", "DataDome",
         "Akamai", "AWS WAF", "botscent"]
# Each tool's own sites: an answer about it cites only these (botscent: its repository).
HOSTS = {"PostHog": {"posthog.com"}, "Google Analytics 4": {"marketingplatform.google.com", "support.google.com"},
         "Adobe Analytics": {"experienceleague.adobe.com", "helpx.adobe.com"}, "Vercel": {"vercel.com"},
         "Cloudflare": {"developers.cloudflare.com", "www.cloudflare.com"}, "HUMAN": {"docs.humansecurity.com"},
         "DataDome": {"docs.datadome.co"}, "Akamai": {"techdocs.akamai.com"},
         "AWS WAF": {"docs.aws.amazon.com", "aws.amazon.com"}, "botscent": {"github.com/nalinbhardwaj/botscent"}}
# The agents the page names, as the lists give them: its form (kind) and its company.
AGENTS = {"Claude in Chrome": ("ai-browser-extension", "Anthropic"), "Muse": ("cloud-agent", "Meta"),
          "Grok Bot": ("cloud-agent", "xAI")}
LINK = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
READ_ON = re.compile(r", ([A-Z][a-z]{2} \d{1,2}, \d{4})$")  # ", Dec 5, 2026" ends another tool's source
DELIMITER = re.compile(r"^:?-+:?$")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def cells(line):
    """A table row's cells, as Markdown renders them: split on every bar not escaped with a backslash."""
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def tables(text):
    """{heading: (header, delimiter, rows)} for each '## ' section's table, header and delimiter as written."""
    found, heading = {}, None
    for line in text.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
        elif heading and line.lstrip().startswith("|"):
            found.setdefault(heading, []).append(cells(line))
    return {heading: (rows[0], rows[1] if len(rows) > 1 else [], rows[2:]) for heading, rows in found.items()}


def anchors(path):
    """The anchors GitHub gives a Markdown file's headings: lower case, punctuation dropped, spaces as hyphens, and
    -1, -2 after a repeated one. Headings inside fenced code don't count."""
    out, seen, fenced = set(), {}, False
    for line in read(path).splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if heading:
            text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading.group(1))
            slug = re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")
            count = seen.get(slug, 0)
            seen[slug] = count + 1
            out.add(slug if count == 0 else f"{slug}-{count}")
    return out


class EveryAnswerHasItsSource(unittest.TestCase):
    def setUp(self):
        self.text = read(PAGE)
        self.tables = tables(self.text)

    def test_the_page_asks_its_questions_with_one_answer_for_each_tool(self):
        self.assertEqual(list(self.tables), QUESTIONS)
        for heading, (header, delimiter, rows) in self.tables.items():
            self.assertEqual(header, ["Tool", "Answer", "Source"], heading)
            self.assertEqual(len(delimiter), 3, heading)
            self.assertTrue(all(DELIMITER.match(cell) for cell in delimiter), heading)
            self.assertEqual([row[0] for row in rows], TOOLS, heading)
            for row in rows:  # an unescaped bar in an answer would push its source into a fourth column
                self.assertEqual(len(row), 3, f"{heading}: {row}")
                self.assertTrue(row[1] and row[2], f"{heading}: {row[0]} has no answer or no source")

    def test_another_tools_answer_links_to_its_own_pages_with_the_day_they_were_read(self):
        today = datetime.date.today()
        for heading, (_, _, rows) in self.tables.items():
            for tool, _, source in rows[1:]:
                links = LINK.findall(source)
                self.assertTrue(links, f"{heading}, {tool}: no link")
                for url in links:
                    parts = urlsplit(url)
                    self.assertEqual(parts.scheme, "https", f"{heading}, {tool}: {url}")
                    site = parts.netloc + (parts.path if tool == "botscent" else "")
                    self.assertTrue(any(site == host or site.startswith(host + "/") for host in HOSTS[tool]),
                                    f"{heading}, {tool}: {url} isn't one of its own pages")
                read_on = READ_ON.search(source)
                self.assertIsNotNone(read_on, f"{heading}, {tool}: the source should end with the day, as 'Dec 5, 2026'")
                day = datetime.datetime.strptime(read_on.group(1), "%b %d, %Y").date()
                self.assertLessEqual(day, today, f"{heading}, {tool}: read on a day still to come")

    def test_agentcakes_answers_link_to_its_own_documents(self):
        for heading, (_, _, rows) in self.tables.items():
            self.assertTrue(LINK.findall(rows[0][2]), heading)
            self.assertNotRegex(rows[0][2], r"https?://", heading)  # this repository's own documents, as shipped

    def test_every_link_into_this_repository_reaches_a_file_and_its_heading(self):
        faq = read(os.path.join(DOCS, "FAQ.md"))
        for name, text in (("compare.md", self.text), ("FAQ.md", faq)):
            for url in LINK.findall(text):
                if re.match(r"^[a-z]+:", url):
                    continue
                path, _, fragment = url.partition("#")
                target = os.path.normpath(os.path.join(DOCS, path)) if path else os.path.join(DOCS, name)
                self.assertTrue(os.path.isfile(target), f"{name}: {url}")
                if fragment:
                    self.assertIn(fragment, anchors(target), f"{name}: {url}")
        answer = faq.split("## How is it different from web analytics and bot protection?", 1)[1].split("\n## ")[0]
        self.assertIn("](compare.md)", answer)  # the FAQ's short answer leads here


class FactsAboutAgentCake(unittest.TestCase):
    def setUp(self):
        self.text = read(PAGE)

    def test_the_agents_it_names_are_the_lists_with_their_form_and_company(self):
        with open(os.path.join(ROOT, "agentcake", "data", "lists", "names.json"), encoding="utf-8") as f:
            names = {entry["name"]: entry for entry in json.load(f)["names"]}
        for name, (kind, company) in AGENTS.items():
            self.assertIn(name, self.text)
            self.assertEqual((names[name]["kind"], names[name]["operator"]), (kind, company), name)
            if kind == "cloud-agent":
                self.assertIn(f"{company}'s {name}", self.text)

    def test_its_labels_and_licence_are_the_ones_agentcake_has(self):
        with open(os.path.join(ROOT, "agentcake", "data", "judging.en.json"), encoding="utf-8") as f:
            labels = json.load(f)
        shown = [labels["verdicts"][key]["label"] for key in ("human", "agent", "bot")] + \
            [labels["turns"]["human_agent"]["label"]] + [labels["names"][key]["label"] for key in ("verified", "likely")]
        self.assertEqual(shown, ["Human", "Agent", "Script bot", "Human + agent", "Verified", "Likely"])
        for label in shown:
            self.assertIn(label, self.text)
        self.assertTrue(read(os.path.join(ROOT, "LICENSE")).startswith("MIT License"))
        self.assertIn("MIT License", self.text)

    def test_the_anchor_rule_matches_githubs(self):
        anchors_of = anchors(os.path.join(ROOT, "README.md"))
        self.assertLessEqual({"the-solution", "how-it-decides", "install"}, anchors_of)
        self.assertIn("how-agentcake-recognizes-a-name", anchors(os.path.join(DOCS, "agents.md")))


if __name__ == "__main__":
    unittest.main()
