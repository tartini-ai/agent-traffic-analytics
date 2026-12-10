"""INSTALL.md's PowerShell commands, run on Windows in Windows PowerShell 5.1 and in PowerShell 7 where it is installed.

    python3 -I -m unittest discover -s tests -p test_windows_doc_commands.py -v      (from the AgentCake folder)

Each test takes its command from INSTALL.md as written (test_windows_docs.py checks that the manuals give the same
ones) and runs it with -EncodedCommand, so that no quoting of this test stands between the document and PowerShell:

- the check of a downloaded file prints the file's name and OK, and FAILED for a changed, an unlisted or a missing
  file, also in Windows PowerShell 5.1 started by a program that PowerShell 7 started (an agent started in PowerShell
  7, or this test's Python on GitHub), where PowerShell 7's module folders come first in PSModulePath;
- the SSH key commands make the .ssh folder, also in a user folder whose name has a space and a ', and in it a key
  without a passphrase in both versions, which pass an empty argument to a program in different ways; the key command
  prints ssh-keygen's exit code;
- the website's dev server command runs `npm run dev` and prints a process ID, and `taskkill /PID <PID> /T /F` ends
  the server with what it started;
- the secret command hands vercel the secret as it is, without the line break that a PowerShell pipe adds, also when
  the console's input encoding is UTF-8 with a byte order mark. It runs the vercel.cmd that PowerShell finds on PATH,
  not one in the folder that PowerShell started in, with sh's arguments, in PowerShell's current folder. When ssh
  failed, printed nothing, printed two lines or was not found, it stops with an error and runs no vercel. When .NET
  could not start vercel, it stops with an error, also after an earlier run's vercel ended well, and when vercel
  failed, it stops with an error too. A Windows PowerShell 5.1 without a console, whose input encoding has a byte
  order mark, hands vercel the secret as it is or stops with an error and runs no vercel. Started without a
  console, PowerShell runs nothing, so that 5.1 gives up the console that it started with.

Stand-ins replace npm, ssh and vercel: each is a .cmd file in a scratch folder put first on PATH, where the commands
look for the real ones, and writes down the arguments that it got. That a space empties a setting is
test_doctor_mode.py's (doctor's own command for it) and test_windows_docs.py's. Every run uses a scratch CAKE_HOME
(cake_server's guard), and no test reads the person's own SSH keys. Each PowerShell runs in a console of its own,
without a window: a console's code page holds for everything that runs in it, so a test that changes it changes it
for no other test, and not for the terminal that runs the tests.
"""
import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from cake_server import read  # noqa: E402  (needs the path above)
from test_install_docs import INSTALL_MD, SECRET_COMMAND, code_blocks, part  # noqa: E402
from test_windows_docs import SECRET_PARTS, powershell_blocks  # noqa: E402
from tools.releasing import checksums  # noqa: E402

SHELLS = ("powershell.exe", "pwsh.exe")  # Windows PowerShell 5.1, which comes with Windows, and PowerShell 7
SECRET = "Zm9vYmFy_c2VjcmV0-dGVzdA"  # base64url without padding, as edge_secret.create_secret writes the secret
# A UTF-8 console with its byte order mark, as Windows' "Use Unicode UTF-8" option or `chcp 65001` gives Windows
# PowerShell 5.1. It prints the code page that the console took and the length of the byte order mark.
UTF8_INPUT = ("[Console]::InputEncoding = [Text.UTF8Encoding]::new($true); "
              "'code page ' + [Console]::InputEncoding.CodePage; "
              "'byte order mark ' + [Console]::InputEncoding.GetPreamble().Length; ")
NOT_SENT = "nothing was sent to Vercel"  # the secret command's error when it stopped before vercel ran
# Windows PowerShell 5.1 without a console, as a host without one runs it. Started without a console, PowerShell
# runs nothing (on GitHub's Windows machines it ended within 0.1 seconds, with no output), so this one gives up the
# console that it started with. Then an encoding with a byte order mark, planted where .NET Framework keeps the
# console's input encoding: what 5.1 without a console takes from the system's code page under Windows' "Use
# Unicode UTF-8" option. It writes into NO_CONSOLE_FILE whether the console went (FreeConsole's answer, and 0 from
# GetConsoleCP) and the length of the mark that the command then finds.
NO_CONSOLE_FILE = "no console.txt"
NO_CONSOLE = ("Add-Type -Namespace AgentCakeTest -Name Kernel32 -MemberDefinition '[DllImport(\"kernel32.dll\")] "
              "public static extern bool FreeConsole(); [DllImport(\"kernel32.dll\")] public static extern uint "
              "GetConsoleCP();'; $freed = [AgentCakeTest.Kernel32]::FreeConsole(); "
              "[Console].GetField('_inputEncoding', 'NonPublic,Static').SetValue($null, "
              "[Text.UTF8Encoding]::new($true)); Set-Content -LiteralPath "
              f"'{NO_CONSOLE_FILE}' -Value ('console freed ' + $freed), ('console code page ' + "
              "[AgentCakeTest.Kernel32]::GetConsoleCP()), ('byte order mark ' + "
              "[Console]::InputEncoding.GetPreamble().Length); ")
