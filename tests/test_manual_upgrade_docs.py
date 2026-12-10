"""What docs/manual-install.md, its Chinese translation and INSTALL.md do with an AgentCake that is already there:
installed, running, or only its data folder, kept by an uninstall. tests/manual_docs.py holds what this module shares
with tests/test_manual_install_docs.py and tests/test_manual_uninstall_docs.py.

    python3 -I -m unittest discover -s tests -v      (from the AgentCake folder)

A version is changed one way only, by Upgrade AgentCake, which copies the data folder before a new release opens it:
the new release brings the database up to date, and the copy is the way back. So an AgentCake already on the computer
is left as it is only at this guide's version, which its command shows with `--version` before anything is
downloaded, and that command is `agentcake` from then on; an older one is upgraded, a newer one follows its own guide.
The reader's data folder is one folder, `~/.cake` or CAKE_HOME's. `agentcake status` and `agentcake start` ask
whichever AgentCake answers on the port, a server's through an SSH tunnel too, so its `"home"` tells another AgentCake
before its version is read and before anything is stopped, copied or deleted. A data folder that an uninstall kept is
copied the same way before the first start. The upgrade stops AgentCake until `stop` says that it stopped, whatever one
release's `stop` says on the way, then copies the reader's data folder into a new folder, then installs the new
release, and starts it again only if it stopped it. tests/test_server_upgrade_docs.py holds the test of SERVER.md's
systemd upgrade.
"""
import os
import posixpath
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import paths  # noqa: E402  (needs the path above)
from cake_server import ROOT  # noqa: E402
from manual_docs import (MANUAL_EN, MANUAL_ZH, ManualDocuments, default_data_folder, numbered_steps,  # noqa: E402
                         paragraphs, position, prose_sentences, shown_in_order, whole_steps)
from test_install_docs import INSTALL_MD, part, section  # noqa: E402
from test_manual_uninstall_docs import DESTRUCTIVE  # noqa: E402

# How INSTALL.md and the English manual (False), and the Chinese manual (True), say that AgentCake is already on
# the computer, skip, install, compare a version with another one, name an older and a newer version, and say not.
ALREADY_THERE = {
    False: {"already": re.compile(r"\bAgentCake is already (?:installed|on (?:this|your) computer)\b"),
            "skip": re.compile(r"\b[Ss]kip\b"), "install": re.compile(r"\b[Ii]nstall"),
            "compared": re.compile(r"\b(?:older|newer|later|latest|earlier|higher|lower|above|below)\b"),
            "older": "older version", "newer": "newer version",
            "negation": re.compile(r"\b(?:not|never|no|unless)\b|n't\b", re.I)},
    True: {"already": re.compile(r"已经(?:装了|安装了?) ?AgentCake"), "skip": re.compile("跳过"),
           "install": re.compile("安装"), "compared": re.compile("[新旧高低]|以上|以后|最"),
           "older": "更旧", "newer": "更新", "negation": re.compile("不|别|勿|无须|无需|除非")}}
# Each manual's section that sends the reader to SERVER.md, its words for the release archive of step 1, and its link
# to step 1: a reader who skipped step 1 downloads the archive there.
ARCHIVE = {MANUAL_EN: ("Record the visits of a public website", "release archive",
                       "](#1-download-agentcake-and-check-it)"),
           MANUAL_ZH: ("记录公开网站的访问", "发行版压缩包", "](#1-下载并校验-agentcake)")}
# How each document names the reader's data folder, the one that AgentCake uses: one folder, `~/.cake`, or CAKE_HOME's
# when it is set (paths.home), never "neither this one nor that one".
YOUR_FOLDER = {INSTALL_MD: "AgentCake's data folder is `{}`, or the folder that `CAKE_HOME` names if it is set.",
               MANUAL_EN: "Your data folder is `{}`, or the folder in `CAKE_HOME` if you set one.",
               MANUAL_ZH: "你的数据文件夹是 `{}`；如果你设置过 `CAKE_HOME`，就是 `CAKE_HOME` 指定的文件夹。"}
