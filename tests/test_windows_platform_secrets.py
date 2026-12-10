"""INSTALL.md's Windows commands that set the middleware's secret on GitHub Actions and Fly.io, run on Windows in
Windows PowerShell 5.1 and in PowerShell 7 where it is installed.

    python3 -I -m unittest discover -s tests -p test_windows_platform_secrets.py -v      (from the AgentCake folder)

Each command is Vercel's with another program, its arguments and its input (test_windows_docs.py checks that it is;
test_windows_doc_commands.py runs Vercel's in each case that it stops in). Here each one, taken from INSTALL.md as
written:

- hands the program that PowerShell finds on PATH what sh's printf would write, as the platform table gives it: the
  secret, or the line `CAKE_SERVER_TIMING_SECRET=` and the secret, with no line break, also when the console's input
  encoding is UTF-8 with a byte order mark. It runs that program, not the one in the folder that PowerShell started
  in, with the table's arguments, in PowerShell's current folder;
- stops with an error and runs no program when ssh failed, and stops with an error when the program is not on PATH
  and when the program failed.

The commands name gh.exe and flyctl.exe, so the stand-in for each is an .exe: a small C# program that Windows PowerShell
5.1 compiles (Add-Type). It writes down, beside itself and named like itself, the folder that it runs in, its arguments
and its input, and exits with the code in a file beside it, if there is one. A .cmd file stands in for ssh. Every run
uses a scratch CAKE_HOME (cake_server's guard).
"""
import base64
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from cake_server import read  # noqa: E402  (needs the path above)
from test_install_docs import INSTALL_MD, SECRET_COMMAND, code_blocks  # noqa: E402
from test_windows_doc_commands import (SECRET, UTF8_INPUT, PowerShellRuns, read_json, recording, scratch,  # noqa: E402
                                       stand_in, write)
from test_windows_docs import PLATFORM_ROW, SECRET_PARTS, WINDOWS_PROGRAMS, powershell_blocks  # noqa: E402

# The stand-in for a program that is an .exe, in C# 5, which Windows PowerShell 5.1's Add-Type compiles with .NET
# Framework. Started as NAME.exe, it writes NAME.args (the folder that it runs in, then each argument, a line each)
# and NAME.received (its input) beside itself, and exits with the number in NAME.exit, or 0 without that file.
STAND_IN_SOURCE = r"""
using System;
using System.IO;
using System.Reflection;
using System.Text;

public static class StandIn
{
    public static int Main(string[] args)
    {
        string me = Assembly.GetEntryAssembly().Location;
        string record = Path.Combine(Path.GetDirectoryName(me), Path.GetFileNameWithoutExtension(me));
        string[] lines = new string[args.Length + 1];
        lines[0] = Environment.CurrentDirectory;
        args.CopyTo(lines, 1);
        File.WriteAllLines(record + ".args", lines, new UTF8Encoding(false));
        using (Stream input = Console.OpenStandardInput())
        using (Stream output = File.Create(record + ".received"))
        {
            input.CopyTo(output);
        }
        string exit = record + ".exit";
        return File.Exists(exit) ? int.Parse(File.ReadAllText(exit).Trim()) : 0;
    }
}
"""


def single_quoted(text):
    """text as a PowerShell string in single quotes, each ' typed twice."""
    return "'" + text.replace("'", "''") + "'"


def compile_stand_in(folder):
    """STAND_IN_SOURCE compiled into folder by Windows PowerShell 5.1 (PowerShell 7's Add-Type makes no .exe): the
    path of the .exe."""
    source, program = os.path.join(folder, "StandIn.cs"), os.path.join(folder, "stand-in.exe")
    write(source, STAND_IN_SOURCE.encode("ascii"))
    command = (f"Add-Type -TypeDefinition ([IO.File]::ReadAllText({single_quoted(source)})) -OutputAssembly "
               f"{single_quoted(program)} -OutputType ConsoleApplication")
    encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
    ran = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], cwd=folder,
                         capture_output=True, encoding="utf-8", errors="replace", timeout=300,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    if ran.returncode or not os.path.isfile(program):
        raise AssertionError(f"the stand-in did not compile: exit code {ran.returncode}: {ran.stdout}{ran.stderr}")
    return program


