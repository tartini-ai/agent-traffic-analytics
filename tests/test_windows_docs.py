"""The Windows parts of INSTALL.md, the manuals (English, Chinese) and AGENTS.md against the other systems' commands.

    python3 -I -m unittest discover -s tests -p test_windows_docs.py -v      (from the AgentCake folder)

Windows runs these documents' commands in PowerShell: Windows PowerShell 5.1, which comes with Windows, or PowerShell 7.
Where the sh command does not run there, a step gives a command of its own, and that command does what the sh one does:

- Each file that the release step downloads is checked with its own command, since Windows has neither shasum nor
  sha256sum. It finds the file's line in SHA256SUMS as tools/releasing/checksums.py writes it, and hashes the file
  with certutil: Windows PowerShell 5.1 can't find Get-FileHash when a program that PowerShell 7 started runs it.
- Each setting that a sentence empties with `""` is emptied with `' '` on Windows, in the same sentence: Windows
  PowerShell 5.1 leaves an empty argument out, and AgentCake strips a setting's value (config.coerce).
- The manuals copy and delete the data folder that sh's commands copy and delete, paths.home()'s default.
- The one-file version's command is written as paths.command_line() writes it on Windows.
- AGENTS.md's command for a source or release folder runs what bin/agentcake runs.
- An agent with no PowerShell tool stops. A path with $env:USERPROFILE in it is in double quotes, and a ' in a path
  in single quotes is typed twice, as paths.quoted() writes it.
- A Windows error is named by its code, which Windows shows in every display language.
- The SSH key is made with sh's options in the .ssh folder, which a command makes first; the agent puts the user
  folder in the key command, which reads no variable.
- The secret's command is given for Windows too: for Vercel, with sh's server command and vercel's arguments, and for
  each platform whose program the table gives, with that program's arguments. They are explained, and where their
  gcloud form goes is said. Each platform sets the secret under the middleware's name for it, and each placeholder
  in these commands has a row in a table that says what replaces it.
- The site owner types the dashboard password in a terminal app: on Windows, PowerShell.
- The release notes of 0.6.5, which brought these commands, say so under Documentation.
- In the manuals, a Windows reader checks for Python even with uv, and uv's folder is an example.

No PowerShell command uses sh's forms: bare `curl` (another command in Windows PowerShell 5.1), `~` (passed on to a
program unchanged there), or sudo. test_windows_doc_commands.py runs the commands on Windows itself.
"""
import os
import re
import shlex
import shutil
import sys
import tempfile
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import config, paths  # noqa: E402  (needs the path above)
from cake_server import ROOT, read  # noqa: E402
from manual_docs import (MANUAL_EN, MANUAL_ZH, commands, default_data_folder, prose_sentences,  # noqa: E402
                         windows_path)
from test_install_docs import (AGENTS_MD, INSTALL_MD, SECRET_COMMAND, code_blocks, part,  # noqa: E402
                               section)
from tools.releasing import checksums  # noqa: E402

BIN_AGENTCAKE = os.path.join(ROOT, "bin", "agentcake")
# The check of one downloaded file on Windows: its SHA-256 against its line in SHA256SUMS, found by the two spaces and
# the name that end the line, and the line that shasum -c prints. certutil prints the hash on its second line. It
# runs in any PowerShell: Windows PowerShell 5.1 loads Get-FileHash from a module folder, and when a program that
# PowerShell 7 started runs 5.1, PowerShell 7's own module folders come first in PSModulePath, and 5.1 can't find it.
WINDOWS_CHECK = ("if ((certutil.exe -hashfile {name} SHA256)[1] -eq (-split (Select-String -Path SHA256SUMS "
                 "-SimpleMatch -Pattern '  {name}').Line)[0]) {{ '{name}: OK' }} else {{ '{name}: FAILED' }}")
