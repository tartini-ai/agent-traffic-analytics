"""INSTALL.md's step that sets the shop's pages (Settings' Your shop) from the website's code, against the settings,
the local page's words and the other guides.

    python3 -I -m unittest discover -s tests -p test_install_shop_pages.py -v      (from the AgentCake folder)

A coding agent that installs or upgrades AgentCake with INSTALL.md finds the routes of the shop's four kinds of pages in
the website's code (step 1). Its plan lists each kind, by the name Settings gives it, with its parts and the file they
came from, for the site owner to confirm or correct with the rest of its plan, not in a question of its own (step 4).
Before that, its plan introduces Likely intent, which the pages are for: its six intents are the ones that README's
folded answer about Likely intent gives, word for word and in the same order, by the names in agentcake/data/intent.json
(test_install_shop_confirm.py holds the order of the introduction, the recommendation and the question).
After the approval it sets the kinds that the owner confirmed ("Set the shop's pages", a part of step 5 of its own,
after Connect the website, so that an upgrade that connects nothing reaches it too), unless the owner set any of the
four before, and its last message names them and Your shop, where the owner changes them (step 7). What its plan shows
when nothing is to be set, and how an upgrade comes back to the guide for this, are in test_install_shop_confirm.py.
Each setting has one command, its value in single quotes, so that the value's commas reach AgentCake: in sh, in
PowerShell, which takes an unquoted comma for its array operator in Windows PowerShell 5.1 (test_windows_shop_pages.py
runs the commands there), and through ssh on the server, whose shell splits the value at its spaces before `config set`
joins the words again (cli.config_command). On the server, every command of the part runs there, the first look and the
check too. The settings apply without a restart: each round of intents reads them again (visit_intent.py;
test_visit_intent.py pins that new settings make every kept intent stale). Without an agent nothing sets them: the
manuals tell a person to name uncommon pages in Settings, and the READMEs' folded answer about Likely intent says what
the agent does.
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import config, shop_pages, visit_intent  # noqa: E402  (needs the path above)
from cake_server import AGENTCAKE, ROOT, read  # noqa: E402
from manual_docs import MANUAL_EN, MANUAL_ZH  # noqa: E402
from test_install_docs import INSTALL_MD, README_MD, README_ZH, code_blocks, part  # noqa: E402
from tools.releasing import settings as release_settings  # noqa: E402
from tools.releasing.project import Project  # noqa: E402

WORDS_TS = os.path.join(ROOT, "web", "src", "lib", "words.ts")
SET_PART = "Set the shop's pages"
SET_COMMAND = re.compile(r"^agentcake config set (shop_[a-z]+_paths) '([^']+)'$")
# the server's form of one of them: through ssh, in the docker compose exec form of "Start AgentCake on the server"
SERVER_FORM = re.compile(r"`(ssh <server> docker compose -f (\S+)/docker-compose\.yml exec agentcake python3 -I -m "
                         r"agentcake (config set shop_[a-z]+_paths '[^']+'))`")
ASK = "**ASK**"  # how INSTALL.md marks a question that waits for the site owner's answer
# the READMEs' answer about Likely intent: the summary that opens it
LIKELY_INTENT = {README_MD: "<summary>What does Likely intent mean?</summary>",
                 README_ZH: "<summary>Likely intent（可能的意图）是什么意思？</summary>"}
AGENT_SETS_THEM = {
    README_MD: "When a coding agent installs or upgrades AgentCake for you, it finds these pages in your website's "
               "code and sets them once you confirm them in its plan.",
    README_ZH: "编程智能体为你安装或升级 AgentCake 时，会从你的网站代码里找出这些页面，"
               "你在它的计划中确认后，它就替你填好。"}
NAMED_IN_SETTINGS = {MANUAL_EN: "name them in Settings, under Your shop",
                     MANUAL_ZH: "请在 Settings 的 Your shop 中填写这些页面"}


def intent_bullets(text):
    """Each `- **Name:** text` bullet of a list, at any indent, as (name, flat text)."""
    return [(name, flat(line)) for name, line in
            re.findall(r"^ *- \*\*([^*:]+):\*\* (.*?)(?=^ *- |\n\n|\Z)", text, re.M | re.S)]


def readme_answer(readme):
    """The README's folded answer about Likely intent, from its <details> to its </details>."""
    text = read(readme)
    start = text.index(LIKELY_INTENT[readme])
    return text[text.rindex("<details>", 0, start):text.index("</details>", start)]


