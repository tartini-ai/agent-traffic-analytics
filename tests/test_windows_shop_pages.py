"""INSTALL.md's commands that set the shop's pages, run on Windows in Windows PowerShell 5.1 and in PowerShell 7 where
it is installed.

    python3 -I -m unittest discover -s tests -p test_windows_shop_pages.py -v      (from the AgentCake folder)

On Windows the agent runs the same commands as on macOS and Linux, with the value in single quotes
(test_install_shop_pages.py checks the words everywhere). Here each command, taken from INSTALL.md as written, with
`agentcake` written as AGENTS.md writes it for a source folder on Windows:

- saves its value with its commas, as sh does;
- without the single quotes, Windows PowerShell 5.1 takes the commas for its array operator: the parts arrive as words
  without commas, AgentCake refuses them and saves nothing (PowerShell 7 passes the commas on, so it isn't checked);
- the server's form, whose example has a value of two parts, hands ssh the value as one argument, with its commas.

A .cmd file stands in for ssh (test_windows_doc_commands.py's stand_in and recording). Every run uses a scratch
CAKE_HOME (cake_server's guard).
"""
import os
import shlex
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake.cli import EXIT_USAGE  # noqa: E402  (needs the path above)
from cake_server import MAIN, read  # noqa: E402
from test_install_docs import INSTALL_MD, code_blocks, part  # noqa: E402
from test_install_shop_pages import SERVER_FORM, SET_COMMAND, SET_PART  # noqa: E402
from test_windows_doc_commands import PowerShellRuns, read_json, recording, scratch, stand_in  # noqa: E402


def quoted(path):
    """A path in PowerShell's single quotes, each ' in it typed twice."""
    return "'" + path.replace("'", "''") + "'"


@unittest.skipUnless(os.name == "nt", "Windows' PowerShell; test_install_shop_pages.py checks the commands everywhere")
class WindowsShopPages(PowerShellRuns, unittest.TestCase):
    """The commands of "Set the shop's pages" keep the value's commas in PowerShell."""

    @classmethod
    def setUpClass(cls):
        set_part = part(read(INSTALL_MD), SET_PART)
        cls.commands = [block[0] for block in code_blocks(set_part)]
        cls.listed, = [command for command in cls.commands if ", " in SET_COMMAND.match(command).group(2)]
        form, = [found[0] for found in SERVER_FORM.findall(" ".join(set_part.split()))]
        cls.on_server = form.replace("<server>", "server")  # PowerShell reserves the < operator
        cls.agentcake = f"& {quoted(sys.executable)} -I {quoted(MAIN)}"  # AGENTS.md's form for a source folder

    def test_each_command_saves_its_value_with_its_commas(self):
        for shell in self.shells():
            with self.subTest(shell=os.path.basename(shell)):
                home = os.path.join(scratch(self), "home")
                for command in self.commands:
                    key, value = SET_COMMAND.match(command).groups()
                    ran = self.run_in(shell, self.agentcake + command.removeprefix("agentcake"), scratch(self),
                                      env={"CAKE_HOME": home})
                    self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
                    self.assertEqual(read_json(os.path.join(home, "config.json"))[key], value)

    def test_without_the_single_quotes_windows_powershell_5_1_loses_the_commas_and_saves_nothing(self):
        key, value = SET_COMMAND.match(self.listed).groups()
        # PowerShell's own exit code turns a program's 2 into 1 unless the command ends with its $LASTEXITCODE
        bare = self.agentcake + self.listed.removeprefix("agentcake").replace(f"'{value}'", value) + \
            "; exit $LASTEXITCODE"
        windows_powershell = self.shells()[0]  # powershell.exe, which comes with Windows (SHELLS)
        home = os.path.join(scratch(self), "home")
        ran = self.run_in(windows_powershell, bare, scratch(self), env={"CAKE_HOME": home})
        self.assertEqual(ran.returncode, EXIT_USAGE, ran.stdout + ran.stderr)
        saved = os.path.join(home, "config.json")
        self.assertNotIn(key, read_json(saved) if os.path.exists(saved) else {})

    def test_the_servers_form_hands_ssh_the_value_as_one_argument(self):
        self.assertIn(", ", self.on_server, "the server's example has a value of two parts")
        for shell in self.shells():
            with self.subTest(shell=os.path.basename(shell)):
                folder = scratch(self)
                programs = os.path.join(folder, "programs")
                os.mkdir(programs)
                got = os.path.join(folder, "ssh.json")
                stand_in(programs, "ssh.cmd", [recording(got)])
                ran = self.run_in(shell, self.on_server, folder, on_path=programs,
                                  env={"CAKE_HOME": os.path.join(folder, "home")})
                self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
                self.assertEqual(read_json(got)[1:], shlex.split(self.on_server)[1:])


if __name__ == "__main__":
    unittest.main()