CHECK_TOOL = "The commands use `certutil`, not `Get-FileHash`."  # an agent leaves the commands as they are
DOWNLOAD = re.compile(r"^curl -fsSLO https://\S+/releases/download/[^/\s]+/(\S+)$")
EMPTIED = re.compile(r"`agentcake config set (\w+) (\"\"|' ')`")
# date +FORMAT in sh, and the same text from PowerShell's Get-Date -Format.
DATE_FORMATS = {"%F-%H%M%S": "yyyy-MM-dd-HHmmss"}
# sh's forms that a PowerShell command must not use: a bare curl, sudo, and a ~ for the user folder.
SH_ONLY = re.compile(r"(?:^|[\s(;{])(?:curl|sudo|wget)\s|(?:^|[\s'\"])~[/\\]")
EXAMPLE_PYTHON = r"C:\Users\<name>\AppData\Local\Python\pythoncore-3.14-64\python.exe"
EXAMPLE_PYZ = r"C:\Users\<name>\agentcake\agentcake.pyz"
UPGRADE = {MANUAL_EN: "Upgrade AgentCake", MANUAL_ZH: "升级 AgentCake"}
UNINSTALL = {MANUAL_EN: "Uninstall AgentCake", MANUAL_ZH: "卸载 AgentCake"}
# An agent that has only a Bash tool on Windows can't tell which form is its own: it stops.
NO_POWERSHELL_TOOL = ("If you have no PowerShell tool, stop and tell the site owner that on Windows, this guide "
                      "needs one.")
# ~ is written $env:USERPROFILE, with the whole path in double quotes: a word that starts with a quoted string ends at
# its closing quote, and single quotes don't expand $env:USERPROFILE.
USER_FOLDER = {
    INSTALL_MD: "In a command, write `$env:USERPROFILE` in its place and put the whole path in double quotes, such as "
                "`\"$env:USERPROFILE\\.cake\"`: Windows PowerShell 5.1 passes a `~` on to a program as it is, and "
                "single quotes keep `$env:USERPROFILE` as text.",
    MANUAL_EN: "Type `$env:USERPROFILE` in its place, and put the whole path in double quotes, such as "
               "`\"$env:USERPROFILE\\.cake\"` for `~/.cake`.",
    MANUAL_ZH: "请把它换成 `$env:USERPROFILE`，并给整个路径加上双引号，例如把 `~/.cake` 换成 "
               "`\"$env:USERPROFILE\\.cake\"`。"}
# A ' in a path in single quotes is typed twice, as paths.quoted() writes it in AgentCake's own messages.
QUOTE_TWICE = {INSTALL_MD: "Inside single quotes, write each `'` of a path twice, as AgentCake's own messages do.",
               MANUAL_EN: "If a path has a `'` in it, type that `'` twice.",
               MANUAL_ZH: "如果路径中有 `'`，请把它输入两次。"}
# Windows writes an error's message in its display language, and the error's code in every language.
WINDOWS_ERRORS = {INSTALL_MD: ("os error 4551",), MANUAL_EN: ("os error 4551", "WinError 10048", "WinError 10013"),
                  MANUAL_ZH: ("os error 4551", "WinError 10048", "WinError 10013")}
ENGLISH_ONLY = ("Only one usage of each socket address", "forbidden by its access permissions")
# In the manuals, a reader who has uv checks for Python on Windows too, and uv's folder is the one that uv printed.
PYTHON_EVEN_WITH_UV = {
    MANUAL_EN: "On Windows, check for Python even if you have uv, with this command in place of `python3 --version`.",
    MANUAL_ZH: "在 Windows 上，即使装有 uv，也请检查 Python，并用以下命令代替 `python3 --version`。"}
UV_FULL_PATH = {
    MANUAL_EN: "On Windows, type `&` and the full path in double quotes, such as "
               "`& \"$env:USERPROFILE\\.local\\bin\\agentcake.exe\"`.",
    MANUAL_ZH: "在 Windows 上，请输入 `&` 和放在双引号中的完整路径，例如 "
               "`& \"$env:USERPROFILE\\.local\\bin\\agentcake.exe\"`。"}
# The key on Windows: a command makes the .ssh folder first. The key command has sh's options for ssh-keygen, with the
# key's path in the user folder, C:\Users\NAME for the example: a code block of INSTALL.md reads no variable
# (test_install_docs.SHELL_SYNTAX). The agent puts the user folder in its place, and the command prints ssh-keygen's
# exit code.
MAKE_SSH_FOLDER = '`New-Item -ItemType Directory -Force "$env:USERPROFILE\\.ssh"`'
KEY_PATH = r'"C:\Users\NAME\.ssh\agentcake_ed25519"'
WINDOWS_KEY = "(Start-Process -FilePath ssh-keygen -ArgumentList '{options}' -NoNewWindow -Wait -PassThru).ExitCode"
USER_FOLDER_IN_KEY = (r"Then run this command with the user folder in place of `C:\Users\NAME`: the folder that holds "
                      "`.ssh`, as the output of `New-Item` shows it.")
