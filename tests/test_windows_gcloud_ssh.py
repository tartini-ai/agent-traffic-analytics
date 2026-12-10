"""The `gcloud compute ssh` commands of INSTALL.md and SERVER.md that pass options on to ssh.

    python3 -I -m unittest discover -s tests -p test_windows_gcloud_ssh.py -v      (from the AgentCake folder)

gcloud passes on to ssh the options that follow `--`, and those of each `--ssh-flag`, which it splits at spaces and
puts before the host (the Google Cloud CLI's compute ssh). In PowerShell, `gcloud` is the gcloud.cmd on PATH, or a
gcloud.ps1 beside it, which PowerShell runs first when its execution policy lets it run scripts (as npm.ps1 before
npm.cmd). PowerShell leaves a bare `--` out of a script's arguments, in Windows PowerShell 5.1 and in PowerShell 7
(GitHub's Windows machines, 12/7), and Command Prompt keeps the quotes of a quoted `'--'`. A `--ssh-flag="..."`
reaches gcloud whole from all of them and from sh. On Windows, gcloud runs PuTTY (its Environment.Current): without
`--command`, PuTTY's own window, putty.exe, which has no `-o` option. So:

- everywhere, the commands give ssh its options with `--ssh-flag`, and none has a `--` of its own; INSTALL.md has
  no bare `--` but git's (a program, not a script), and its rules for Windows say why; INSTALL.md and SERVER.md say
  that on Windows the tunnel opens in PuTTY's window, and SERVER.md that `-o` is left out there;
- on Windows, a stand-in gcloud.cmd and a stand-in gcloud.ps1 that passes on its arguments (`@args`), in both
  PowerShells, and the stand-in gcloud.cmd in Command Prompt, each write down the arguments that they get: sh's
  (shlex).
"""
import json
import os
import re
import shlex
import subprocess
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from cake_server import ROOT, read  # noqa: E402  (needs the path above)
from test_install_docs import INSTALL_MD  # noqa: E402
from test_windows_doc_commands import PowerShellRuns, scratch, write  # noqa: E402
from test_windows_docs import flat  # noqa: E402

SERVER_MD = os.path.join(ROOT, "SERVER.md")
GCLOUD_SSH = re.compile(r"gcloud compute ssh [^`\n]*")  # a command, in a code span or a code block's line
SSH_FLAG = re.compile(r'--ssh-flag="([^"]*)"')
BARE_DASHES = re.compile(r"(?<!\S)'?--'?(?!\S)")  # `--` as an argument of its own, quoted or not
PLACEHOLDER = re.compile(r"<(\w+)>")  # SERVER.md's <vm>, which PowerShell and Command Prompt would read as redirections
# Each document's options for ssh, one `--ssh-flag` a command, in the document's order.
SSH_FLAGS = {INSTALL_MD: ["-t", "-N -L 127.0.0.1:7878:127.0.0.1:7878"],
             SERVER_MD: ["-N -o ServerAliveInterval=30 -L 127.0.0.1:7878:127.0.0.1:7878"]}
# What each document says of its tunnel on Windows.
ON_WINDOWS = {
    INSTALL_MD: "On Windows, gcloud runs PuTTY for this: the tunnel opens in a PuTTY window and stays open while that "
                "window does.",
    SERVER_MD: "On Windows, gcloud runs PuTTY, which has no `-o` option: leave out `-o ServerAliveInterval=30`. The "
               "tunnel then opens in a PuTTY window and stays open while that window does."}
# INSTALL.md's rule for Windows on a bare `--`.
BARE_DASHES_RULE = ("When a program is a PowerShell script (a `.ps1` file), PowerShell leaves a bare `--` out of its "
                    "arguments: write it in quotes, `'--'`.")
RECORD = "import json, os, sys; open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gcloud.json'), 'w', " \
         "encoding='utf-8').write(json.dumps(sys.argv[1:]))\n"
# What PowerShell runs for `gcloud`: only a gcloud.cmd, or a gcloud.ps1 beside it.
KINDS = ("cmd", "ps1")


def single_quoted(text):
    """text as a PowerShell string in single quotes, each ' typed twice."""
    return "'" + text.replace("'", "''") + "'"


def code_in(markdown):
    """Each code span, and each line of each code block, in markdown."""
    found, fenced = [], False
    for line in markdown.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif fenced:
            found.append(line.strip())
        else:
            found += re.findall(r"`([^`]+)`", line)
    return found


def gcloud_ssh_commands():
    """Each document's gcloud compute ssh commands with options for ssh, placeholders as words."""
    return {path: [PLACEHOLDER.sub(r"\1", command.strip()) for command in GCLOUD_SSH.findall(read(path))
                   if SSH_FLAG.search(command)]
            for path in SSH_FLAGS}