KEY_HOME = r"C:\Users\NAME"  # the user folder in INSTALL.md's key command, which reads no variable
WAIT_SECONDS = 30  # for a stand-in program to start or to end, on a busy machine


def module_path_from_powershell_7(pwsh):
    """PSModulePath as PowerShell 7 hands it to the programs that it starts: its own module folders first."""
    command = "[Environment]::GetEnvironmentVariable('PSModulePath')"
    got = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True,
                         encoding="utf-8", errors="replace", timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
    return got.stdout.strip()


def scratch(test):
    folder = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder


def write(path, data):
    with open(path, "wb") as f:
        f.write(data)


def stand_in(folder, name, lines):
    """A .cmd file named like the program that it stands in for, with these lines, each one not echoed."""
    write(os.path.join(folder, name), "".join(f"@{line}\r\n" for line in lines).encode("ascii"))


def python_line(code):
    """A .cmd line that runs this Python with code, which has no double quote and no % for cmd to change."""
    assert '"' not in code and "%" not in code, code
    return f'"{sys.executable}" -I -c "{code}"'


def recording(path, code=""):
    """A .cmd line that runs code, then writes to path, as JSON, the folder that it runs in and the arguments that cmd
    passed on (%*)."""
    return python_line(f"import json, os, sys; {code}open(r'{path}', 'w').write(json.dumps([os.getcwd()] + "
                       f"sys.argv[1:]))") + " %*"


def read_text(path):
    """The file's text, or "" while it is not there."""
    try:
        with open(path, encoding="ascii") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def alive(pid):
    listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True,
                            encoding="utf-8", errors="replace")
    return f'"{pid}"' in listed.stdout


def wait_until(condition, what):
    deadline = time.monotonic() + WAIT_SECONDS
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"not within {WAIT_SECONDS} s: {what}")
        time.sleep(0.2)


def end_unless_ended(pid, ended):
    """A cleanup: `taskkill /T` for a process and what it started, unless the test ended them itself (by then the
    process ID may be another process's)."""
    if not ended:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


class PowerShellRuns:
    """For a TestCase on Windows: its PowerShells, and a command run in one (also test_windows_platform_secrets.py's
    and test_windows_gcloud_ssh.py's)."""

    def shells(self):
        found = [shutil.which(name) for name in SHELLS]
        self.assertTrue(found[0], "Windows PowerShell 5.1 comes with Windows")
        return [shell for shell in found if shell]

    def run_in(self, shell, command, folder, on_path=None, env=None, options=()):
        """command in this PowerShell, with these options, in folder, with on_path first on PATH and env's variables
        set: its exit code, output and errors. The PowerShell gets a console of its own, without a window
        (CREATE_NO_WINDOW)."""
        environment = dict(os.environ, **(env or {}))
        if on_path:
            environment["PATH"] = on_path + os.pathsep + environment["PATH"]
        encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
        return subprocess.run([shell, "-NoProfile", "-NonInteractive", *options, "-EncodedCommand", encoded],
                              cwd=folder, env=environment, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)