# The secret's command on Windows (test_install_docs.SECRET_COMMAND is sh's) runs sh's server command into the same
# `vercel` arguments. PowerShell's pipe would add a line break, which Vercel keeps as part of the secret, so .NET writes
# the secret into vercel's input as it is. It stops with an error when it read no secret ($LASTEXITCODE is an earlier
# program's when ssh did not run) or more than one line (an array, which .NET would write as System.Object[]), when
# vercel did not start ($vercel could still hold an earlier run's process) and when vercel failed. In Windows PowerShell
# 5.1, .NET Framework writes a UTF-8 console's byte order mark into the input first, so the command takes the mark out
# of the console's encoding, and stops if the mark stays (without a console, setting the encoding fails). It runs the
# vercel.cmd that PowerShell finds on PATH (Windows looks in the folder that PowerShell started in first), in
# PowerShell's current folder, as sh runs vercel. The other platforms' commands are the same, with their program, its
# arguments and its input: what sh's printf would write, with no mark and no line break.
SECRET_PARTS = re.compile(r'^secret="\$\((.*)\)" && printf %s "\$secret" \| vercel (.*)$')
WINDOWS_SECRET = ("$secret = {command}; if ($LASTEXITCODE -ne 0 -or -not $secret -or $secret -isnot [string]) {{ "
                  "throw 'No secret was read, so nothing was sent to {platform}' }}; if "
                  "([Console]::InputEncoding.GetPreamble().Length) {{ [Console]::InputEncoding = "
                  "[Text.UTF8Encoding]::new($false) }}; if ([Console]::InputEncoding.GetPreamble().Length) {{ throw "
                  "'Windows PowerShell would put a byte order mark before the secret, so nothing was sent to "
                  "{platform}' }}; ${name} = $null; ${name} = [Diagnostics.Process]::Start("
                  "[Diagnostics.ProcessStartInfo]@{{ FileName = (Get-Command {file} -CommandType Application "
                  "-TotalCount 1 -ErrorAction Stop).Path; Arguments = '{arguments}'; WorkingDirectory = "
                  "$PWD.ProviderPath; UseShellExecute = $false; RedirectStandardInput = $true }}); if (-not ${name}) "
                  "{{ throw '{name} did not start, so nothing was sent to {platform}' }}; "
                  "${name}.StandardInput.Write({input}); ${name}.StandardInput.Close(); ${name}.WaitForExit(); if "
                  "(${name}.ExitCode) {{ throw \"{name} exited with $(${name}.ExitCode)\" }}")
VERCEL = {"platform": "Vercel", "name": "vercel", "file": "vercel.cmd", "input": "$secret"}
# A platform in INSTALL.md's table whose program reads the secret from its input: the program and its arguments, and
# the secret or a line with it, `NAME=...`.
PLATFORM_ROW = re.compile(r"^\| ([^|]+?) \| `(\w+) ([^`]+)`, with (the secret|a line such as `(\w+=)\.\.\.`) on its "
                          r"input \|$", re.M)
# Each such program: the platform in its Windows command's errors, and the .exe on PATH that the command runs, by the
# name that also names its variable. GitHub CLI's installers put gh.exe there. Fly.io's program is flyctl.exe in every
# Windows install; only its install.ps1 adds fly.exe beside it.
WINDOWS_PROGRAMS = {"gh": ("GitHub", "gh"), "fly": ("Fly.io", "flyctl")}
# Each platform sets the secret under the name that the middleware reads it from.
SECRET_NAME = re.compile(r"The server middleware reads the secret from `(\w+)`")
# The placeholders in the secret's commands, each with a row in a table of the step that says what replaces it.
SECRET_PLACEHOLDERS = ("SERVER", "PROJECT", "TEAM", "OWNER/REPO", "APP")
REPLACE_TABLE = re.compile(r"^\| Value \| Replace with \|\n\|---\|---\|\n((?:\|.*\|\n)+)", re.M)
# What the secret's Windows command does beyond sh's, and where the gcloud form goes in either.
SECRET_ON_WINDOWS = ("The command runs the `vercel.cmd` that PowerShell finds on PATH, in the current folder, and "
                     "keeps Windows PowerShell 5.1 from putting a byte order mark before the secret. It stops with an "
                     "error, and sends nothing, if ssh fails or doesn't print exactly one line, if it can't keep the "
                     "mark out, or if `vercel.cmd` doesn't start. If it can't keep the mark out, run the command in "
                     "PowerShell 7. It also stops with an error if Vercel fails.")