def run_in_command_prompt(command, folder, on_path):
    """command in Command Prompt, which runs what is between the outer quotes of /s /c as typed, in folder, with
    on_path first on PATH: its exit code, output and errors."""
    environment = dict(os.environ, PATH=on_path + os.pathsep + os.environ["PATH"])
    return subprocess.run(f'"{os.environ["ComSpec"]}" /d /s /c "{command}"', cwd=folder, env=environment,
                          capture_output=True, encoding="utf-8", errors="replace", timeout=120,
                          creationflags=subprocess.CREATE_NO_WINDOW)


class SshFlags(unittest.TestCase):
    """Everywhere: the commands give ssh its options with --ssh-flag, and the documents say what Windows does."""

    def test_each_command_gives_ssh_its_options_with_ssh_flag_and_none_has_dashes_of_its_own(self):
        for path, flags in SSH_FLAGS.items():
            commands = GCLOUD_SSH.findall(read(path))
            name = os.path.basename(path)
            self.assertEqual([flag for command in commands for flag in SSH_FLAG.findall(command)], flags, name)
            self.assertEqual([command for command in commands if BARE_DASHES.search(command)], [], name)

    def test_each_document_says_how_its_tunnel_opens_on_windows(self):
        for path, said in ON_WINDOWS.items():
            self.assertIn(said, flat(read(path)), os.path.basename(path))

    def test_install_md_has_no_bare_dashes_but_gits_and_its_rules_for_windows_say_why(self):
        install = read(INSTALL_MD)
        self.assertIn(BARE_DASHES_RULE, flat(install))
        found = [code for code in code_in(install) if " " in code and BARE_DASHES.search(code)]
        self.assertTrue(found)
        self.assertEqual([code for code in found if not code.startswith("git ")], [])


@unittest.skipUnless(os.name == "nt", "Windows' PowerShell and Command Prompt; the documents' sh forms run as written "
                                     "elsewhere")
class WindowsGcloudSsh(PowerShellRuns, unittest.TestCase):
    """gcloud gets the arguments that sh gives it, ssh's options included, from PowerShell and from Command Prompt."""

    def setUp(self):
        self.commands = gcloud_ssh_commands()
        self.assertEqual({path: len(found) for path, found in self.commands.items()},
                         {path: len(flags) for path, flags in SSH_FLAGS.items()})

    def gcloud(self, kind):
        """A scratch folder, and the folder in it that holds a stand-in gcloud.cmd (with a gcloud.ps1 beside it for
        ps1), which writes the arguments that it gets into gcloud.json beside it."""
        folder = scratch(self)
        programs = os.path.join(folder, "programs")
        os.mkdir(programs)
        record = os.path.join(programs, "record.py")
        write(record, RECORD.encode("ascii"))
        write(os.path.join(programs, "gcloud.cmd"), f'@"{sys.executable}" -I "{record}" cmd %*\r\n'.encode("ascii"))
        if kind == "ps1":
            write(os.path.join(programs, "gcloud.ps1"), (
                f"& {single_quoted(sys.executable)} -I {single_quoted(record)} ps1 @args\r\n"
                "exit $LASTEXITCODE\r\n").encode("ascii"))
        return folder, programs

    def check(self, ran, programs, kind, command):
        said = ran.stdout + ran.stderr
        self.assertEqual(ran.returncode, 0, said)
        with open(os.path.join(programs, "gcloud.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), [kind] + shlex.split(command)[1:], said)

    def test_gcloud_gets_shs_arguments_from_powershell_through_its_cmd_or_its_ps1(self):
        for path, found in self.commands.items():
            for command in found:
                for shell in self.shells():
                    for kind in KINDS:
                        with self.subTest(document=os.path.basename(path), command=command,
                                          shell=os.path.basename(shell), gcloud=kind):
                            folder, programs = self.gcloud(kind)
                            # Bypass: the execution policy of this PowerShell only, which runs the stand-in script
                            ran = self.run_in(shell, command, folder, on_path=programs,
                                              options=("-ExecutionPolicy", "Bypass"))
                            self.check(ran, programs, kind, command)

    def test_gcloud_gets_shs_arguments_from_command_prompt(self):
        for path, found in self.commands.items():
            for command in found:
                with self.subTest(document=os.path.basename(path), command=command):
                    folder, programs = self.gcloud("cmd")
                    self.check(run_in_command_prompt(command, folder, programs), programs, "cmd", command)


if __name__ == "__main__":
    unittest.main()