# How each manual says that `agentcake status` writes that folder in full (paths.home expands ~), so that a reader can
# match its `"home"` with `~/.cake`: status writes JSON, which doubles each \ of a Windows path.
FULL_PATH = {MANUAL_EN: "`agentcake status` shows it in full, such as `/Users/<name>/.cake` on macOS, "
                        "`/home/<name>/.cake` on Linux, or `C:\\\\Users\\\\<name>\\\\.cake` on Windows, where it writes "
                        "each `\\` twice.",
             MANUAL_ZH: "`agentcake status` 会显示完整路径，例如 macOS 上的 `/Users/<name>/.cake`，Linux 上的 "
                        "`/home/<name>/.cake`，Windows 上的 `C:\\\\Users\\\\<name>\\\\.cake`（每个 `\\` 都显示两次）。"}
# How each document says that `agentcake status` names another folder: another AgentCake answers on the port.
ANOTHER = {INSTALL_MD: "If `agentcake status` shows another folder as its `\"home\"`, another AgentCake answers on "
                       "port 7878",
           MANUAL_EN: "If `agentcake status` shows another folder as its `\"home\"`, another AgentCake answers on its "
                      "port",
           MANUAL_ZH: "如果 `agentcake status` 显示的 `\"home\"` 是另一个文件夹，说明在 AgentCake 的端口上响应的是另一个 "
                      "AgentCake"}
# How each document reads the version of an AgentCake already running only when its `"home"` is the reader's data
# folder: a server's through a tunnel may be older too, and is closed instead.
OWN_VERSION = {INSTALL_MD: "If its `\"home\"` is this data folder, make sure that its `\"version\"` is",
               MANUAL_EN: "If it shows your data folder and an older version,",
               MANUAL_ZH: "如果 `agentcake status` 显示的是你的数据文件夹，而版本更旧，"}
# How each manual's upgrade and uninstall skip the stop when `agentcake status` says that AgentCake is not running.
NOT_RUNNING = {MANUAL_EN: "If it says that AgentCake is not running,", MANUAL_ZH: "如果它提示 AgentCake `is not running`，"}
# How each manual says that a start, an upgrade or an uninstall needs AgentCake on the computer to be the reader's
# own, and how it ends an AgentCake that still answers after a stop: AgentCake does not run again after a restart
# until it is started.
UNTIL_RESTART = {MANUAL_EN: "It runs until you stop it or restart your computer.",
                 MANUAL_ZH: "它会一直运行，直到你停止它或重启电脑。"}
RESTART_COMPUTER = {MANUAL_EN: "If it still shows AgentCake's details, restart your computer, and then run "
                               "`agentcake status` again.",
                    MANUAL_ZH: "如果它仍然显示 AgentCake 的信息，请重启电脑，然后再运行一次 `agentcake status`。"}
# How each document says, before it compares any version, what `agentcake` stands for from then on: the command of the
# AgentCake already there, which keeps its path through Upgrade AgentCake too.
STANDS_FOR = {INSTALL_MD: "From here on, `agentcake` in a command stands for that full command.",
              MANUAL_EN: "Use that command wherever this guide says `agentcake`.",
              MANUAL_ZH: "本指南中凡是写着 `agentcake` 的地方，都改用这个命令。"}
# Each manual's uninstall on the computer (its section and part), and the words of a sentence that names CAKE_HOME
# there or in the upgrade: only as the reader's own setting, never as the folder that another AgentCake reported.
UNINSTALL = {MANUAL_EN: ("Uninstall AgentCake", "On your computer"), MANUAL_ZH: ("卸载 AgentCake", "在你的电脑上")}
YOU_SET = {MANUAL_EN: "you set", MANUAL_ZH: "你设置过"}
# How the one sentence that skips the installation begins: its condition, which names this guide's version.
AFFIRMATIVE = {False: "If it prints `agentcake {}`,", True: "如果它显示 `agentcake {}`，"}
# Where each document sends an older AgentCake: the English manual's Upgrade AgentCake, or the Chinese one's.
UPGRADE_LINK = {INSTALL_MD: "](docs/manual-install.md#upgrade-agentcake)", MANUAL_EN: "](#upgrade-agentcake)",
                MANUAL_ZH: "](#升级-agentcake)"}
# Where each document installs AgentCake: from the heading of that part to the heading of the step that starts it.
INSTALL_PART = {INSTALL_MD: ("## Step 5. Install\n", "### Start AgentCake on this computer\n"),
                MANUAL_EN: ("## Install AgentCake on your computer\n", "### 3. Start AgentCake\n"),
                MANUAL_ZH: ("## 在电脑上安装 AgentCake\n", "### 3. 启动 AgentCake\n")}
