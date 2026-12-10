"""docs/manual-install.md and its Chinese translation against INSTALL.md, the hosting reference and the code: what
they say about installing AgentCake. tests/test_manual_uninstall_docs.py checks what they remove,
tests/test_manual_upgrade_docs.py what they do with an AgentCake already there, and tests/manual_docs.py holds what
the three share.

    python3 -I -m unittest discover -s tests -v      (from the AgentCake folder)

The manual tells a person what INSTALL.md tells a coding agent, without the agent. Its commands have one source: the
fenced code blocks of INSTALL.md's parts that check for uv and Python, download the release, check it and install it
are, character for character, part for part and in the same order, the fenced code blocks of each manual's parts that do
so ("Before you begin", "1. Download AgentCake and check it", "2. Install AgentCake"); an inline command of those parts
that downloads, checks or installs is one of INSTALL.md's parts too, and no other line or inline command of either
manual downloads, checks or installs, and each such inline command of INSTALL.md's parts is in the manual's part
in the same place. The Chinese manual's code blocks and the commands of its tables are the English
one's, so a change to those commands fails here until both manuals follow INSTALL.md. Every price is the hosting
reference's, the server table row for row with its date, and each other cost with the product it is for. Every
`agentcake` command it shows is one the command line lists, and every one in a code block is whole, with the options and
values the command line takes, each value one that the setting accepts. The words it quotes are the command line's and
the registration card's. Every document it reads, and every link to a file of the repository, stays in the repository
without a symbolic link, and a link's file exists with the heading it names. Both READMEs' Install sections and llms.txt
point at it. An action for one case says that case in its own sentence: a saved site_url is emptied for a website that
can't run on the computer only, and AgentCake's tag goes at the end of a builder's code field only when it has none.
Step 4 names the lines that doctor leaves to the server on a computer that names one as doctor prints them.
"""
import ast
import os
import re
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import config  # noqa: E402  (needs the path above)
from agentcake.wording import raw  # noqa: E402
from cake_server import ROOT  # noqa: E402
from manual_docs import (FENCED, INLINE_CODE, MANUAL_EN, MANUAL_ZH, NAMING_ROUTES, SERVER_MD,  # noqa: E402
                         ManualDocuments, anchors, chinese_date, commands, doctor_tags, fenced, heading_starts,
                         manual_part, parts_blocks, prose_sentences, read_here, skipped_by_a_computer_that_names,
                         table_rows, whole_command, without_links)
from test_install_docs import (INLINE_COMMAND, INSTALL_MD, LINK, READMES, VERSION, code_blocks,  # noqa: E402
                               command_words, documented_commands, listed_forms, local_file, part, section, urls)

HOSTING_MD = os.path.join(ROOT, "docs", "hosting.md")
LLMS_TXT = os.path.join(ROOT, "llms.txt")
REGISTRATION_TS = os.path.join(ROOT, "web", "src", "lib", "registration.ts")  # the registration card's words

# INSTALL.md's parts with the commands that check for uv and Python, download the release, check it and install it,
# and each manual's parts that show the same commands, in the same order: (heading level, heading).
INSTALL_PARTS = ("Choose how to install on this computer", "Download the release and check it",
                 "Install AgentCake on this computer")
MANUAL_PARTS = {MANUAL_EN: (("##", "Before you begin"), ("###", "1. Download AgentCake and check it"),
                            ("###", "2. Install AgentCake")),
                MANUAL_ZH: (("##", "开始之前"), ("###", "1. 下载并校验 AgentCake"), ("###", "2. 安装 AgentCake"))}
# A command that downloads, checks a download or installs, anywhere in a line, its name alone or after its folder
# (/usr/bin/curl), with any words between a package manager and its install, options and subcommands alike, and any
# run of spaces between them, as the shell takes them (apt-get -y install, uv  --offline tool install): only
# MANUAL_PARTS show one, and only INSTALL.md's.
FETCH_CHECK_INSTALL = re.compile(r"(?:^|[\s;&|(/])(?:curl|wget|shasum|sha256sum|"
                                 r"(?:brew|uv|pip3?|apt(?:-get)?)(?:\s+[^\s;&|]+)*?\s+install)\s")
