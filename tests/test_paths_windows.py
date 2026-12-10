"""paths on Windows, run here with paths.windows() stood in on macOS and Linux; test_paths.py has the rest.

    python3 -I -m unittest discover -s tests -p test_paths_windows.py -v      (from the AgentCake folder)

The command people are told to run is PowerShell's: each path in single quotes, a quote inside one doubled (the curly
ones too, which PowerShell takes for it), and the call operator & in front; there is no bin/agentcake to run (an sh
script), a .pyz is known by its ending in any letter case, and pip's and uv's agentcake.exe start Python with their own
path minus .exe as argv[0], so the .exe is found by adding it back. Pages show the home folder as ~\\ (compared without
regard to letter case, a / taken for \\ as Windows takes it) and, in the commands they show, as $env:USERPROFILE in
double quotes, which PowerShell expands where it passes a ~ on unchanged. The data folder is made with mode 0o700
there, which Python 3.12.4 and later on Windows turn into an access list of its owner only (os.stat cannot show it:
those tests skip on Windows itself, where one checks that the mode is asked for), and `lists update` makes it before
the update writes there. Every run uses a scratch CAKE_HOME (test_paths.Scratch).
"""
import os
import shutil
import stat
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentcake import config, edge_secret, paths, store  # noqa: E402
from test_paths import ROOT, Scratch  # noqa: E402

NO_MODE_BITS = "Windows has no mode bits: os.stat gives every folder 0o777 (its access list is read with icacls)"