def step(markdown, number):
    """The text of `## Step <number>. …`."""
    match = re.search(rf"^## Step {number}\. [^\n]*\n(.*?)(?=^## |\Z)", markdown, re.M | re.S)
    if not match:
        raise AssertionError(f"no '## Step {number}.'")
    return match.group(1)


def flat(text):
    """The text with each run of white space as one space, as a reader sees a wrapped paragraph."""
    return " ".join(text.split())


def settings_names():
    """{setting: its name on the local page}, from Your shop's fields in web/src/lib/words.ts, and the card's title."""
    words = read(WORDS_TS)
    shop = re.search(r"^  shop: \{\n(.*?)^  \},", words, re.M | re.S).group(1)
    title = re.search(r'title: "([^"]+)"', shop).group(1)
    return dict(re.findall(r'(shop_[a-z]+_paths): \{ label: "([^"]+)"', shop)), title


def release_folder():
    settings = release_settings.load()
    return Project(ROOT, settings).sdist_base()


def run_agentcake(home, words):
    """AgentCake's command line with these words in the scratch data folder home."""
    return subprocess.run(AGENTCAKE + list(words), env=dict(os.environ, CAKE_HOME=home), cwd=home,
                          capture_output=True, text=True, encoding="utf-8")


class ShopPagesStep(unittest.TestCase):
    """What INSTALL.md has the agent do about the shop's pages, in the order it does it."""

    @classmethod
    def setUpClass(cls):
        cls.install = read(INSTALL_MD)
        cls.set_part = part(cls.install, SET_PART)
        cls.commands = [block[0] for block in code_blocks(cls.set_part)]
        cls.names, cls.card = settings_names()

    def home(self):
        home = tempfile.mkdtemp(prefix="agentcake-shop-pages-")
        self.addCleanup(shutil.rmtree, home, True)
        return home

    def saved(self, home, key):
        got = run_agentcake(home, ["config", "get", key])
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        return json.loads(got.stdout)

    # ------------------------------------------------------------------------------------- step 1: the code
    def test_step_1_finds_each_kind_in_the_code_with_its_file_or_says_why_not(self):
        found = flat(step(self.install, 1))
        for words in ("find its shop's pages in the code: the product pages, the cart, the checkout, and the page "
                      "shown after an order is placed.", "as the browser shows it,", "and the file it came from.",
                      "When parts of two kinds fit one path, the longer part decides",
                      "choose another part, or name those pages in your plan.",
                      "If no page is of these kinds, the website isn't a shop: note the pages that you listed."):
            self.assertIn(words, found)

    # ------------------------------------------------------------------------------------- step 4: the agent's plan
    def test_the_plan_lists_each_kind_by_its_name_in_settings_with_its_parts_and_file(self):
        plan = flat(step(self.install, 4))
        row = re.search(r"\| Shop pages \| ([^|]+) \|", plan)
        self.assertTrue(row, "the Shop pages row of a plan's topics")
        self.assertRegex(row.group(1), r"`/[^`]+`, from `[^`]+`")  # a part, and the file it came from
        self.assertIn(f"Name each kind as Settings names it, under {self.card}: "
                      f"{', '.join(list(self.names.values())[:-1])} and {list(self.names.values())[-1]}.", plan)
        self.assertEqual(list(self.names), list(shop_pages.SETTINGS.values()))
        self.assertIn("Give its parts and the file they came from.", plan)
        self.assertIn("A kind that the code doesn't show stays empty", plan)

    def test_the_plans_six_intents_are_readmes_word_for_word(self):
        """README's FAQ is the one source of what Likely intent means: a plan's introduction gives its intents."""
        introduction = re.search(r"^1\. \*\*Likely intent\*\*.*?(?=^2\. )", step(self.install, 4), re.M | re.S)
        self.assertTrue(introduction, "a plan's introduction of Likely intent, item 1 of step 4's list")
        readme = readme_answer(README_MD)
        given = intent_bullets(introduction.group(0))
        self.assertEqual(given, intent_bullets(readme))
        with open(os.path.join(ROOT, "agentcake", "data", "intent.json"), encoding="utf-8") as f:
            self.assertEqual([name for name, _ in given], list(json.load(f)["names"].values()))
        self.assertIn('with all that the answer to "What does Likely intent mean?" in [README\'s FAQ](README.md#faq) '
                      "says of each. A session gets the first of these that fits it:", flat(introduction.group(0)))
        # what Likely intent is, in README's words too
        for words in ("what a session most likely came to do", "the pages the session opened and the actions it took",
                      "doesn't change how the session is classified",
                      "A session gets the first of these that fits it:"):
            self.assertIn(words, flat(introduction.group(0)))
            self.assertIn(words, flat(readme))
        self.assertLess(read(README_MD).index("\n## FAQ\n"), read(README_MD).index(LIKELY_INTENT[README_MD]))

    def test_the_owner_confirms_or_corrects_them_with_the_plan_not_in_a_question_of_their_own(self):
        shop = flat(re.search(r"^3\. \*\*The question\*\*.*?(?=\n\n|\Z)", step(self.install, 4),
                              re.M | re.S).group(0))
        self.assertIn("the site owner confirms the pages or corrects them when they review "
                      "your plan, as with your plan's other decisions.", shop)
        self.assertNotIn(ASK, shop)
        self.assertNotIn("Shop pages", flat(step(self.install, 3)))

    # ------------------------------------------------------------------------------------- setting them
    def test_the_part_is_step_5s_own_after_connect_the_website_and_the_plan_points_at_it(self):
        install = step(self.install, 5)
        self.assertLess(install.index("### Connect the website\n"), install.index(f"### {SET_PART}\n"))
        self.assertIn("as [Set the shop's pages](#set-the-shops-pages) says", flat(step(self.install, 4)))

    def test_each_kind_has_one_command_with_its_value_in_single_quotes(self):
        keys = [SET_COMMAND.match(command).group(1) if SET_COMMAND.match(command) else command
                for command in self.commands]
        self.assertEqual(keys, list(shop_pages.SETTINGS.values()))  # all four, in a shopper's order
        for command in self.commands:
            key, value = SET_COMMAND.match(command).groups()
            self.assertEqual(shlex.split(command)[4:], [value], "the value is one word")
            self.assertEqual(config.coerce(key, value), value, "written as AgentCake saves it")
        self.assertTrue([command for command in self.commands if ", " in command], "an example with two parts")
        self.assertIn("Put the value in single quotes, with a comma and a space between two parts.",
                      flat(self.set_part))

    def test_each_command_saves_its_value_with_its_commas(self):
        home = self.home()
        for command in self.commands:
            key, value = SET_COMMAND.match(command).groups()
            ran = run_agentcake(home, shlex.split(command)[1:])
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertEqual(self.saved(home, key), value)
        kinds = shop_pages.parts(dict(config.DEFAULTS, **json.loads(read(os.path.join(home, "config.json")))))
        self.assertEqual(list(kinds), list(shop_pages.STEPS))
        self.assertGreater(len(kinds["product"]), 1)

    def test_on_windows_the_same_commands_keep_their_single_quotes(self):
        self.assertIn("On Windows, run the same commands, with the single quotes: without them, Windows PowerShell 5.1 "
                      "takes the commas as a list and leaves them out.", flat(self.set_part))

    def test_the_server_runs_them_through_ssh_in_the_docker_compose_exec_form(self):
        found = SERVER_FORM.findall(flat(self.set_part))
        self.assertEqual(len(found), 1, "one example")
        form, folder, command = found[0]
        self.assertIn(", ", command, "a value of two parts, which the server's shell splits at its space")
        self.assertEqual(folder, release_folder())
        self.assertIn(f"`docker compose -f {folder}/docker-compose.yml exec agentcake python3 -I -m agentcake`",
                      flat(self.install), "the form that Start AgentCake on the server gives")
        self.assertIn(f"agentcake {command}", self.commands)
        # ssh hands the server's shell its words joined by spaces; that shell splits them again, the value too
        on_server = shlex.split(" ".join(shlex.split(form)[2:]))
        words = on_server[on_server.index("-m") + 2:]  # after python3 -I -m agentcake
        key, value = SET_COMMAND.match(f"agentcake {command}").groups()
        home = self.home()
        ran = run_agentcake(home, words)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertEqual(self.saved(home, key), value)

    def test_on_the_server_every_command_of_the_part_runs_there_the_first_look_included(self):
        text = flat(self.set_part)
        on_server = text.index("Run each command of this part on that AgentCake: on this computer as written, or on "
                               "the server through `ssh <server>`")
        self.assertLess(on_server, text.index("First, run `agentcake config get`"))

    def test_a_value_split_at_its_spaces_on_the_server_is_saved_whole(self):
        home = self.home()
        ran = run_agentcake(home, ["config", "set", "shop_product_paths", "/p/,", "/item/"])
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertEqual(self.saved(home, "shop_product_paths"), "/p/, /item/")

    def test_values_the_owner_set_stay(self):
        before = flat(self.set_part.split("```")[0])
        self.assertIn("First, run `agentcake config get`. If it shows a value other than `\"\"` for", before)
        self.assertIn(f"`{'`, `'.join(list(shop_pages.SETTINGS.values())[:-1])}` or "
                      f"`{list(shop_pages.SETTINGS.values())[-1]}`", before)
        self.assertIn("the site owner already set the shop's pages: leave all four as they are.", before)
        self.assertIn("shop pages AgentCake already has stay as they are, with none set.", flat(step(self.install, 4)))
        home = self.home()
        run_agentcake(home, ["config", "set", "shop_cart_paths", "/bag"])
        listed = run_agentcake(home, ["config", "get"]).stdout
        for key in shop_pages.SETTINGS.values():
            self.assertRegex(listed, rf"(?m)^{key}\s", "config get lists each of them")
        self.assertRegex(listed, r'(?m)^shop_cart_paths\s+"/bag"\s')

    def test_an_upgrade_sets_them_too(self):
        self.assertIn("Do this part on every run, an upgrade too.", flat(self.set_part))

    def test_they_apply_without_a_restart_to_every_session(self):
        self.assertIn("AgentCake needs no restart: it reads the new pages and works out the likely intent of every "
                      "session again with them, older sessions included.", flat(self.set_part))
        with mock.patch.object(config, "load_cfg", return_value=dict(config.DEFAULTS)):
            before = visit_intent._settings()
        with mock.patch.object(config, "load_cfg", return_value=dict(config.DEFAULTS, shop_cart_paths="/bag")):
            after = visit_intent._settings()  # what the next round works under, read again, not kept from the start
        self.assertEqual(after[0]["cart"], ("/bag",))
        self.assertNotEqual(after[1], before[1], "a new basis: every kept intent is stale")

    def test_the_check_reads_the_values_back(self):
        self.assertIn("**Check:** `agentcake config get` shows each value that you set.", self.set_part)

    # ------------------------------------------------------------------------------------- step 7: the last message
    def test_the_last_message_names_them_and_where_the_owner_changes_them(self):
        finish = flat(step(self.install, 7))
        self.assertIn("the shop's pages that you set, each kind with its parts, or that you set none and why, as the "
                      "site owner confirmed in your plan.", finish)
        self.assertIn(f"The site owner can change them in Settings, under {self.card}.", finish)


class WithoutAnAgent(unittest.TestCase):
    """A person who installs AgentCake by hand sets nothing: the common shop addresses apply until they name pages."""

    def test_the_manuals_set_no_shop_page_and_point_at_your_shop(self):
        for manual in (MANUAL_EN, MANUAL_ZH):
            text = read(manual)
            self.assertNotIn("config set shop_", text, manual)
            self.assertIn(NAMED_IN_SETTINGS[manual], flat(text), manual)

    def test_the_settings_are_empty_by_default(self):
        for key in shop_pages.SETTINGS.values():
            self.assertEqual(config.DEFAULTS[key], "", key)
        self.assertEqual(shop_pages.parts(config.DEFAULTS), {})

    def test_the_readmes_folded_likely_intent_answer_says_what_the_agent_does(self):
        for readme in (README_MD, README_ZH):
            self.assertIn(AGENT_SETS_THEM[readme], readme_answer(readme), readme)


if __name__ == "__main__":
    unittest.main()
