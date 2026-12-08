"""The command line, the way people run it: start, status, ping, doctor, stop and --version. A Python older than
AgentCake needs gets a sentence saying so from every entry point.

    python3 -I -m unittest discover -s tests -v      (from the AgentCake folder)

Every command runs in its own process against a scratch CAKE_HOME and a free port, never the user's ~/.cake. Each
command imports its own module when it runs: `--version` loads only the settings, the words and the paths,
and the commands that need no database load no storage, judging or server. On Windows (paths.windows() stood in)
every command writes UTF-8, which a coding agent reading its output through a pipe would otherwise get in the ANSI
code page, without letters for most of the world's paths.
"""
import io, json, os, shutil, socket, subprocess, sys, tempfile, tomllib, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import agentcake  # noqa: E402
from agentcake import cli, processes, wording  # noqa: E402
from cake_server import free_port, pages_stub, stop_cake  # noqa: E402

MAIN_FILE = os.path.join(ROOT, "agentcake", "__main__.py")
AGENTCAKE = [sys.executable, "-I", MAIN_FILE]  # what bin/agentcake runs
VERSION_LINE = f"agentcake {agentcake.__version__}"
OLD_PYTHON = (3, 10, 4, "final", 0)  # one minor version below the 3.11 that pyproject.toml asks for
# What every command needs: the command line itself, the settings (and files.py, with which config.py saves them), the
# shipped data files, the words and the paths.
CORE = {"agentcake", "agentcake.cli", "agentcake.config", "agentcake.datafiles", "agentcake.files", "agentcake.paths",
        "agentcake.units", "agentcake.wording"}
# The database, the judging and the server: whatever loads one of them loads them through these.
HEAVY = {"agentcake.store", "agentcake.streams", "agentcake.judging", "agentcake.server"}
# Runs one command through cli.main in a fresh Python, then writes the agentcake modules it imported to a file.
IMPORTS_PROBE = """\
import json, sys
sys.path.insert(0, sys.argv[1])
from agentcake import cli
cli.main(sys.argv[3:])
with open(sys.argv[2], "w", encoding="utf-8") as f:
    json.dump(sorted(name for name in sys.modules if name.split(".")[0] == "agentcake"), f)
"""


def scratch_env():
    """Environment for one cake of its own: a new CAKE_HOME, a free port, and local pages to serve."""
    return dict(os.environ, CAKE_HOME=tempfile.mkdtemp(prefix="agentcake-cli-"), CAKE_PORT=str(free_port()),
                CAKE_WEB_DIR=pages_stub())


def run(command, env, *args, cwd=None):
    return subprocess.run(command + list(args), env=env, cwd=cwd, capture_output=True, text=True, encoding="utf-8")


class Sentence(unittest.TestCase):
    """`agentcake sentence` prints the sentence the local page shows, in English, as the page does."""

    def test_it_prints_the_english_sentence(self):
        env = scratch_env()
        self.addCleanup(shutil.rmtree, env["CAKE_HOME"], True)
        out = run(AGENTCAKE, env, "sentence")
        self.assertEqual(out.returncode, 0, out.stderr)
        first = wording.text("site_sentence", launcher="LAUNCHER").split("LAUNCHER")[0]
        self.assertTrue(out.stdout.startswith(first), out.stdout[:120])
        self.assertIn(wording.product()["guide"], out.stdout)
        self.assertFalse(any("\u4e00" <= ch <= "\u9fff" for ch in out.stdout), "no Chinese")


class OutputOnWindows(unittest.TestCase):
    """main()'s stdout and stderr, standing in for a pipe in Windows' ANSI code page (cp1252 here)."""

    PATH = "C:\\Users\\\u793a\u4f8b\\.cake"  # a user folder whose letters cp1252 does not have

    def run_on(self, windows):
        out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
        err = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="backslashreplace")
        with mock.patch.object(cli.paths, "windows", return_value=windows), mock.patch.object(sys, "stdout", out), \
                mock.patch.object(sys, "stderr", err):
            self.assertEqual(cli.main(["--version"]), 0)
        return out, err

    def test_on_windows_both_write_utf8_and_keep_their_error_handlers(self):
        out, err = self.run_on(windows=True)
        self.assertEqual([(stream.encoding, stream.errors) for stream in (out, err)],
                         [("utf-8", "strict"), ("utf-8", "backslashreplace")])
        print(self.PATH, file=out)
        out.flush()
        self.assertIn(self.PATH.encode("utf-8"), out.buffer.getvalue())

    def test_elsewhere_they_are_left_as_they_are(self):
        out, err = self.run_on(windows=False)
        self.assertEqual((out.encoding, err.encoding), ("cp1252", "cp1252"))