# The server table's header in the hosting reference and in each manual, and the columns the manual shows of it.
HOSTING_HEADER = "| Provider | Plan | CPU | Memory | Price per month |"
MANUAL_HEADERS = {MANUAL_EN: "| Provider | Plan | Price per month |", MANUAL_ZH: "| 服务商 | 方案 | 每月价格 |"}
SHOWN_COLUMNS = (0, 1, 4)  # provider, plan, price
PRICE_DATE = re.compile(r"on ([A-Z][a-z]+ \d{1,2}, \d{4})\.")  # "... public price list on November 20, 2026."
MONEY = re.compile(r"[$€]\d+(?:\.\d+)?")
LATIN_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]*")  # a plan's names, which its translation keeps: "CPX02", "IPv4"
URL_ENDS = ".,;:)。，；：）"  # a URL written into a sentence does not run into its punctuation
# The words each manual quotes from what the command line prints (data/copy.en.json): doctor's line for a visit, its
# line for your own website and the header of that website's lines, and its last line when no check failed; what
# `start` says when the server is slow, when it is still starting at the end of the wait, when it does not come up and
# when an AgentCake answers already, what `status` says when it does not run, and the two things that `stop` says
# once it is done.
QUOTED = {"doctor_visit": "Visit received", "doctor_site_none": "Your own website",
          "doctor_site_header": "Your own website",
          "doctor_all_passed": "All checks passed", "did_not_start": "did not come up",
          "start_slow": "is taking longer than usual to start", "start_still_starting": "is still starting",
          "already_running": "already running", "not_running": "is not running", "stopped": "stopped",
          "was_not_running": "was not running"}
# The registration card's words each manual quotes: its button, what it says when nothing could be sent, and the
# button that then lets you in.
CARD_WORDS = ("Register and continue", "Registration not sent", "Continue")
# What INSTALL.md and the English manual say word for word about a computer whose website sends its visits to
# AgentCake on a server: the settings that it copies from the server, which end its trial (a paragraph and its
# commands); the server's secret for the middleware; the lines of doctor that step 4 reads there. Each paragraph to
# its end, so a sentence added after the words that close it is compared too; its words in any line wrap.
SERVER_STEPS = re.compile(r"^If\sAgentCake\sruns\son\sa\sserver,\s(?:first\scopy\sthe\sserver's\ssettings\s"
                          r".*?for\sthe\ssubdomain\soption\sonly:\n(?:\n```sh\n[^`]*```\n)+"
                          r"|the\smiddleware\sneeds\sthe\sserver's\ssecret.*?commit\sthe\ssecret\."
                          r"[^\n]*(?:\n[^\n]+)*"
                          r"|the\sfirst\s\w+\slines\sof\sstep\s4's\s.*?checks\sthe\stoken\sitself\."
                          r"[^\n]*(?:\n[^\n]+)*)", re.M | re.S)
# Step 4's sentence on the lines of AgentCake itself that doctor leaves to the server (SKIP) on a computer that names
# one, in English and in Chinese: how many come first, then in quotes the last of those and each later one.
SKIP_SENTENCE = {"en": re.compile(r"the\sfirst\s(\w+)\slines\sof\sstep\s4's\s`agentcake\sdoctor`,\sdown\sto\s(.*?)"
                                  r"\ssay\sSKIP:", re.S),
                 "zh": re.compile(r"`agentcake doctor` 输出的前(.)行（到 (.*?)会显示 SKIP：")}