# The Windows commands for the platforms in the table, after it.
OTHER_PLATFORMS_ON_WINDOWS = ("On Windows, set the secret for GitHub Actions or Fly.io with one of these commands. "
                              "They work like the Vercel command: each one writes the program's input itself, with no "
                              "byte order mark and no line break, and stops with an error in the same cases.")
GCLOUD_SECRET = ("On a Google Cloud server that you created, write the server command in the `gcloud compute ssh` "
                 "form, with what follows `ssh SERVER` as its `COMMAND`: inside `$(...)`, and on Windows between "
                 "`$secret = ` and the first `;`.")

# The site owner types the dashboard password in a terminal app: on Windows, PowerShell, whose ssh comes with Windows.
TERMINAL_APP = ("Give the site owner this command, to run in a terminal app, such as Terminal on a Mac or PowerShell "
                "on Windows:")
# The release notes of the version that brought the Windows commands say so under Documentation, for both PowerShells,
# with a link to INSTALL.md.
CHANGELOG_MD = os.path.join(ROOT, "CHANGELOG.md")
WINDOWS_RELEASE = "0.6.5"
WINDOWS_NOTE = ("Windows 10 and 11", "Windows PowerShell 5.1", "PowerShell 7", "](INSTALL.md)")


def flat(text):
    """The text with its line breaks and runs of spaces as single spaces, as a reader takes a wrapped paragraph."""
    return " ".join(text.split())


def powershell_blocks(markdown):
    """Each ```powershell block's command."""
    return [block.strip() for block in re.findall(r"^[ \t]*```powershell\n(.*?)^[ \t]*```", markdown, re.M | re.S)]


def list_items(markdown):
    """Each item of a numbered or bulleted list, its lines and indented blocks included."""
    return re.split(r"\n(?=[ \t]*(?:[-*]|\d+\.) )", markdown)


