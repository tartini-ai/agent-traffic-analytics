"""Where AgentCake runs, as the documents put it to a site owner: a server, recommended, receives the visits of all the
website's visitors; AgentCake on this computer records only the visits made on that computer and receives none of the
website's. This computer is not a trial, and no document gives it a price, so that no owner picks it for being free.
INSTALL.md says so where the coding agent asks and plans. SERVER.md, the READMEs and the manual install guide, in
English and Chinese, and the CHANGELOG say what a server receives, and no sentence or table row of INSTALL.md,
docs/hosting.md, SERVER.md, the READMEs or the manuals gives a computer a price or calls it a trial. The release's own sentence "AgentCake is free, but a public
website needs a server to record its visits." stays.

    python3 -I -m unittest discover -s tests -p test_where_agentcake_runs_docs.py -v      (from the AgentCake folder)

Site owners who were asked whether to "start with a trial on this computer", next to a cost table that priced it at $0,
chose it, and AgentCake then recorded none of their website's visitors.
"""
import os
import re
import unittest

from cake_server import ROOT, SERVER_MD, read
from manual_docs import MANUAL_EN, MANUAL_ZH
from test_install_docs import INSTALL_MD, README_MD, README_ZH, section
from test_public_dashboard_docs import CHANGELOG_MD, release_entry

HOSTING_MD = os.path.join(ROOT, "docs", "hosting.md")

SERVER_CHOICE = "on a server (recommended), which receives the visits of all the website's visitors"
COMPUTER_CHOICE = ("only on this computer, which records only the visits made on this computer and receives none of the "
                   "website's visits")
FREE_BUT_SERVER = {README_MD: "AgentCake is free, but a public website needs a server to record its visits.",
                   README_ZH: "AgentCake 是免费的，但公开网站需要服务器来记录访问。"}
CHANGELOG_RELEASE = "0.6.5"  # the release whose entry says CHANGELOG_ENTRY
CHANGELOG_ENTRY = ("When your coding agent asks where AgentCake runs, it recommends a server, which receives the visits of "
                   "all your website's visitors. It says that AgentCake on your computer receives none of your website's "
                   "visits. It no longer calls your computer a trial or gives it a price.")
# A computer, in a sentence or a table row that also gives a price or a trial (not in the CHANGELOG, whose entry says
# the question no longer does).
THE_COMPUTER = re.compile(r"(?i)\bcomputers?\b|电脑|本机")
PRICE_OR_TRIAL = re.compile(r"(?i)\$|\bfor free\b|\bfree of charge\b|\bno cost\b|\bcosts? nothing\b|\bzero cost\b"
                            r"|\btrials?\b|\btry (?:agentcake|it)\b|免费|试用|试试|试一试|美元|零成本|没有任何费用|不收费|不花钱")


def joined(text):
    """The text with its line breaks and runs of spaces as single spaces, as a reader takes a wrapped paragraph."""
    return " ".join(text.split())


def prose_units(text):
    """Each table row, and each sentence of the prose, on one line; code is left out."""
    text = re.sub(r"(?ms)^[ \t]*```.*?^[ \t]*```[ \t]*$", "", text)
    text = re.sub(r"`[^`\n]*`", "", text)
    lines = text.splitlines()
    rows = [joined(line) for line in lines if line.lstrip().startswith("|")]
    prose = "\n".join("" if line.lstrip().startswith("|") else line for line in lines)
    return rows + [sentence for paragraph in re.split(r"\n\s*\n", prose)
                   for sentence in re.split(r"(?<=[.!?])\s+|(?<=[。！？])", joined(paragraph)) if sentence]


def costs_part(install):
    """Step 4's `#### Costs`, up to the next heading."""
    match = re.search(r"^#### Costs\n(.*?)(?=^#{2,4} |\Z)", install, re.M | re.S)
    if not match:
        raise AssertionError("no '#### Costs' in step 4")
    return match.group(1)


class WhereAgentCakeRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.install = read(INSTALL_MD)
        cls.docs = {path: read(path) for path in (HOSTING_MD, SERVER_MD, README_MD, README_ZH, MANUAL_EN, MANUAL_ZH)}

    def test_step_2_says_what_this_computer_records_before_why(self):
        step = section(self.install, "Step 2. Choose where AgentCake runs")
        rows = [joined(line) for line in step.splitlines() if line.lstrip().startswith("| This computer ")]
        self.assertEqual(rows, ["| This computer | Visits that you make yourself, or a website that runs only on this "
                                "computer | This computer |"], "no price and nothing more in its row")
        self.assertIn("AgentCake on this computer records only the visits made on this computer. A public website's "
                      "visitors can't reach it, so it receives none of their visits. To record them, run AgentCake on "
                      "a server.", joined(step))
        self.assertNotRegex(step, r"127\.0\.0\.1|\[::1\]|localhost", "the result, not an address visitors can't reach")

    def test_step_3_asks_with_the_server_first_recommended_and_no_price(self):
        step = joined(section(self.install, "Step 3. Ask your questions"))
        question = (f"For a live website, ask the site owner where AgentCake runs: {SERVER_CHOICE}, or "
                    f"{COMPUTER_CHOICE}. Leave costs out of this question: your plan in step 4 lists them.")
        self.assertIn(question, step)
        self.assertIn("| Visitors | On a server (recommended), for the visits of all the website's visitors, or only "
                      "the visits made on this computer |", step)
        self.assertNotIn("$", step, "the question carries no price")

    def test_the_plan_for_this_computer_has_no_costs_row(self):
        self.assertTrue(joined(costs_part(self.install)).startswith(
            "For this computer, leave the Costs row out of your plan, and say nothing about costs in it: nothing is created "
            "and nothing is paid. Don't write that your plan is free or costs nothing either, in any language."))

    def test_no_document_calls_this_computer_a_trial(self):
        self.assertEqual(re.findall(r"(?i)^.*\btrial\b.*$", self.install, re.M), [], "INSTALL.md's lines")
        for path, old in ((HOSTING_MD, "Trial on this computer"), (README_MD, "To try AgentCake without a server"),
                          (README_ZH, "试用")):
            with self.subTest(document=os.path.relpath(path, ROOT), words=old):
                self.assertNotIn(old, self.docs[path])

    def test_no_document_gives_this_computer_a_price(self):
        hosting = section(self.docs[HOSTING_MD], "What AgentCake costs")
        rows = [line for line in hosting.splitlines() if line.startswith("| ")]
        self.assertTrue(rows)
        self.assertFalse([row for row in rows if "computer" in row.lower()], "costs only for a server")

    def test_no_document_prices_a_computer_or_calls_it_a_trial(self):
        """Any wording, any sentence or row: "$0", "costs nothing", "for free", "try it", 免费, 试用 and the like."""
        for path, text in {INSTALL_MD: self.install, **self.docs}.items():
            with self.subTest(document=os.path.relpath(path, ROOT)):
                self.assertEqual([unit for unit in prose_units(text)
                                  if THE_COMPUTER.search(unit) and PRICE_OR_TRIAL.search(unit)], [])

    def test_the_ban_finds_what_it_is_for(self):
        for text in ("| Your computer | $0 |", "On your computer, AgentCake costs nothing.", "A trial on this computer.",
                     "Try AgentCake on your computer first.", "先在电脑上试试。"):
            with self.subTest(text=text):
                self.assertTrue([unit for unit in prose_units(text)
                                 if THE_COMPUTER.search(unit) and PRICE_OR_TRIAL.search(unit)])

    def test_the_manuals_recommend_a_server_and_say_what_a_computer_receives(self):
        for path, opening in (
                (MANUAL_EN, "We recommend running AgentCake on a server. There, it receives the visits of all your "
                            "website's visitors. On your own computer, AgentCake records only the visits made on that "
                            "computer, such as your visits to a website that you run on it. It receives none of your "
                            "website's visits. This guide installs AgentCake on your computer first, and then on a "
                            "server."),
                (MANUAL_ZH, "我们推荐把 AgentCake 装在服务器上：装在服务器上，可以收到你网站所有访客的信息。在你自己的电脑上，"
                            "AgentCake 只记录这台电脑上的访问，例如你访问自己在这台电脑上运行的网站，收不到你网站访客的任何"
                            "数据。本指南先在电脑上安装 AgentCake，再装到服务器上。")):
            with self.subTest(document=os.path.relpath(path, ROOT)):
                text = self.docs[path]
                self.assertIn(opening, joined(text) if path == MANUAL_EN else text)

    def test_the_changelog_says_where_agentcake_runs(self):
        self.assertIn(CHANGELOG_ENTRY, joined(release_entry(read(CHANGELOG_MD), CHANGELOG_RELEASE)))

    def test_server_md_opens_with_what_a_server_receives(self):
        opening = joined(self.docs[SERVER_MD].split("\n## ", 1)[0])
        self.assertIn("# AgentCake on a server On a server that you control, AgentCake receives the visits of all your "
                      "website's visitors. It runs there as one process with one SQLite database.", opening)
        self.assertIn("AgentCake can also run on your computer, as `INSTALL.md` describes. There it records only the "
                      "visits made on that computer. Your website's visitors can't reach it, so it receives none of "
                      "their visits.", opening)
        self.assertNotIn("By default, AgentCake runs on your computer", opening)

    def test_the_readmes_recommend_a_server_and_keep_their_free_sentence(self):
        for path, bullet in (
                (README_MD, "When the agent asks where to run AgentCake, it recommends a server, which receives the "
                            "visits of all your website's visitors. If you choose your computer instead, AgentCake "
                            "records only the visits made on that computer and receives none of your website's "
                            "visits."),
                (README_ZH, "编程智能体询问运行位置时，会推荐服务器：装在服务器上，可以收到你网站所有访客的信息。如果选择"
                            "你的电脑，AgentCake 只记录这台电脑上的访问，收不到你网站访客的任何数据。")):
            with self.subTest(document=os.path.relpath(path, ROOT)):
                text = self.docs[path]
                self.assertIn(bullet, joined(text) if path == README_MD else text)
                self.assertIn(FREE_BUT_SERVER[path], joined(text) if path == README_MD else text)


if __name__ == "__main__":
    unittest.main()