COUNT_WORDS = {"en": ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine"), "zh": "一二三四五六七八九"}
# The Chinese manual's paragraph that copies the server's settings, with its commands.
ZH_COPY = re.compile(r"^如果 AgentCake 运行在服务器上，请先把服务器的设置复制.*?第二条只用于子域名方式：\n"
                     r"(?:\n```sh\n[^`]*```\n)+", re.M | re.S)
SITE_SETUP_PY = os.path.join(ROOT, "agentcake", "site_setup.py")
# How the hosting reference's billing of a plan reads in the Chinese manual.
BILLED_ZH = {"billed yearly": "按年付费", "billed monthly": "按月付费"}


class ManualInstallDocuments(ManualDocuments):
    """What a person reads to install AgentCake by hand says what INSTALL.md and the code do."""

    def install_blocks(self):
        return parts_blocks(self.install, [("###", name) for name in INSTALL_PARTS])

    # ---------------------------------------------------------------------------------------- one source of commands
    def test_the_manuals_download_check_and_install_with_install_mds_commands(self):
        for path, markdown in self.manuals.items():
            for (level, name), install_part in zip(MANUAL_PARTS[path], INSTALL_PARTS, strict=True):
                with self.subTest(manual=os.path.relpath(path, ROOT), part=name):
                    expected = fenced(part(self.install, install_part))
                    self.assertTrue(expected)
                    self.assertEqual(fenced(manual_part(markdown, level, name)), expected)

    def test_the_inline_commands_of_those_parts_that_download_check_or_install_are_install_mds(self):
        """Part for part: an inline command of a manual's part that downloads, checks or installs, or runs `agentcake`,
        is one of the commands of INSTALL.md's part in the same place, in a code block or inline; and each such inline
        command of INSTALL.md's part is one of the manual's part, the same way."""
        def shown(markdown):
            return ([line for block in code_blocks(markdown) for line in block]
                    + INLINE_CODE.findall(FENCED.sub("", markdown)))

        def inline_commands(markdown):
            return [code for code in INLINE_CODE.findall(FENCED.sub("", markdown))
                    if FETCH_CHECK_INSTALL.search(code) or INLINE_COMMAND.fullmatch(f"`{code}`")]

        for path, markdown in self.manuals.items():
            found = []
            for (level, name), install_part in zip(MANUAL_PARTS[path], INSTALL_PARTS, strict=True):
                theirs, mine = part(self.install, install_part), manual_part(markdown, level, name)
                ours = inline_commands(mine)
                found += ours
                with self.subTest(manual=os.path.relpath(path, ROOT), part=name):
                    self.assertEqual([code for code in ours if code not in shown(theirs)], [])
                    self.assertEqual([code for code in inline_commands(theirs) if code not in shown(mine)], [])
            self.assertTrue([code for code in found if FETCH_CHECK_INSTALL.search(code)], path)  # `brew install uv`
            self.assertTrue([code for code in found if code.startswith("agentcake ")], path)  # `agentcake --version`

    def test_those_parts_come_in_the_order_of_install_mds(self):
        texts = {INSTALL_MD: (self.install, [("###", name) for name in INSTALL_PARTS]),
                 **{path: (self.manuals[path], parts) for path, parts in MANUAL_PARTS.items()}}
        for path, (markdown, parts) in texts.items():
            starts = heading_starts(markdown, parts)
            self.assertEqual(starts, sorted(starts), os.path.relpath(path, ROOT))

    def test_no_other_part_of_the_manuals_downloads_checks_or_installs(self):
        for path, markdown in self.manuals.items():
            rest = markdown
            for level, name in MANUAL_PARTS[path]:
                rest = rest.replace(manual_part(rest, level, name), "\n")
            lines = commands(rest) + INLINE_CODE.findall(FENCED.sub("", rest))
            self.assertTrue(lines)
            self.assertEqual([line for line in lines if FETCH_CHECK_INSTALL.search(line)], [],
                             os.path.relpath(path, ROOT))

    def test_a_command_that_differs_from_install_mds_by_one_character_is_found(self):
        parts = MANUAL_PARTS[MANUAL_EN]
        first = parts_blocks(self.en, parts)[0]
        command = first.splitlines()[1]
        other = command[:-1] + ("_" if command[-1] != "_" else "-")
        changed = self.en.replace(first, first.replace(command, other, 1), 1)
        self.assertNotEqual(changed, self.en)
        self.assertNotEqual(parts_blocks(changed, parts), self.install_blocks())

    def test_the_chinese_manual_shows_the_english_ones_code_blocks(self):
        self.assertTrue(fenced(self.en))
        self.assertEqual(fenced(self.zh), fenced(self.en))

    def test_the_chinese_tables_show_the_english_ones_commands_row_for_row(self):
        def table_code(markdown):
            return [INLINE_CODE.findall(line) for line in markdown.splitlines() if line.startswith("|") and "`" in line]
        self.assertTrue(table_code(self.en))
        self.assertEqual(table_code(self.zh), table_code(self.en))

    def test_the_manuals_name_this_release_only(self):
        for path, markdown in self.manuals.items():
            self.assertEqual(set(VERSION.findall(markdown)), {self.version}, os.path.relpath(path, ROOT))

    # ---------------------------------------------------------------------------------------- costs
    def test_the_server_prices_are_the_hosting_references_with_its_date(self):
        servers = section(read_here(HOSTING_MD), "Server costs")
        rows = table_rows(servers, HOSTING_HEADER)
        date, = PRICE_DATE.findall(servers)
        self.assertTrue(rows)
        for path, markdown in self.manuals.items():
            with self.subTest(manual=os.path.relpath(path, ROOT)):
                shown = table_rows(markdown, MANUAL_HEADERS[path])
                if path == MANUAL_EN:
                    self.assertEqual(shown, [[row[column] for column in SHOWN_COLUMNS] for row in rows])
                else:  # the translation keeps each provider and price, and the names in each plan
                    self.assertEqual([[provider, price] for provider, _, price in shown],
                                     [[row[0], row[4]] for row in rows])
                    for (_, plan, _), row in zip(shown, rows):
                        names = set(LATIN_WORD.findall(plan))
                        self.assertTrue(names, plan)
                        self.assertLessEqual(names, set(LATIN_WORD.findall(row[1])), plan)
                self.assertIn(date if path == MANUAL_EN else chinese_date(date), markdown)
                self.assertTrue([target for target in LINK.findall(markdown)
                                 if target.endswith("hosting.md#server-costs")], "the prices name their source")

    def test_every_price_given_is_one_of_the_hosting_reference(self):
        hosting = read_here(HOSTING_MD)
        known = set(MONEY.findall(section(hosting, "What AgentCake costs") + section(hosting, "Server costs")))
        for path, markdown in self.manuals.items():
            given = set(MONEY.findall(markdown))
            self.assertTrue(given)
            self.assertLessEqual(given, known, os.path.relpath(path, ROOT))

    def test_the_other_costs_name_the_product_that_the_hosting_reference_gives_them(self):
        costs = section(read_here(HOSTING_MD), "What AgentCake costs")
        costs = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", costs)  # each link's text, without its address
        domain, = [line for line in costs.splitlines() if line.startswith("| New .com domain |")]
        month, = MONEY.findall(domain.split("|")[2])
        registrar, year = re.fullmatch(r".* from (.+?) costs (\$[\d.]+) a year\. \|", domain).groups()
        upgrades = re.findall(r"(\$\d+) a month on (\S+?)(?= and |\.\s|\.$)", costs)
        self.assertEqual(len(upgrades), 2, costs)
        low, high, billed = re.search(r"^\| Platform plan upgrade \| (\$\d+) to (\$\d+), (billed \w+) \|", costs,
                                      re.M).groups()
        en, zh = " ".join(self.en.split()), self.zh
        self.assertIn(f"from {registrar} costs {year} a year, or {month} a month", en)
        self.assertIn(f"在 {registrar} 新注册一个 .com 域名，每年 {year}，即每月 {month}", zh)
        self.assertIn(f"an upgrade costs {low} to {high} a month, {billed}.", en)
        self.assertIn(f"升级每月 {low} 到 {high}，{BILLED_ZH[billed]}。", zh)
        for price, product in upgrades:
            self.assertIn(f"{price} a month on {product}", en)
            self.assertIn(f"{product} 每月 {price}", zh)

    # ---------------------------------------------------------------------------------------- the command line
    def test_every_agentcake_command_shown_is_one_the_command_line_takes(self):
        forms = listed_forms()
        for path, markdown in self.manuals.items():
            name = os.path.relpath(path, ROOT)
            pasted = set(commands(markdown))
            shown = documented_commands(markdown)
            self.assertTrue(shown, name)
            for command in shown:
                words = command_words(command)
                self.assertTrue(any(tuple(words[:len(form)]) == form for form in forms),
                                f"{name}: `{command}` is not in `agentcake help`")
                if words[:2] == ["config", "set"]:
                    self.assertIn(words[2], config.SETTABLE, command)
                if command in pasted:
                    self.assertTrue(whole_command(words), f"{name}: `{command}` is not a whole command")

    def test_what_a_computer_that_names_a_server_does_is_install_mds_word_for_word(self):
        install, manual = SERVER_STEPS.findall(self.install), SERVER_STEPS.findall(self.en)
        self.assertEqual(len(install), 3, install)
        self.assertEqual([" ".join(step.split()) for step in manual], [" ".join(step.split()) for step in install])

    def test_step_4_names_the_lines_of_doctor_that_the_server_runs(self):
        """On a computer that names a server, on either route, doctor's first lines and the ones after them that the
        server runs say SKIP: INSTALL.md and each manual say how many come first, and name the last of those and each
        later one as doctor prints them."""
        for route in NAMING_ROUTES:
            first, checks = skipped_by_a_computer_that_names(route)
            for name, markdown, language in (("INSTALL.md", self.install, "en"), ("manual", self.en, "en"),
                                             ("Chinese manual", self.zh, "zh")):
                with self.subTest(route=route, document=name):
                    (count, quoted), = SKIP_SENTENCE[language].findall(markdown)
                    self.assertEqual((count, tuple(re.findall(r'"([^"]+)"', quoted))),
                                     (COUNT_WORDS[language][first - 1], checks))

    def test_the_computer_copies_from_the_server_only_what_names_the_server(self):
        """site_key, and the settings that make the computer name its server (site_setup.names_a_server reads them):
        path_prefix, and on the subdomain route public_url, which the path option leaves empty. No document gives the
        computer a public_listen, which would open AgentCake there to the network: they only empty one from before
        (0.6.4's INSTALL.md had the computer copy the server's on the path option), as they empty an old public_url."""
        function, = (node for node in ast.parse(read_here(SITE_SETUP_PY)).body
                     if isinstance(node, ast.FunctionDef) and node.name == "names_a_server")
        naming = {node.args[0].value for node in ast.walk(function) if isinstance(node, ast.Call)
                  and getattr(node.func, "attr", "") == "get" and isinstance(node.args[0], ast.Constant)}
        self.assertEqual(naming, {"public_url", "path_prefix"})
        copies = [step for markdown in (self.install, self.en) for step in SERVER_STEPS.findall(markdown)
                  if "copy the server's settings" in " ".join(step.split())] + ZH_COPY.findall(self.zh)
        self.assertEqual(len(copies), 3, copies)  # INSTALL.md's, the English manual's, the Chinese manual's
        for copy in copies:
            settings = re.findall(r"agentcake config set (\w+)( \"\"| ' ')?", copy)  # ' ' on Windows
            self.assertEqual({name for name, empty in settings if not empty}, {"site_key"} | naming)
            self.assertEqual({name for name, empty in settings if empty}, {"public_url", "public_listen"})
        for copy in copies[:2]:
            self.assertIn("With the path option, leave `public_url` empty.", " ".join(copy.split()))
        for path, markdown in ((INSTALL_MD, self.install), *self.manuals.items()):
            shown = commands(markdown) + INLINE_CODE.findall(FENCED.sub("", markdown))
            self.assertFalse([line for line in shown if line.startswith("agentcake config set public_listen")
                              and line not in ('agentcake config set public_listen ""',
                                               "agentcake config set public_listen ' '")], os.path.relpath(path, ROOT))

    def test_an_action_for_one_case_says_its_case_in_its_own_sentence(self):
        """Emptying a saved site_url is for a website that can't run on this computer only, so the sentence that
        empties it says so itself. INSTALL.md adds AgentCake's tag at the end of a builder's code field only when it
        has none: two sentences with one condition each would both hold for a field with a tag and other code."""
        for markdown, chinese, case in ((self.install, False, "cannot run here"),
                                        (self.en, False, "can't run on your computer"), (self.zh, True, "不能在你的电脑上运行")):
            emptying = [s for _, s in prose_sentences(markdown, chinese) if 'config set site_url ""' in s]
            self.assertEqual(len(emptying), 1, emptying)
            self.assertIn(case, emptying[0])
        adding = [s for _, s in prose_sentences(self.install, False) if "on a new line at the end" in s]
        self.assertEqual(len(adding), 1, adding)
        self.assertTrue(adding[0].startswith("Otherwise, "), adding)

    def test_the_words_the_manual_quotes_are_the_command_lines(self):
        for entry, words in QUOTED.items():
            self.assertIn(words, raw(entry), entry)
            for path, markdown in self.manuals.items():  # a quote may wrap onto the next line
                self.assertIn(words, " ".join(markdown.split()), os.path.relpath(path, ROOT))

    def test_doctors_lines_begin_as_the_manual_says(self):
        tags = doctor_tags()
        for path, markdown in self.manuals.items():
            self.assertEqual(set(re.findall(r"`(\[[A-Z]+\])`", markdown)), tags, os.path.relpath(path, ROOT))

    def test_the_words_the_manual_quotes_are_the_registration_cards(self):
        card = read_here(REGISTRATION_TS)
        for words in CARD_WORDS:
            self.assertIn(f'"{words}"', card)
            for path, markdown in self.manuals.items():
                self.assertIn(words, markdown, os.path.relpath(path, ROOT))

    def test_the_local_page_is_on_the_default_port(self):
        for path, markdown in self.manuals.items():
            ports = set(re.findall(r"(?<!public_listen )127\.0\.0\.1:(\d+)", markdown))  # public_listen's isn't it
            self.assertEqual(ports, {str(config.DEFAULTS["port"])}, os.path.relpath(path, ROOT))

    # ---------------------------------------------------------------------------------------- links
    def test_links_to_files_of_the_repository_exist_with_their_headings(self):
        for path, markdown in self.manuals.items():
            for target in LINK.findall(markdown):
                with self.subTest(manual=os.path.relpath(path, ROOT), target=target):
                    file, _, fragment = target.partition("#")
                    linked = path if not file else local_file(target, path, self.repository)
                    if not linked:
                        continue  # an address outside the repository
                    linked = os.path.normpath(linked)
                    # Only the repository's own files are opened: a link that leaves it, as written or through a
                    # symbolic link, fails before any look at its file.
                    self.assertEqual(os.path.commonpath([ROOT, linked]), ROOT, f"{target} leaves the repository")
                    self.assertTrue(without_links(linked), f"{target} goes through a symbolic link")
                    self.assertTrue(os.path.exists(linked), f"{target} is missing")
                    if fragment:
                        self.assertIn(fragment, anchors(read_here(linked)))

    def test_urls_end_where_a_reader_copying_them_would_stop(self):
        for path, markdown in self.manuals.items():
            for url in urls(markdown):
                self.assertNotIn(url[-1], URL_ENDS, f"{os.path.relpath(path, ROOT)}: {url}")

    def test_each_manual_links_to_the_other(self):
        for path, other in ((MANUAL_EN, MANUAL_ZH), (MANUAL_ZH, MANUAL_EN)):
            targets = {local_file(target, path, self.repository) for target in LINK.findall(read_here(path))}
            self.assertIn(other, targets, os.path.relpath(path, ROOT))

    def test_each_readmes_install_section_points_at_its_manual_and_at_server_md(self):
        for path, heading, chinese in READMES:
            with self.subTest(readme=os.path.relpath(path, ROOT)):
                install = section(read_here(path), heading)
                targets = {local_file(target, path, self.repository) for target in LINK.findall(install)}
                self.assertIn(MANUAL_ZH if chinese else MANUAL_EN, targets)
                self.assertIn(SERVER_MD, targets)

    def test_llms_txt_lists_the_manual_at_this_release(self):
        address = f"https://raw.githubusercontent.com/{self.repository}/{self.tag}/docs/manual-install.md"
        self.assertIn(f"]({address})", read_here(LLMS_TXT))


if __name__ == "__main__":
    unittest.main()