class Version(unittest.TestCase):
    def setUp(self):
        self.env = scratch_env()
        self.addCleanup(shutil.rmtree, self.env["CAKE_HOME"], True)

    def test_version_flag_prints_the_package_version(self):
        out = run(AGENTCAKE, self.env, "--version")
        self.assertEqual((out.returncode, out.stdout.strip()), (0, VERSION_LINE))

    def test_python_dash_m_runs_the_package(self):
        # -m finds agentcake on sys.path: here the current folder; for an installed wheel, site-packages
        out = run([sys.executable, "-m", "agentcake"], self.env, "--version", cwd=ROOT)
        self.assertEqual((out.returncode, out.stdout.strip()), (0, VERSION_LINE))

    @unittest.skipIf(os.name == "nt", "bin/agentcake is a sh script, which Windows cannot run: there the wheel's "
                     "agentcake.exe or python -m agentcake (test_python_dash_m_runs_the_package) starts AgentCake")
    def test_bin_agentcake_launcher(self):
        out = run([os.path.join(ROOT, "bin", "agentcake")], self.env, "--version")
        self.assertEqual((out.returncode, out.stdout.strip()), (0, VERSION_LINE))


class CommandsImportWhatTheyRun(unittest.TestCase):
    """Every command is a Python process of its own: importing every command's module made each of them, --version
    too, load the server, the judging and the storage first (0.35 s of a 0.7 s start)."""

    def setUp(self):
        self.env = scratch_env()
        self.addCleanup(shutil.rmtree, self.env["CAKE_HOME"], True)

    def modules_after(self, *args):
        listing = os.path.join(self.env["CAKE_HOME"], "modules.json")
        out = subprocess.run([sys.executable, "-I", "-c", IMPORTS_PROBE, ROOT, listing, *args], env=self.env,
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        with open(listing, encoding="utf-8") as f:
            return set(json.load(f))

    def test_version_loads_only_the_settings_the_words_and_the_paths(self):
        self.assertEqual(self.modules_after("--version"), CORE)

    def test_commands_that_need_no_database_load_no_storage_judging_or_server(self):
        for args in (["help"], ["status"], ["stop"], ["config", "get"], ["secret", "print"], ["snippet"],
                     ["sentence"], ["setup", "--print"], ["logs", "formats"]):
            with self.subTest(command=" ".join(args)):
                self.assertEqual(self.modules_after(*args) & HEAVY, set())


class Lifecycle(unittest.TestCase):
    """One cake started with `start` and checked with status, ping and doctor; stopped afterwards."""

    @classmethod
    def setUpClass(cls):
        cls.env = scratch_env()
        run(AGENTCAKE, cls.env, "config", "set", "lists_auto_update", "false")  # a test never goes online (updates.py)
        cls.started = run(AGENTCAKE, cls.env, "start")

    @classmethod
    def tearDownClass(cls):
        run(AGENTCAKE, cls.env, "stop")
        shutil.rmtree(cls.env["CAKE_HOME"], ignore_errors=True)

    def test_start_names_the_local_page(self):
        self.assertEqual(self.started.returncode, 0, self.started.stdout)
        self.assertIn(f"http://127.0.0.1:{self.env['CAKE_PORT']}/", self.started.stdout)

    def test_status_prints_the_health_answer(self):
        out = run(AGENTCAKE, self.env, "status")
        self.assertEqual(out.returncode, 0, out.stdout)
        health = json.loads(out.stdout)
        self.assertTrue(health["ok"])
        self.assertEqual(health["version"], agentcake.__version__)
        self.assertEqual(health["home"], self.env["CAKE_HOME"])

    def test_doctor_passes_after_ping(self):
        self.assertEqual(run(AGENTCAKE, self.env, "ping").returncode, 0)
        out = run(AGENTCAKE, self.env, "doctor")
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertNotIn("[FAIL]", out.stdout)


class Stop(unittest.TestCase):
    def test_stop_ends_the_background_cake(self):
        env = scratch_env()
        self.addCleanup(shutil.rmtree, env["CAKE_HOME"], True)
        self.addCleanup(stop_cake, env)  # one this test did not stop
        self.assertEqual(run(AGENTCAKE, env, "start").returncode, 0)
        self.assertEqual(run(AGENTCAKE, env, "stop").returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(env["CAKE_HOME"], "cake.pid")))
        self.assertEqual(run(AGENTCAKE, env, "status").returncode, 1)

    def test_stop_returns_once_the_cake_has_exited_and_left_its_port(self):
        """stop used to say "stopped" right after asking, while the server still ran for about half a second, so a
        start straight after could find the port taken."""
        env = scratch_env()
        self.addCleanup(shutil.rmtree, env["CAKE_HOME"], True)
        self.addCleanup(stop_cake, env)  # one this test did not stop
        self.assertEqual(run(AGENTCAKE, env, "start").returncode, 0)
        with open(os.path.join(env["CAKE_HOME"], "cake.pid"), encoding="utf-8") as f:
            pid = int(f.read())
        self.assertEqual(run(AGENTCAKE, env, "stop").returncode, 0)
        self.assertFalse(processes.alive(pid), "the server still runs")  # on Windows os.kill(pid, 0) is a Ctrl+C
        with socket.socket() as listener:
            if os.name != "nt":  # as the server binds it (http.server), past connections still closing; on Windows
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # it would bind a port in use too
            listener.bind(("127.0.0.1", int(env["CAKE_PORT"])))