class WindowsDocuments(unittest.TestCase):
    """What Windows runs, as the documents give it."""

    @classmethod
    def setUpClass(cls):
        cls.install = read(INSTALL_MD)
        cls.manuals = {MANUAL_EN: read(MANUAL_EN), MANUAL_ZH: read(MANUAL_ZH)}

    def documents(self):
        return {INSTALL_MD: self.install, **self.manuals}

    def test_each_file_downloaded_is_checked_on_windows_with_its_own_command_in_the_same_order(self):
        step = part(self.install, "Download the release and check it")
        lines = commands(step)
        downloads = [match.group(1) for match in map(DOWNLOAD.match, lines) if match]
        checks = [line for line in lines if line.startswith("if ((") and "SHA256SUMS" in line]
        files = [name for name in downloads if name != "SHA256SUMS"]
        self.assertEqual(len(files), 3, downloads)  # the wheel, the one-file version, the release archive
        self.assertEqual(checks, [WINDOWS_CHECK.format(name=name) for name in files])
        self.assertIn(CHECK_TOOL, " ".join(step.split()))
        self.assertLess(lines.index("shasum -a 256 -c SHA256SUMS --ignore-missing"), lines.index(checks[0]))

    def test_the_windows_check_finds_the_line_that_the_release_writes(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        file = os.path.join(folder, "agentcake.pyz")
        with open(file, "wb") as f:
            f.write(b"stand-in")
        line, = checksums.text([file]).splitlines()
        pattern = re.search(r"-Pattern '([^']*)'", WINDOWS_CHECK).group(1).format(name="agentcake.pyz")
        self.assertTrue(line.endswith(pattern), line)
        self.assertEqual(line.split()[0], checksums.sha256_of(file))  # PowerShell's -split, then [0]

    def test_every_setting_emptied_with_quotes_is_emptied_with_a_space_on_windows_in_the_same_sentence(self):
        found = 0
        for path, markdown in self.documents().items():
            for _, sentence in prose_sentences(markdown, path == MANUAL_ZH):
                emptied = EMPTIED.findall(sentence)
                with self.subTest(document=os.path.relpath(path, ROOT), sentence=sentence[:80]):
                    self.assertEqual([key for key, value in emptied if value == "' '"],
                                     [key for key, value in emptied if value == '""'])
                    for key in {key for key, _ in emptied}:
                        self.assertLess(sentence.index(f'set {key} ""'), sentence.index(f"set {key} ' '"))
                        self.assertEqual(config.coerce(key, " "), "", key)  # a space empties it (config.coerce)
                found += len(emptied)
        self.assertGreaterEqual(found, 18)  # public_url, public_listen and site_url, twice each, in three documents

    def test_the_manuals_copy_and_delete_on_windows_the_data_folder_that_sh_copies_and_deletes(self):
        default = default_data_folder()
        for path, markdown in self.manuals.items():
            where = os.path.relpath(path, ROOT)
            upgrade, uninstall = section(markdown, UPGRADE[path]), section(markdown, UNINSTALL[path])
            copy, = [item for item in list_items(upgrade) if "`cp -R " in item]
            source, target = re.search(r"`cp -R (\S+) ([^`]+)`", copy).groups()
            self.assertEqual(source, default, where)
            for sh, powershell in DATE_FORMATS.items():
                target = target.replace(f"$(date +{sh})", f"$(Get-Date -Format {powershell})")
            self.assertIn(f"`Copy-Item -Recurse {windows_path(source)} {windows_path(target)}`", copy, where)
            removal, = [item for item in list_items(uninstall) if f"rm -rf {default}" in item]
            self.assertIn(f"Remove-Item -Recurse -Force {windows_path(default)}", commands(removal), where)

    def test_the_one_file_versions_windows_command_is_written_as_agentcake_writes_it(self):
        with mock.patch.object(paths, "windows", return_value=True):
            command = paths.command_line([EXAMPLE_PYTHON, EXAMPLE_PYZ])
        for path, markdown in self.documents().items():
            self.assertIn(f"`{command}`", markdown, os.path.relpath(path, ROOT))

    def test_no_powershell_command_uses_shs_forms(self):
        for path, markdown in self.documents().items():
            blocks = powershell_blocks(markdown)
            self.assertTrue(blocks, path)
            self.assertEqual([block for block in blocks if SH_ONLY.search(block)], [], os.path.relpath(path, ROOT))

    def test_install_md_has_powershell_blocks_only_where_its_code_blocks_are_one_command(self):
        """A ```powershell block is one command, as every block of INSTALL.md (test_install_docs)."""
        blocks = powershell_blocks(self.install)
        self.assertEqual(len(blocks), len([block for block in code_blocks(self.install) if block[0] in blocks]))
        self.assertEqual([block for block in blocks if "\n" in block], [])

    def test_agents_md_gives_windows_the_command_that_bin_agentcake_runs(self):
        """bin/agentcake, an sh script that Windows does not run, starts its folder's agentcake/__main__.py with
        python3 and its options; on Windows the same file runs with a python.exe and the same options."""
        options, program = re.search(r'^exec python3 ((?:-\w+ )*)"\$DIR/([^"]+)" "\$@"$', read(BIN_AGENTCAKE),
                                     re.M).groups()
        windows = f"& '<python.exe>' {options}'<this folder>\\{program.replace('/', chr(92))}'"
        self.assertIn(f"`{windows}`", " ".join(read(AGENTS_MD).split()))

    def test_an_agent_with_no_powershell_tool_stops_on_windows(self):
        self.assertIn(NO_POWERSHELL_TOOL, flat(self.install))

    def test_a_path_with_the_user_folder_is_in_double_quotes_and_a_quote_in_a_path_is_typed_twice(self):
        with mock.patch.object(paths, "windows", return_value=True):
            self.assertEqual(paths.quoted(r"C:\Users\<name>\AgentCake's\agentcake.pyz"),
                             r"'C:\Users\<name>\AgentCake''s\agentcake.pyz'")
        for table in (USER_FOLDER, QUOTE_TWICE):
            for path, sentence in table.items():
                self.assertIn(sentence, flat(self.documents()[path]), os.path.relpath(path, ROOT))

    def test_windows_errors_are_named_by_the_code_that_every_language_shows(self):
        for path, codes in WINDOWS_ERRORS.items():
            text = flat(self.documents()[path])
            for code in codes:
                self.assertIn(f"`{code}`", text, os.path.relpath(path, ROOT))
            for message in ENGLISH_ONLY:
                self.assertNotIn(message, text, os.path.relpath(path, ROOT))

    def test_the_manuals_check_for_python_on_windows_even_with_uv_and_give_uvs_folder_as_an_example(self):
        for table in (PYTHON_EVEN_WITH_UV, UV_FULL_PATH):
            for path, sentence in table.items():
                self.assertIn(sentence, flat(self.manuals[path]), os.path.relpath(path, ROOT))

    def test_the_windows_key_has_shs_options_and_its_ssh_folder_is_made_before_it(self):
        text = flat(self.install)
        options = re.search(r"`ssh-keygen ([^`]+)`", text).group(1)
        self.assertIn(" -f ~/.ssh/agentcake_ed25519 ", f" {options} ")
        block = WINDOWS_KEY.format(options=options.replace("~/.ssh/agentcake_ed25519", KEY_PATH))
        self.assertIn(block, powershell_blocks(self.install))
        self.assertIn(MAKE_SSH_FOLDER, text)
        self.assertIn(USER_FOLDER_IN_KEY, text)
        self.assertLess(text.index(MAKE_SSH_FOLDER), text.index(block))

    def test_install_md_gives_the_secrets_windows_command_for_vercel_and_each_platform_with_a_program(self):
        """Vercel's command with sh's server command and vercel's arguments, then each platform's in the table's
        order, with the same server command, and the program, its arguments and its input from the table."""
        blocks = code_blocks(self.install)
        sh, = [block[0] for block in blocks if SECRET_COMMAND.match(block[0])]
        command, arguments = SECRET_PARTS.match(sh).groups()
        expected = [WINDOWS_SECRET.format(command=command, arguments=arguments, **VERCEL)]
        rows = PLATFORM_ROW.findall(self.install)
        self.assertEqual([row[:2] for row in rows], [("GitHub Actions", "gh"), ("Fly.io", "fly")])
        for _, program, arguments, _, line in rows:
            platform, name = WINDOWS_PROGRAMS[program]
            expected.append(WINDOWS_SECRET.format(
                command=command, platform=platform, name=name, file=f"{name}.exe", arguments=arguments,
                input=f'"{line}$secret"' if line else "$secret"))
        windows = [block for block in blocks if block[0].startswith("$secret")]
        self.assertEqual(windows, [[block] for block in expected])
        text = flat(self.install)
        self.assertIn(OTHER_PLATFORMS_ON_WINDOWS, text)
        self.assertLess(text.index("| Fly.io |"), text.index(OTHER_PLATFORMS_ON_WINDOWS))
        for (platform, *_), block in zip(rows, expected[1:]):  # each block after its platform's name
            self.assertIn(f"\nFor {platform}:\n\n```powershell\n{block}\n```\n", self.install)

    def test_each_platform_sets_the_secret_under_the_name_that_the_middleware_reads(self):
        name = SECRET_NAME.search(self.install).group(1)
        sh, = [block[0] for block in code_blocks(self.install) if SECRET_COMMAND.match(block[0])]
        self.assertEqual(shlex.split(SECRET_PARTS.match(sh).group(2))[:3], ["env", "add", name])
        rows = {program: (shlex.split(arguments), line) for _, program, arguments, _, line in
                PLATFORM_ROW.findall(self.install)}
        self.assertEqual(rows["gh"][0][:3], ["secret", "set", name])
        self.assertEqual(rows["fly"][1], f"{name}=")

    def test_each_placeholder_in_the_secrets_commands_has_a_row_in_a_table_of_its_step(self):
        step = self.install[self.install.index("The server middleware reads the secret from"):
                            self.install.index("#### Deploy the website")]
        values = [value for table in REPLACE_TABLE.findall(step)
                  for value in re.findall(r"^\| `([^`]+)` \|", table, re.M)]
        for placeholder in SECRET_PLACEHOLDERS:
            self.assertIn(placeholder, values)

    def test_the_secrets_windows_command_is_explained_and_where_its_gcloud_form_goes_is_said(self):
        text = flat(self.install)
        self.assertIn(SECRET_ON_WINDOWS, text)
        self.assertIn(GCLOUD_SECRET, text)

    def test_the_site_owner_types_the_dashboard_password_in_powershell_on_windows(self):
        self.assertIn(TERMINAL_APP, flat(self.install))

    def test_the_release_notes_say_under_documentation_that_the_install_guides_cover_windows(self):
        release = re.search(rf"^## {re.escape(WINDOWS_RELEASE)}(?: \(unreleased\))?\n(.*?)(?=^## |\Z)",
                            read(CHANGELOG_MD), re.M | re.S).group(1)
        documentation = re.search(r"^### Documentation\n(.*?)(?=^### |\Z)", release, re.M | re.S).group(1)
        notes = [flat(item) for item in list_items(documentation)]
        self.assertTrue([note for note in notes if all(words in note for words in WINDOWS_NOTE)], documentation)


if __name__ == "__main__":
    unittest.main()