# INSTALL.md's table of what each setup option does on this computer, and how its version check begins: only an
# option that installs AgentCake there looks at the one already there.
SETUP_TABLE = "| Setup option | Install on this computer | Start on this computer |"
SCOPE = "If your setup option installs AgentCake on this computer"
DOWNLOAD = "releases/download/"  # in each document's first command that downloads the release
FIRST_START = "```sh\nagentcake start\n```"  # each document's first start of AgentCake on the computer
# Each manual's section that upgrades AgentCake, and the words of its step that installs the new release.
UPGRADE = {MANUAL_EN: ("Upgrade AgentCake", "Install the new release."),
           MANUAL_ZH: ("升级 AgentCake", "安装新版本。")}
# The steps of Upgrade AgentCake that each document names for an older AgentCake already running: "as steps 3, 4 and 6
# of [Upgrade AgentCake](docs/manual-install.md#upgrade-agentcake) say", "做法见[升级 AgentCake](#升级-agentcake)的第 3、4
# 和 6 步"; and how it sends a newer one to its own guide.
STEPS_NAMED = {INSTALL_MD: re.compile(r"\bsteps (\d+(?:, \d+)*,? and \d+) of \[Upgrade AgentCake\]"
                                      r"\(docs/manual-install\.md#upgrade-agentcake\)"),
               MANUAL_EN: re.compile(r"\bsteps (\d+(?:, \d+)*,? and \d+) of \[Upgrade AgentCake\]"
                                     r"\(#upgrade-agentcake\)"),
               MANUAL_ZH: re.compile(r"\[升级 AgentCake\]\(#升级-agentcake\)的第 (\d+(?:、\d+)* 和 \d+) 步")}
NEWER = {INSTALL_MD: r"\bnewer\b[^.]*\bguide of that version\b", MANUAL_EN: r"\bnewer\b[^.]*\bguide of that version\b",
         MANUAL_ZH: r"版本更新[^。]*那个版本的指南"}
# The step of Upgrade AgentCake that a manual's link enters it at: "... from its step 2", "……，从那里的第 2 步开始".
ENTRY = {MANUAL_EN: re.compile(r"\(#upgrade-agentcake\) from its step (\d+)"),
         MANUAL_ZH: re.compile(r"\(#升级-agentcake\)，从那里的第 (\d+) 步开始")}
# Each document's words for an older version of AgentCake, and its link to Upgrade AgentCake.
OLDER = {INSTALL_MD: ("older version", "](docs/manual-install.md#upgrade-agentcake)"),
         MANUAL_EN: ("older version", "](#upgrade-agentcake)"), MANUAL_ZH: ("版本更旧", "](#升级-agentcake)")}
# Each document's words for `agentcake start` finding an AgentCake on its port, and for the tunnel to a server.
RUNNING = {INSTALL_MD: ("AgentCake is already running", "SSH tunnel"),
           MANUAL_EN: ("AgentCake is already running", "SSH tunnel"),
           MANUAL_ZH: ("AgentCake `already running`", "SSH 隧道")}
# Each document's words for a data folder that an uninstall kept, for the step of Upgrade AgentCake that copies it,
# and for when: before AgentCake first starts.
KEPT = {INSTALL_MD: ("isn't installed but its data folder is", "step {}", "before AgentCake starts"),
        MANUAL_EN: ("kept its data folder", "step {}", "before you start AgentCake"),
        MANUAL_ZH: ("保留了它的数据文件夹", "第 {} 步", "在启动 AgentCake 之前")}
# What each manual says after an `agentcake stop` that said neither of the two things it says once it is done.
STOPPED = {MANUAL_EN: ("anything other than that AgentCake stopped or was not running", "do what it says"),
           MANUAL_ZH: ("既不是 AgentCake `stopped`，也不是 AgentCake `was not running`", "照它说的做")}
# The condition that the upgrade starts AgentCake again on: the reader stopped it in the stop step.
RESTART = {MANUAL_EN: "If you stopped AgentCake in step {},", MANUAL_ZH: "如果你在第 {} 步停止了 AgentCake，"}