class Arguments(unittest.TestCase):
    """--help after a command prints its usage, and an option the command does not take is refused: neither starts,
    stops, migrates or pings anything, nor writes into the data folder (`serve --help` used to start a server on the
    user's ~/.cake and port)."""

    ANSWER_S = 30  # far longer than any of these takes; a command still running by then started something

    def answer(self, *args):
        env = scratch_env()
        self.addCleanup(shutil.rmtree, env["CAKE_HOME"], True)
        self.addCleanup(run, AGENTCAKE, env, "stop")  # in case `start` did start one
        try:
            out = subprocess.run(AGENTCAKE + list(args), env=env, capture_output=True, text=True, encoding="utf-8",
                                 timeout=self.ANSWER_S)
        except subprocess.TimeoutExpired:
            self.fail(f"agentcake {' '.join(args)} was still running after {self.ANSWER_S} s")
        self.assertEqual(os.listdir(env["CAKE_HOME"]), [], f"agentcake {' '.join(args)} wrote into the data folder")
        return out

    def test_help_after_a_command_prints_the_help(self):
        for command in ("serve", "start", "stop", "migrate", "ping", "doctor", "setup", "status"):
            with self.subTest(command):
                out = self.answer(command, "--help")
                self.assertEqual((out.returncode, out.stdout), (0, cli.help_text() + "\n"))

    def test_help_after_a_command_with_a_usage_line_prints_that_line(self):
        for command in ("config", "secret", "lists", "delete"):
            with self.subTest(command):
                out = self.answer(command, "-h")
                self.assertEqual((out.returncode, out.stdout.strip()), (0, wording.text(f"{command}_usage")))

    def test_a_word_the_command_does_not_take_is_named(self):
        """The command is known, so not "unknown command": the word it does not take is named."""
        for args, word in ((("status", "bogus"), "bogus"), (("serve", "--port", "9"), "--port"),
                           (("start", "--foreground"), "--foreground"), (("migrate", "--force"), "--force"),
                           (("setup", "--print", "--sites"), "--sites")):
            with self.subTest(args):
                out = self.answer(*args)
                self.assertEqual((out.returncode, out.stdout.strip()),
                                 (2, wording.text("option_unknown", subcommand=args[0], word=word)))

    def test_an_option_without_its_value_says_it_needs_one(self):
        for args in (("doctor", "--dir"), ("doctor", "--url"), ("setup", "--site", "--dir")):
            with self.subTest(args):
                out = self.answer(*args)
                self.assertEqual((out.returncode, out.stdout.strip()),
                                 (2, wording.text("option_needs_value", subcommand=args[0], word=args[-1])))


def run_in_python(version_info, entry, env, *args):
    """entry run as a script, as bin/agentcake runs __main__.py, by a Python that says it is version_info: the
    version is replaced before the entry's first line runs, so whatever the entry imports sees it too."""
    code = (f"import runpy, sys; sys.version_info = {version_info!r}; sys.argv = [{entry!r}, *{list(args)!r}]; "
            f"runpy.run_path({entry!r}, run_name='__main__')")
    return subprocess.run([sys.executable, "-I", "-c", code], env=env, capture_output=True, text=True, encoding="utf-8")


class OlderPython(unittest.TestCase):
    """AgentCake needs the Python that data/product.json names (pyproject.toml's requires-python says the same)."""

    def setUp(self):
        self.env = scratch_env()
        self.addCleanup(shutil.rmtree, self.env["CAKE_HOME"], True)

    def assert_told_to_upgrade(self, out):
        self.assertEqual((out.returncode, out.stdout), (1, ""), out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertIn(f"Python {wording.product()['python']} or newer", out.stderr)
        self.assertIn("3.10.4", out.stderr)  # the version in use, so the reader knows which Python is too old
        self.assertEqual(os.listdir(self.env["CAKE_HOME"]), [])  # the command itself never ran

    def test_bin_agentcake_entry_says_to_upgrade(self):
        self.assert_told_to_upgrade(run_in_python(OLD_PYTHON, MAIN_FILE, self.env, "--version"))

    def test_the_minimum_version_runs(self):
        minimum = tuple(int(part) for part in wording.product()["python"].split("."))
        out = run_in_python((*minimum, 0, "final", 0), MAIN_FILE, self.env, "--version")
        self.assertEqual((out.returncode, out.stdout.strip()), (0, VERSION_LINE), out.stderr)

    def test_pyproject_requires_the_same_python(self):
        with open(os.path.join(ROOT, "pyproject.toml"), "rb") as f:
            requires = tomllib.load(f)["project"]["requires-python"]
        self.assertEqual(requires, ">=" + wording.product()["python"])


if __name__ == "__main__":
    unittest.main()