@unittest.skipUnless(os.name == "nt", "Windows' PowerShell; test_windows_docs.py checks the commands everywhere")
class WindowsDocCommands(PowerShellRuns, unittest.TestCase):
    """INSTALL.md's Windows commands do what INSTALL.md says they do."""

    @classmethod
    def setUpClass(cls):
        cls.install = read(INSTALL_MD)
        cls.blocks = powershell_blocks(cls.install)
        sh, = [block[0] for block in code_blocks(cls.install) if SECRET_COMMAND.match(block[0])]
        ssh, vercel = SECRET_PARTS.match(sh).groups()  # sh's ssh command, and the arguments it gives vercel
        cls.ssh_arguments, cls.vercel_arguments = shlex.split(ssh)[1:], shlex.split(vercel)

    def block(self, start, containing=""):
        found, = [block for block in self.blocks if block.startswith(start) and containing in block]
        return found

    def test_the_check_prints_ok_for_the_released_file_and_failed_for_another_an_unlisted_or_none(self):
        step = part(self.install, "Download the release and check it")
        command = self.block("if ((", "-Pattern '  agentcake.pyz'")
        self.assertIn(command, step)
        runs = [(shell, None) for shell in self.shells()]  # each PowerShell, as this test's Python started it
        pwsh = shutil.which("pwsh.exe")
        if pwsh:  # Windows PowerShell 5.1 started by a program that PowerShell 7 started
            seven = module_path_from_powershell_7(pwsh)
            folders = [os.path.normcase(folder.rstrip("\\")) for folder in seven.split(os.pathsep)]
            self.assertIn(os.path.normcase(os.path.join(os.path.dirname(pwsh), "Modules")), folders, seven)
            runs.insert(1, (runs[0][0], {"PSModulePath": seven}))
        for shell, env in runs:
            with self.subTest(shell=os.path.basename(shell), from_powershell_7=bool(env)):
                folder = scratch(self)
                pyz, wheel, sums = (os.path.join(folder, name) for name in (
                    "agentcake.pyz", "agentcake-0-py3-none-any.whl", "SHA256SUMS"))
                write(pyz, b"the one-file version")
                write(wheel, b"the wheel")
                with open(sums, "w", encoding="ascii", newline="\n") as f:
                    f.write(checksums.text([wheel, pyz]))
                for content, said in ((None, "agentcake.pyz: OK"), (b"another file", "agentcake.pyz: FAILED"),
                                      ("not listed", "agentcake.pyz: FAILED"), ("missing", "agentcake.pyz: FAILED")):
                    if content == "missing":
                        os.remove(pyz)
                    elif content == "not listed":  # the released file, which SHA256SUMS no longer lists
                        write(pyz, b"the one-file version")
                        with open(sums, "w", encoding="ascii", newline="\n") as f:
                            f.write(checksums.text([wheel]))
                    elif content:
                        write(pyz, content)
                    ran = self.run_in(shell, command, folder, env=env)
                    self.assertEqual(ran.stdout.strip(), said, ran.stderr)

    def test_the_ssh_key_commands_make_the_folder_and_in_it_a_key_without_a_passphrase(self):
        keygen = shutil.which("ssh-keygen")
        if not keygen:
            self.skipTest("no ssh-keygen: Windows' OpenSSH client is not installed")
        make_folder = re.search(r"`(New-Item -ItemType Directory -Force [^`]+)`", " ".join(self.install.split()))
        self.assertTrue(make_folder, "the command that makes the .ssh folder")
        command = self.block("(Start-Process -FilePath ssh-keygen")
        self.assertIn(KEY_HOME + "\\.ssh\\", command)
        for shell in self.shells():
            with self.subTest(shell=os.path.basename(shell)):
                folder = scratch(self)
                user = os.path.join(folder, "Jane O'Doe")  # a user folder with a space and a ' in its name, no .ssh
                os.mkdir(user)
                for _ in range(2):  # making the folder again, as a second run of the step does, changes nothing
                    made = self.run_in(shell, make_folder.group(1), folder, env={"USERPROFILE": user})
                    self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
                # the user folder in place of C:\Users\NAME, its ' typed twice inside the single quotes
                ran = self.run_in(shell, command.replace(KEY_HOME, user.replace("'", "''")), folder)
                self.assertEqual(ran.stdout.strip().splitlines()[-1:], ["0"], ran.stdout + ran.stderr)
                key = os.path.join(user, ".ssh", "agentcake_ed25519")
                self.assertTrue(os.path.exists(key + ".pub"), ran.stdout + ran.stderr)
                public = subprocess.run([keygen, "-y", "-P", "", "-f", key], capture_output=True, encoding="utf-8",
                                        errors="replace")  # -P "": fails for a key with a passphrase
                self.assertEqual(public.returncode, 0, public.stderr)
                self.assertTrue(public.stdout.startswith("ssh-ed25519 "), public.stdout)

    def test_the_dev_server_command_runs_npm_run_dev_with_a_process_id_that_taskkill_ends_with_its_children(self):
        command = self.block("(Start-Process -FilePath npm.cmd")
        text = " ".join(self.install.split())
        self.assertIn("taskkill /PID <PID> /T /F", text)
        sh = re.search(r"such as `(npm [^`&]*?) & echo \$!`", text).group(1)  # npm run dev, which sh starts with &
        for shell in self.shells():
            with self.subTest(shell=os.path.basename(shell)):
                folder = scratch(self)
                started = os.path.join(folder, "server.json")
                stand_in(folder, "npm.cmd", [python_line(
                    f"import json, os, sys, time; open(r'{started}', 'w').write(json.dumps([os.getpid()] + "
                    f"sys.argv[1:])); time.sleep(300)") + " %*"])
                ran = self.run_in(shell, command, folder, on_path=folder)
                self.assertRegex(ran.stdout.strip(), r"^\d+$", ran.stderr)
                pid = int(ran.stdout)
                ended = []
                self.addCleanup(end_unless_ended, pid, ended)
                wait_until(lambda: read_text(started), "npm's server started")
                server, *arguments = json.loads(read_text(started))
                self.assertEqual(arguments, shlex.split(sh)[1:])
                self.assertTrue(alive(pid) and alive(server))
                stopped = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                                         encoding="utf-8", errors="replace")
                self.assertEqual(stopped.returncode, 0, stopped.stdout + stopped.stderr)
                ended.append(pid)
                wait_until(lambda: not alive(pid) and not alive(server), "the process and its server ended")

    def test_the_secret_command_hands_the_vercel_on_path_the_secret_as_it_is_in_the_current_folder(self):
        command = self.block("$secret = ", "vercel.cmd")
        for shell in self.shells():
            for console in ("", UTF8_INPUT):
                with self.subTest(shell=os.path.basename(shell), utf8_console=bool(console)):
                    folder = scratch(self)
                    programs, site = os.path.join(folder, "programs"), os.path.join(folder, "site")
                    os.mkdir(programs)
                    os.mkdir(site)
                    received, ssh_got, vercel_got, other_ran = (os.path.join(folder, name) for name in (
                        "received", "ssh.json", "vercel.json", "the other vercel ran"))
                    # ssh prints the secret as `agentcake secret print` does, without a line break; set /p with no
                    # input leaves errorlevel 1, so the stand-in exits 0 as ssh does when the command worked
                    stand_in(programs, "ssh.cmd", [recording(ssh_got), f"<nul set /p ={SECRET}", "exit /b 0"])
                    stand_in(programs, "vercel.cmd", [recording(
                        vercel_got, f"open(r'{received}', 'wb').write(sys.stdin.buffer.read()); ")])
                    # a vercel.cmd in the folder that PowerShell started in, where Windows looks before PATH for a
                    # program started by its name alone
                    stand_in(folder, "vercel.cmd", [python_line(f"open(r'{other_ran}', 'w').close()")])
                    ran = self.run_in(shell, f"{console}Set-Location '{site}'; {command}", folder, on_path=programs)
                    said = ran.stdout + ran.stderr
                    self.assertEqual(ran.returncode, 0, said)
                    if console:
                        self.assertIn("code page 65001", ran.stdout, said)
                        if os.path.basename(shell).lower() == "powershell.exe":  # .NET Framework keeps the mark
                            self.assertIn("byte order mark 3", ran.stdout, said)
                    self.assertFalse(os.path.exists(other_ran), "the vercel.cmd of the folder PowerShell started in")
                    with open(received, "rb") as f:
                        self.assertEqual(f.read(), SECRET.encode("ascii"))
                    self.assertEqual(read_json(ssh_got)[1:], self.ssh_arguments)
                    where, *arguments = read_json(vercel_got)
                    self.assertEqual(arguments, self.vercel_arguments)
                    self.assertTrue(os.path.samefile(where, site), where)

    def test_the_secret_command_stops_with_an_error_and_runs_no_vercel_when_it_read_no_secret(self):
        command = self.block("$secret = ", "vercel.cmd")
        cases = {  # ssh's stand-in, and what runs before the command
            "ssh failed": (["echo no such container 1>&2", "exit /b 255"], ""),
            "ssh printed nothing": (["exit /b 0"], ""),
            # a line from the server's shell startup before the secret: PowerShell reads two lines, an array, which
            # .NET would write into vercel's input as System.Object[]
            "ssh printed two lines": (["echo Welcome to the server", f"<nul set /p ={SECRET}", "exit /b 0"], ""),
            # when ssh is not found, PowerShell leaves $LASTEXITCODE as the program before it left it: here 0
            "no ssh": (None, "$LASTEXITCODE = 0; $env:PATH = '{programs}'; "),
        }
        for shell in self.shells():
            for case, (ssh, before) in cases.items():
                with self.subTest(shell=os.path.basename(shell), case=case):
                    folder = scratch(self)
                    programs = os.path.join(folder, "programs")
                    os.mkdir(programs)
                    vercel_ran = os.path.join(folder, "vercel ran")
                    if ssh:
                        stand_in(programs, "ssh.cmd", ssh)
                    stand_in(programs, "vercel.cmd", [python_line(f"open(r'{vercel_ran}', 'w').close()")])
                    ran = self.run_in(shell, before.format(programs=programs) + command, folder, on_path=programs)
                    said = ran.stdout + ran.stderr
                    self.assertFalse(os.path.exists(vercel_ran), said)
                    self.assertNotEqual(ran.returncode, 0, said)
                    self.assertIn(NOT_SENT, " ".join(said.split()), said)

    def test_the_secret_command_stops_with_an_error_when_vercel_did_not_start_or_failed(self):
        command = self.block("$secret = ", "vercel.cmd")
        cases = {  # what runs before the command, vercel's exit code, the error, and whether vercel ran
            # an earlier run's process in $vercel, which ended well, and a location outside the file system, where
            # .NET can't start vercel: $PWD.ProviderPath is no folder there
            "vercel did not start": ("$vercel = [Diagnostics.Process]::Start('cmd.exe', '/c exit 0'); "
                                     "$vercel.WaitForExit(); Set-Location HKCU:\\; ", 0, NOT_SENT, False),
            "vercel failed": ("", 1, "vercel exited with 1", True),
        }
        for shell in self.shells():
            for case, (before, code, error, runs) in cases.items():
                with self.subTest(shell=os.path.basename(shell), case=case):
                    folder = scratch(self)
                    programs = os.path.join(folder, "programs")
                    os.mkdir(programs)
                    received = os.path.join(folder, "received")
                    stand_in(programs, "ssh.cmd", [f"<nul set /p ={SECRET}", "exit /b 0"])
                    stand_in(programs, "vercel.cmd", [python_line(
                        f"import sys; open(r'{received}', 'wb').write(sys.stdin.buffer.read())"), f"exit /b {code}"])
                    ran = self.run_in(shell, before + command, folder, on_path=programs)
                    said = ran.stdout + ran.stderr
                    self.assertNotEqual(ran.returncode, 0, said)
                    self.assertIn(error, " ".join(said.split()), said)
                    self.assertEqual(os.path.exists(received), runs, said)

    def test_windows_powershell_without_a_console_hands_vercel_the_secret_as_it_is_or_runs_no_vercel(self):
        """Without a console, Windows PowerShell 5.1 can't set its input encoding, and it takes one with a byte order
        mark from the system's code page under "Use Unicode UTF-8" (here planted). The mark must not reach vercel:
        either the secret arrives as it is (PowerShell gave itself a hidden console to run ssh in, where the encoding
        can be set), or the command stops with an error and runs no vercel. PowerShell 7 never writes the mark."""
        command = self.block("$secret = ", "vercel.cmd")
        folder = scratch(self)
        programs = os.path.join(folder, "programs")
        os.mkdir(programs)
        received = os.path.join(folder, "received")
        stand_in(programs, "ssh.cmd", [f"<nul set /p ={SECRET}", "exit /b 0"])
        stand_in(programs, "vercel.cmd", [python_line(
            f"import sys; open(r'{received}', 'wb').write(sys.stdin.buffer.read())")])
        ran = self.run_in(self.shells()[0], NO_CONSOLE + command, folder, on_path=programs)
        said = f"exit code {ran.returncode}: {ran.stdout}{ran.stderr}"
        found = read_text(os.path.join(folder, NO_CONSOLE_FILE)).splitlines()  # before the command
        self.assertEqual(found, ["console freed True", "console code page 0", "byte order mark 3"], said)
        if ran.returncode == 0:
            with open(received, "rb") as f:
                self.assertEqual(f.read(), SECRET.encode("ascii"), said)
        else:
            self.assertFalse(os.path.exists(received), said)
            self.assertIn(NOT_SENT, " ".join(said.split()), said)


if __name__ == "__main__":
    unittest.main()