class OnWindows(Scratch):
    """paths on Windows, run here with paths.windows() stood in: the paths are made up where no file is needed."""

    HOME = "C:\\Users\\Jane Doe"
    PYTHON = HOME + "\\AppData\\Local\\Python\\pythoncore-3.14-64\\python.exe"

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(paths, "windows", return_value=True),
                      mock.patch.dict(os.environ, {"USERPROFILE": self.HOME})):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop(paths.PYZ_ENV, None)
        os.environ.pop(paths.COMMAND_ENV, None)

    def installed_exe(self):
        """An installed wheel's agentcake.exe in an environment's Scripts folder."""
        program = os.path.join(self.scratch, "uv tools", "Scripts", "agentcake.exe")
        os.makedirs(os.path.dirname(program))
        open(program, "wb").close()
        return program

    def test_from_a_pyz_it_is_powershells_call_of_this_python_and_the_pyz(self):
        pyz = self.build_pyz()
        with mock.patch.object(sys, "argv", [pyz, "doctor"]), mock.patch.object(sys, "executable", self.PYTHON):
            self.assertEqual(paths.launcher(), f"& '{self.PYTHON}' {paths.quoted(pyz)}")  # a user named O'Brien

    def test_a_quote_in_a_path_is_doubled_the_curly_ones_too_which_powershell_takes_for_it(self):
        for quote in "'\u2018\u2019\u201a\u201b":
            with self.subTest(quote=quote), \
                    mock.patch.object(paths, "running_pyz", return_value="C:\\cake\\agentcake.pyz"), \
                    mock.patch.object(sys, "executable", f"C:\\Users\\O{quote}Brien\\python.exe"):
                self.assertEqual(paths.launcher(),
                                 f"& 'C:\\Users\\O{quote}{quote}Brien\\python.exe' 'C:\\cake\\agentcake.pyz'")

    def test_a_pyz_is_known_by_its_ending_in_any_letter_case(self):
        upper = os.path.join(self.scratch, "AGENTCAKE-0.PYZ")
        shutil.copyfile(self.build_pyz(), upper)
        with mock.patch.object(sys, "argv", [upper, "doctor"]):
            self.assertEqual(paths.running_pyz(), upper)

    def test_there_is_no_bin_script_to_run(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "bin", "agentcake")))
        self.assertIsNone(paths.bin_script())

    def test_the_wheels_exe_is_found_from_argv0_without_exe(self):
        program = self.installed_exe()
        with mock.patch.object(sys, "argv", [program[:-len(".exe")], "doctor"]):
            self.assertEqual(paths.running_command(), program)
            self.assertEqual(paths.launcher(), "& " + paths.quoted(program))

    def test_a_server_started_from_the_wheels_exe_is_told_it(self):
        program = self.installed_exe()
        with mock.patch.object(sys, "argv", ["__main__.py", "_serve"]), \
                mock.patch.dict(os.environ, {paths.COMMAND_ENV: program}):
            self.assertEqual(paths.running_command(), program)

    def test_python_dash_m_keeps_the_bare_command_name(self):
        main_file = os.path.join(self.scratch, "site-packages", "agentcake", "__main__.py")
        with mock.patch.object(sys, "argv", [main_file, "doctor"]):
            self.assertEqual(paths.launcher(), "agentcake")

    def test_pages_show_the_home_folder_as_tilde_without_the_users_name(self):
        for shown, path in (("~\\.cake\\replays", self.HOME + "\\.cake\\replays"),
                            ("~\\.cake", "c:\\users\\JANE DOE\\.cake"),  # Windows ignores the letter case
                            ("~", self.HOME),  # the home folder itself
                            ("~/logs/site.log", "C:/Users/Jane Doe/logs/site.log"),  # Windows takes / for \\ too
                            ("C:\\Users\\Jane Doe2\\.cake", "C:\\Users\\Jane Doe2\\.cake"),  # another folder
                            ("D:\\cake", "D:\\cake")):
            with self.subTest(path):
                self.assertEqual(paths.tilde(path), shown)

    def test_a_profile_written_with_slashes_hides_the_name_too(self):
        with mock.patch.dict(os.environ, {"USERPROFILE": "C:/Users/Jane Doe/"}):
            self.assertEqual(paths.tilde("C:/Users/Jane Doe/logs/site.log"), "~/logs/site.log")
            self.assertEqual(paths.tilde(self.HOME + "\\.cake"), "~\\.cake")

    def test_a_command_a_page_shows_names_the_home_folder_the_way_powershell_expands_it(self):
        pyz = self.HOME + "\\agentcake\\agentcake.pyz"
        with mock.patch.object(paths, "running_pyz", return_value=pyz), \
                mock.patch.object(sys, "executable", self.PYTHON):
            self.assertEqual(paths.page_launcher(), '& "$env:USERPROFILE\\AppData\\Local\\Python\\pythoncore-3.14-64'
                                                    '\\python.exe" "$env:USERPROFILE\\agentcake\\agentcake.pyz"')

    def test_in_double_quotes_what_powershell_would_expand_is_escaped(self):
        pyz = self.HOME + "\\cake $1 `x \"y\" \u201cz\u201d \u201e\\agentcake.pyz"
        with mock.patch.object(paths, "running_pyz", return_value=pyz), \
                mock.patch.object(sys, "executable", "D:\\Python\\python.exe"):
            self.assertEqual(paths.page_launcher(), "& 'D:\\Python\\python.exe' "
                             "\"$env:USERPROFILE\\cake `$1 ``x `\"y`\" `\u201cz`\u201d `\u201e\\agentcake.pyz\"")

    def test_the_data_folder_is_asked_for_with_the_owner_only_mode(self):
        """The mode Python on Windows turns into the owner's access list: asked for on every system, read below."""
        with mock.patch.dict(os.environ, {"CAKE_HOME": os.path.join(self.scratch, "made")}), \
                mock.patch("os.makedirs", wraps=os.makedirs) as made:
            paths.make_home()
            made.assert_called_once_with(paths.home(), mode=paths.OWNER_ONLY_FOLDER, exist_ok=True)

    @unittest.skipIf(os.name == "nt", NO_MODE_BITS)
    def test_the_data_folder_is_made_for_its_owner_only(self):
        with mock.patch.dict(os.environ, {"CAKE_HOME": os.path.join(self.scratch, "made")}):
            paths.make_home()
            self.assertEqual(stat.S_IMODE(os.stat(paths.home()).st_mode), paths.OWNER_ONLY_FOLDER)

    def test_lists_update_makes_the_data_folder_before_the_update_writes_there(self):
        """An installed wheel's first command may be `lists update`, whose files would make the folder otherwise."""
        from agentcake import cli, updates
        order = []

        class Stop(Exception):
            """Ends the command once the update has begun."""

        def update(how):
            order.append("update")
            raise Stop

        with mock.patch.object(paths, "make_home", side_effect=lambda: order.append("home")), \
                mock.patch.object(updates, "run", side_effect=update), self.assertRaises(Stop):
            cli.lists_command(["update"])
        self.assertEqual(order, ["home", "update"])

    @unittest.skipIf(os.name == "nt", NO_MODE_BITS)
    def test_whatever_writes_first_makes_the_data_folder_for_its_owner_only(self):
        """The settings, the database and the secret each make the data folder when it is missing."""
        for name, write in (("config.json", lambda: config.save_cfg({})), ("cake.db", lambda: store.db().close()),
                            ("srv_secret", edge_secret.create_secret)):
            with self.subTest(name), mock.patch.dict(os.environ, {"CAKE_HOME": os.path.join(self.scratch, name)}):
                write()
                self.assertTrue(os.path.isfile(os.path.join(paths.home(), name)))
                self.assertEqual(stat.S_IMODE(os.stat(paths.home()).st_mode), paths.OWNER_ONLY_FOLDER)


if __name__ == "__main__":
    unittest.main()