@unittest.skipUnless(os.name == "nt", "Windows' PowerShell; test_windows_docs.py checks the commands everywhere")
class WindowsPlatformSecrets(PowerShellRuns, unittest.TestCase):
    """INSTALL.md's Windows commands for the platforms in its table do what the Vercel command does."""

    @classmethod
    def setUpClass(cls):
        cls.install = read(INSTALL_MD)
        sh, = [block[0] for block in code_blocks(cls.install) if SECRET_COMMAND.match(block[0])]
        cls.ssh_arguments = shlex.split(SECRET_PARTS.match(sh).group(1))[1:]
        # each program in the table: its arguments, and what sh's printf writes into its input
        cls.programs = {program: (shlex.split(arguments), (line + SECRET).encode("ascii"))
                        for _, program, arguments, _, line in PLATFORM_ROW.findall(cls.install)}
        compiled = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, compiled, ignore_errors=True)
        cls.stand_in_exe = compile_stand_in(compiled)

    def setUp(self):
        self.assertEqual(sorted(self.programs), sorted(WINDOWS_PROGRAMS))

    def command(self, program):
        """The program's Windows command in INSTALL.md."""
        found, = [block for block in powershell_blocks(self.install)
                  if block.startswith("$secret = ") and f"(Get-Command {WINDOWS_PROGRAMS[program][1]}.exe " in block]
        return found

    def place(self, folder, program, exit_code=None):
        """The stand-in, as the program's .exe in folder: where it writes down what it got."""
        name = WINDOWS_PROGRAMS[program][1]
        shutil.copyfile(self.stand_in_exe, os.path.join(folder, f"{name}.exe"))
        if exit_code is not None:
            write(os.path.join(folder, f"{name}.exit"), str(exit_code).encode("ascii"))
        return os.path.join(folder, name)

    def test_each_command_hands_the_program_on_path_what_shs_printf_would_in_the_current_folder(self):
        for program, (arguments, data) in self.programs.items():
            command = self.command(program)
            for shell in self.shells():
                for console in ("", UTF8_INPUT):
                    with self.subTest(program=program, shell=os.path.basename(shell), utf8_console=bool(console)):
                        folder = scratch(self)
                        programs, site = os.path.join(folder, "programs"), os.path.join(folder, "site")
                        os.mkdir(programs)
                        os.mkdir(site)
                        ssh_got = os.path.join(folder, "ssh.json")
                        # ssh prints the secret without a line break, as `agentcake secret print` does
                        stand_in(programs, "ssh.cmd", [recording(ssh_got), f"<nul set /p ={SECRET}", "exit /b 0"])
                        record = self.place(programs, program)
                        # the same program in the folder that PowerShell starts in, where Windows looks before PATH
                        # for a program started by its name alone
                        other = self.place(folder, program)
                        ran = self.run_in(shell, f"{console}Set-Location '{site}'; {command}", folder,
                                          on_path=programs)
                        said = ran.stdout + ran.stderr
                        self.assertEqual(ran.returncode, 0, said)
                        if console:
                            self.assertIn("code page 65001", ran.stdout, said)
                            if os.path.basename(shell).lower() == "powershell.exe":  # .NET Framework keeps the mark
                                self.assertIn("byte order mark 3", ran.stdout, said)
                        self.assertFalse(os.path.exists(other + ".args"), "the program in the start folder ran")
                        with open(record + ".received", "rb") as f:
                            self.assertEqual(f.read(), data)
                        with open(record + ".args", encoding="utf-8") as f:
                            where, *got = f.read().splitlines()
                        self.assertEqual(got, arguments)
                        self.assertTrue(os.path.samefile(where, site), where)
                        self.assertEqual(read_json(ssh_got)[1:], self.ssh_arguments)

    def test_each_command_stops_with_an_error_and_runs_no_program_when_ssh_failed(self):
        for program in self.programs:
            command, platform = self.command(program), WINDOWS_PROGRAMS[program][0]
            for shell in self.shells():
                with self.subTest(program=program, shell=os.path.basename(shell)):
                    folder = scratch(self)
                    programs = os.path.join(folder, "programs")
                    os.mkdir(programs)
                    stand_in(programs, "ssh.cmd", ["echo no such container 1>&2", "exit /b 255"])
                    record = self.place(programs, program)
                    ran = self.run_in(shell, command, folder, on_path=programs)
                    said = ran.stdout + ran.stderr
                    self.assertNotEqual(ran.returncode, 0, said)
                    self.assertIn(f"nothing was sent to {platform}", " ".join(said.split()), said)
                    self.assertFalse(os.path.exists(record + ".args"), said)

    def test_each_command_stops_with_an_error_when_the_program_is_not_on_path_or_failed(self):
        for program in self.programs:
            command, name = self.command(program), WINDOWS_PROGRAMS[program][1]
            # the program's exit code, or None for no program on PATH, and the error
            cases = {"no program": (None, f"{name}.exe"), "the program failed": (1, f"{name} exited with 1")}
            for shell in self.shells():
                for case, (code, error) in cases.items():
                    with self.subTest(program=program, shell=os.path.basename(shell), case=case):
                        folder = scratch(self)
                        programs = os.path.join(folder, "programs")
                        os.mkdir(programs)
                        stand_in(programs, "ssh.cmd", [f"<nul set /p ={SECRET}", "exit /b 0"])
                        before = ""
                        if code is None:  # PATH holds only ssh's folder and Windows' own
                            before = f"$env:PATH = '{programs};' + [Environment]::SystemDirectory; "
                        else:
                            record = self.place(programs, program, exit_code=code)
                        ran = self.run_in(shell, before + command, folder, on_path=programs)
                        said = ran.stdout + ran.stderr
                        self.assertNotEqual(ran.returncode, 0, said)
                        self.assertIn(error, " ".join(said.split()), said)
                        if code is not None:
                            with open(record + ".received", "rb") as f:
                                self.assertEqual(f.read(), self.programs[program][1])


if __name__ == "__main__":
    unittest.main()