def upgrade_steps(markdown, heading):
    """The numbered steps of a manual's Upgrade AgentCake, and the numbers of the step that stops AgentCake and of
    the one that copies its data folder."""
    steps = numbered_steps(section(markdown, heading))
    stop, = [number for number, step in enumerate(steps, 1) if "`agentcake stop`" in step]
    copy, = [number for number, step in enumerate(steps, 1) if "`cp -R " in step]
    return steps, stop, copy


class ManualUpgradeDocuments(ManualDocuments):
    """An AgentCake already there changes version one way only: by Upgrade AgentCake, with its copy of the data."""

    def test_an_agentcake_already_there_is_skipped_only_at_this_guides_version(self):
        """INSTALL.md and each manual have one paragraph for an AgentCake already on the computer, before the release
        is downloaded; INSTALL.md's comes after its table of setup options, for those that install AgentCake on
        this computer. It runs `agentcake --version`, and names the one-file version's command, before the one
        sentence of the installing part that skips: if what it prints is this guide's version, skip the
        installation. Before that sentence, and so before any version is compared, it says that this command stands
        for `agentcake` from then on, whatever the version: an older one keeps its command through Upgrade AgentCake
        (round 8 of the review: said only for this guide's version, the upgraded one had no command). The skipping
        sentence compares with no other version and says no "not". An older version is upgraded as Upgrade AgentCake
        says, and a newer one follows its own guide. No other sentence skips an installation, and each manual's step
        that uses the release archive of the skipped step 1 links to it."""
        for path, markdown in ((INSTALL_MD, self.install), *self.manuals.items()):
            chinese, where = path == MANUAL_ZH, os.path.relpath(path, ROOT)
            words = ALREADY_THERE[chinese]
            found = prose_sentences(markdown, chinese)
            there = {number for number, sentence in found if words["already"].search(sentence)}
            self.assertEqual(len(there), 1, where)
            paragraph = [sentence for number, sentence in found if number in there]
            start, end = INSTALL_PART[path]
            installing = prose_sentences(markdown[markdown.index(start):markdown.index(end)], chinese)
            skips = [sentence for _, sentence in installing if words["skip"].search(sentence)]
            self.assertEqual(len(skips), 1, (where, skips))
            self.assertIn(skips[0], paragraph, where)
            self.assertIn("`agentcake --version`", " ".join(paragraph[:paragraph.index(skips[0])]), where)
            self.assertTrue(skips[0].startswith(AFFIRMATIVE[chinese].format(self.version)), (where, skips[0]))
            self.assertNotRegex(skips[0], words["compared"], where)
            self.assertNotRegex(skips[0], words["negation"], where)
            self.assertIn(STANDS_FOR[path], paragraph[:paragraph.index(skips[0])], where)
            self.assertIn("agentcake.pyz", " ".join(paragraph[:paragraph.index(skips[0])]), where)
            if path in ARCHIVE:
                heading, archive, link = ARCHIVE[path]
                uses = [s for _, s in prose_sentences(section(markdown, heading), chinese) if archive in s]
                self.assertTrue(uses and all(link in s for s in uses), (where, uses))
            self.assertTrue([s for s in paragraph if words["older"] in s and UPGRADE_LINK[path] in s], where)
            self.assertTrue([s for s in paragraph if words["newer"] in s], where)
            self.assertEqual([s for number, s in found if number not in there and words["skip"].search(s)
                              and words["install"].search(s)], [], where)
            self.assertLess(position(markdown, paragraph[0]), markdown.index(DOWNLOAD), where)
            if path == INSTALL_MD:
                self.assertGreater(position(markdown, paragraph[0]), markdown.index(SETUP_TABLE))
                self.assertTrue(paragraph[0].startswith(SCOPE), paragraph[0])

    def test_an_agentcake_already_running_is_told_by_its_data_folder_before_its_version(self):
        """`agentcake start` says that AgentCake is already running for any AgentCake that answers on its port, a
        server's through the SSH tunnel to its dashboard too: start_command.start asks running(), which names no data
        folder. So where INSTALL.md and each manual start AgentCake on the computer, they name the reader's data
        folder, and `agentcake status` first tells by its `"home"` whether another AgentCake answers, and only then by
        its version whether it is older, a version read only when that `"home"` is the reader's data folder: a
        server's through the tunnel may be older too, and is closed instead (round 8 of the review). INSTALL.md asks
        the site owner to close the other AgentCake. Each manual says that `agentcake status` writes the data folder in
        full, as the health answer's `"home"` is paths.home(), with ~ expanded: a reader compares it with `~/.cake`."""
        for path, markdown in ((INSTALL_MD, self.install), *self.manuals.items()):
            (running, tunnel), (older, link), where = RUNNING[path], OLDER[path], os.path.relpath(path, ROOT)
            found = [text for text in paragraphs(markdown) if running in text]
            self.assertEqual(len(found), 1, (where, found))
            paragraph, = found
            yours, another = YOUR_FOLDER[path].format(default_data_folder()), ANOTHER[path]
            for words in ("`agentcake status`", yours, another, tunnel):
                self.assertIn(words, paragraph, where)
            home = paragraph.index(another)
            self.assertLess(paragraph.index(yours), home, where)
            if path in FULL_PATH:
                self.assertIn(FULL_PATH[path], paragraph, where)
                self.assertLess(paragraph.index(yours), paragraph.index(FULL_PATH[path]), where)
                self.assertLess(paragraph.index(FULL_PATH[path]), home, where)
            self.assertIn(older, paragraph[home:], where)  # the folder first, then the version
            self.assertIn(OWN_VERSION[path], paragraph[home:], where)
            own = paragraph.index(OWN_VERSION[path], home)  # the version of the reader's own data folder only
            self.assertLessEqual(own, paragraph.index(older, home), where)
            if path == INSTALL_MD:
                self.assertIn("**ASK**", paragraph[home:paragraph.index(older, home)])
            self.assertIn(link, paragraph[paragraph.index(older, home):], where)
        scratch = tempfile.mkdtemp(prefix="cake-test-home-")
        self.addCleanup(shutil.rmtree, scratch, True)
        with mock.patch.dict(os.environ, {"HOME": scratch, "USERPROFILE": scratch, "CAKE_HOME": "~/.cake"}):
            shown = paths.home()  # what `agentcake status` shows as `"home"` (api/health.py)
        # ~ expanded to the folder HOME names, whose own path may hold a ~ (Windows' short names, such as RUNNER~1)
        self.assertEqual(shown, os.path.join(scratch, ".cake"))

    def test_a_different_version_already_running_is_upgraded_with_its_backup_before_it_starts(self):
        """The paragraph of INSTALL.md and of each manual for an AgentCake already running when it starts checks its
        version. An older one is upgraded by the steps of Upgrade AgentCake that it names, in INSTALL.md after the site
        owner says yes: the first stops AgentCake, the data folder is copied before AgentCake starts again, and the
        install step is not one of them, as this release is installed by then. The paragraph stops and starts nothing
        of its own, and a newer version follows its own guide."""
        for path, markdown in ((INSTALL_MD, self.install), *self.manuals.items()):
            where, manual = os.path.relpath(path, ROOT), MANUAL_ZH if path == MANUAL_ZH else MANUAL_EN
            paragraph, = [text for text in paragraphs(markdown) if RUNNING[path][0] in text]
            named = STEPS_NAMED[path].findall(paragraph)
            self.assertEqual(len(named), 1, (where, paragraph))
            if path == INSTALL_MD:
                at = STEPS_NAMED[path].search(paragraph).start()
                self.assertIn("**ASK**", paragraph[paragraph.rfind(". ", 0, at):at])  # in the sentence naming the steps
                self.assertIn(f'`"version"` is `{self.version}`', paragraph)
            numbers = [int(number) for number in re.findall(r"\d+", named[0])]
            steps = numbered_steps(section(self.manuals[manual], UPGRADE[manual][0]))
            self.assertEqual(numbers, sorted(set(numbers)), where)
            self.assertLessEqual(numbers[-1], len(steps), (where, numbers))
            followed = [steps[number - 1] for number in numbers]
            self.assertIn("`agentcake stop`", followed[0], where)
            copies = [index for index, step in enumerate(followed) if "`cp -R " in step]
            starts = [index for index, step in enumerate(followed) if "`agentcake start`" in step]
            self.assertTrue(copies and starts and copies[0] < starts[0], (where, numbers))
            self.assertEqual([step for step in followed if UPGRADE[manual][1] in step], [], (where, numbers))
            self.assertNotRegex(paragraph, r"`agentcake (?:stop|start)`", where)
            self.assertRegex(paragraph, NEWER[path], where)

    def test_a_data_folder_kept_by_an_uninstall_is_copied_before_the_first_start(self):
        """An uninstall may keep the data folder for a later install. Then no AgentCake shows its version, and the new
        release would bring the database up to date at its first start, with no way back. INSTALL.md and each manual
        say to copy that folder before AgentCake starts, by the copy step of Upgrade AgentCake, before their first
        `agentcake start`; INSTALL.md asks the site owner first."""
        for path, markdown in ((INSTALL_MD, self.install), *self.manuals.items()):
            (kept, step, before), where = KEPT[path], os.path.relpath(path, ROOT)
            manual = MANUAL_ZH if path == MANUAL_ZH else MANUAL_EN
            _, _, copy = upgrade_steps(self.manuals[manual], UPGRADE[manual][0])
            found = [sentence for _, sentence in prose_sentences(markdown, path == MANUAL_ZH) if kept in sentence]
            self.assertEqual(len(found), 1, (where, found))
            sentence, = found
            self.assertIn(UPGRADE_LINK[path], sentence, where)
            self.assertIn(step.format(copy), sentence, where)
            self.assertIn(before, sentence, where)
            self.assertLess(position(markdown, sentence), markdown.index(FIRST_START), where)
            if path == INSTALL_MD:
                self.assertIn("**ASK**", sentence)

    def test_the_upgrade_and_the_uninstall_tell_another_agentcake_by_the_readers_data_folder_before_a_stop(self):
        """`agentcake status` asks whichever AgentCake answers on the port, while `agentcake stop` ends the process of
        the pid file in the data folder of the reader's own settings. So each manual's upgrade and uninstall on the
        computer name the reader's data folder in their first step that runs `agentcake status`, say that status
        writes it in full, and tell another AgentCake there by its `"home"`, before anything is stopped. Only after
        that sentence, once the reader closed the other AgentCake and ran `agentcake status` again, do they skip the
        stop when AgentCake is not running: read before it, the skip was behind a reader who closed a tunnel, who then
        stopped with the older release, whose stop signals the pid file's process unchecked, maybe another program's
        after a restart (round 8 of the review). A sentence of theirs names CAKE_HOME only as the reader's own
        setting, never to switch to the folder of an AgentCake that answered, and their one step that copies or
        deletes the data folder names CAKE_HOME's."""
        default = default_data_folder()
        for path, markdown in self.manuals.items():
            where, (uninstall, computer) = os.path.relpath(path, ROOT), UNINSTALL[path]
            yours, another = YOUR_FOLDER[path].format(default), ANOTHER[path]
            for found in (whole_steps(section(markdown, UPGRADE[path][0])),
                          whole_steps(part(section(markdown, uninstall), computer))):
                steps = [" ".join(step.split()) for step in found]
                status = [index for index, step in enumerate(steps) if "`agentcake status`" in step][0]
                stop = [index for index, step in enumerate(steps) if "agentcake stop" in step][0]
                self.assertIn(yours, steps[status], where)
                self.assertIn(another, steps[status], where)
                for words in (FULL_PATH[path], NOT_RUNNING[path]):
                    self.assertIn(words, steps[status], where)
                self.assertLess(steps[status].index(yours), steps[status].index(FULL_PATH[path]), where)
                self.assertLess(steps[status].index(FULL_PATH[path]), steps[status].index(another), where)
                skip = steps[status].index(NOT_RUNNING[path])  # the first time that step says "not running"
                self.assertLess(steps[status].index(another), skip, where)
                self.assertLessEqual(status, stop, where)
                if status == stop:
                    self.assertLess(skip, steps[status].index("agentcake stop"), where)
                folder = [step for step in steps if f"`cp -R {default} " in step or f"rm -rf {default}" in step]
                self.assertEqual(len(folder), 1, where)
                self.assertIn("`CAKE_HOME`", folder[0], where)
                named = [s for _, s in prose_sentences("\n\n".join(steps), path == MANUAL_ZH) if "CAKE_HOME" in s]
                self.assertTrue(named, where)
                self.assertEqual([s for s in named if YOU_SET[path] not in s], [], where)

    def test_every_older_version_is_upgraded_by_upgrade_agentcake(self):
        """Wherever INSTALL.md or a manual, outside Upgrade AgentCake itself, finds an older version of AgentCake,
        that paragraph links to Upgrade AgentCake, and a link of a manual that names the step to begin at names one
        no later than the stop step: a version is changed one way only, with its backup."""
        for path, markdown in ((INSTALL_MD, self.install), *self.manuals.items()):
            older, link = OLDER[path]
            if path in UPGRADE:
                _, stop, _ = upgrade_steps(markdown, UPGRADE[path][0])
                entries = [int(number) for number in ENTRY[path].findall(" ".join(markdown.split()))]
                self.assertEqual([number for number in entries if number > stop], [], path)
                markdown = markdown.replace(section(markdown, UPGRADE[path][0]), "")
            found = [text for text in paragraphs(markdown) if older in text]
            self.assertTrue(found, path)
            self.assertEqual([text for text in found if link not in text], [], os.path.relpath(path, ROOT))

    def test_the_upgrade_stops_copies_the_data_installs_and_starts_in_that_order(self):
        """Each manual's upgrade on the computer, by its steps in the order a reader sees them: AgentCake stops, then
        its data folder, the one AgentCake uses without CAKE_HOME, is copied into a new folder outside it, then the
        new release is installed, then AgentCake starts again and shows its version, only if the stop step stopped
        it. No command of the section deletes, removes or disables anything, so the visits and settings stay."""
        for path, markdown in self.manuals.items():
            (heading, installs), where = UPGRADE[path], os.path.relpath(path, ROOT)
            upgrade = section(markdown, heading)
            steps = numbered_steps(upgrade)
            order = []
            for words in ("`agentcake stop`", "`cp -R ", installs, "`agentcake start`"):
                order += [[number for number, step in enumerate(steps) if words in step]]
            self.assertEqual([len(found) for found in order], [1, 1, 1, 1], (where, order))
            self.assertEqual(order, sorted(order), where)
            self.assertEqual(len(set(map(tuple, order))), 4, where)  # four different steps
            self.assertEqual([line for line in shown_in_order(upgrade) if DESTRUCTIVE.match(line)], [], where)
            (stop,), (copy,), _, (start,) = order
            source, target = re.search(r"`cp -R (\S+) ([^`]+)`", steps[copy]).groups()
            self.assertEqual(source, default_data_folder(), where)
            target = posixpath.normpath(target)  # ~/./.cake/x is inside ~/.cake, ~/.cake-backup beside it
            self.assertTrue(target.startswith("~/") and target != source and not target.startswith(source + "/"),
                            (where, target))
            restart, = [s for _, s in prose_sentences(steps[start], path == MANUAL_ZH) if "`agentcake start`" in s]
            self.assertTrue(restart.startswith(RESTART[path].format(stop + 1)), (where, restart))
            self.assertIn("`agentcake status`", restart, where)

    def test_a_stop_that_has_not_ended_agentcake_is_followed_by_what_it_says(self):
        """What `agentcake stop` says when AgentCake has not ended in time differs between releases: 0.6.4's says to
        run it again to wait longer, later ones name the command that ends it, or say that nothing was stopped. So
        each step of a manual that stops AgentCake on the computer, before its data folder is copied or deleted,
        says to do what `stop` says, and to stop it again, until it says that AgentCake stopped or was not running,
        and quotes no one release's advice. When `agentcake status` still answers after that, as when the pid file
        does not name the AgentCake that answers, the step does not wait for ever: a restart ends AgentCake, as the
        start step says (round 8 of the review)."""
        for path, markdown in self.manuals.items():
            (other, follow), where = STOPPED[path], os.path.relpath(path, ROOT)
            stopping = [" ".join(step.split()) for step in whole_steps(markdown) if "agentcake stop" in step]
            self.assertEqual(len(stopping), 2, (where, stopping))  # the upgrade's step and the uninstall's
            for step in stopping:
                self.assertIn(other, step, where)
                self.assertIn(follow, step[step.index(other):], where)
                self.assertGreater(step.count("agentcake stop"), 1, where)  # then stop once more
                self.assertIn(RESTART_COMPUTER[path], step[step.index(follow):], where)
            self.assertNotIn("has not exited", " ".join(markdown.split()), where)
            self.assertIn(UNTIL_RESTART[path], " ".join(markdown.split()), where)


if __name__ == "__main__":
    unittest.main()
