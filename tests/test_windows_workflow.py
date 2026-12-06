""".github/workflows/windows.yml: when a windows-test-<name> branch is pushed, it runs what a pull request passes
(CONTRIBUTING.md, "Tests and checks") on GitHub's Windows machines: x64 with the oldest Python AgentCake supports and
the release's Python, Arm64 with the release's Python. Each machine reports every failure, Python keeps Windows' own
defaults, a file opened without an encoding fails the tests, the token can only read, and every action is pinned by
commit. .gitattributes checks text files out with LF line endings there too, so the tests read the same bytes as on
macOS and Linux.

    python3 -I -m unittest discover -s tests -v      (from the repository root)

The files are read as text (no YAML parser in the standard library): each check looks for the line that does the thing.
"""
import os
import re
import unittest

from release_trees import ROOT, settings

WORKFLOW = os.path.join(ROOT, ".github", "workflows", "windows.yml")
ATTRIBUTES = os.path.join(ROOT, ".gitattributes")
CONTRIBUTING = os.path.join(ROOT, "CONTRIBUTING.md")
PYPROJECT = os.path.join(ROOT, "pyproject.toml")
X64 = "windows-2025"  # GitHub's labels: Windows Server 2025 on x64
ARM64 = "windows-11-arm"  # and Windows 11 on Arm64
AFTER_SETUP = "if: ${{ !cancelled() && steps.python.outcome == 'success' }}"
# PEP 597; -W default first, since with any -W unittest no longer shows the other warnings itself, and a later -W wins
ENCODING_ERRORS = ["-X", "warn_default_encoding", "-W", "default", "-W", "error::EncodingWarning"]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def pull_request_commands():
    """The commands CONTRIBUTING.md's "Tests and checks" gives a pull request, one per line."""
    block = re.search(r"^## Tests and checks\n.*?^```sh\n(.*?)^```", read(CONTRIBUTING), re.M | re.S)
    return block.group(1).splitlines()


def on_windows(command):
    """A command of CONTRIBUTING.md as the workflow runs it: python, since python.org's Python on Windows has no
    python3, and the tests with default-encoding warnings as errors and the other warnings shown (after -I), since a
    file opened there without an encoding is read and written in the code page. CONTRIBUTING.md may already have the
    switches."""
    words = command.split()
    words[0] = "python"
    if "unittest" in words and "warn_default_encoding" not in words:
        words[words.index("-I") + 1:words.index("-I") + 1] = ENCODING_ERRORS
    return " ".join(words)


def minor(version):
    """"3.14.7" -> "3.14"."""
    return ".".join(version.split(".")[:2])


class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read(WORKFLOW)

    def test_it_runs_when_a_windows_test_branch_is_pushed_only(self):
        self.assertRegex(self.text, r'(?m)^on:\n  push:\n    branches: \["windows-test-\*"\]\n\n')

    def test_x64_runs_the_oldest_and_the_release_python_and_arm64_the_release_python(self):
        oldest = re.search(r'(?m)^requires-python = ">=([\d.]+)"$', read(PYPROJECT)).group(1)
        release = minor(settings()["toolchain"]["python"])
        machines = re.findall(r'- \{os: ([\w-]+), architecture: (\w+), python: "([\d.]+)"\}', self.text)
        self.assertEqual(sorted(machines), sorted([(X64, "x64", oldest), (X64, "x64", release),
                                                   (ARM64, "arm64", release)]))
        self.assertIn("runs-on: ${{ matrix.os }}", self.text)
        self.assertIn("python-version: ${{ matrix.python }}", self.text)
        self.assertIn("architecture: ${{ matrix.architecture }}", self.text)

    def test_it_runs_what_a_pull_request_passes_and_fails_on_a_default_encoding(self):
        commands = pull_request_commands()
        self.assertTrue(commands)
        for command in commands:
            self.assertTrue(command.startswith("python3 "), command)
            self.assertRegex(self.text, rf"(?m)^        run: {re.escape(on_windows(command))}$")
        self.assertIn("        run: python -I -X warn_default_encoding -W default -W error::EncodingWarning -m unittest "
                      "discover -s tests -v\n", self.text)

    def test_every_machine_and_every_command_reports_its_own_failures(self):
        """One machine failing does not stop the others, and one command failing does not skip the ones after it;
        none runs when the Python of the machine could not be set up."""
        self.assertIn("fail-fast: false", self.text)
        self.assertRegex(self.text, r"(?m)^      - uses: actions/setup-python@\S+ # .+\n        id: python$")
        commands = re.findall(r"(?m)^        run: python .+$", self.text)
        guarded = re.findall(rf"(?m)^        {re.escape(AFTER_SETUP)}\n        run: python .+$", self.text)
        self.assertTrue(commands)
        self.assertEqual(guarded, [f"        {AFTER_SETUP}\n{command}" for command in commands])

    def test_python_keeps_the_windows_defaults(self):
        """No UTF-8 mode and no encoding variables: the tests see the code page Windows gives a program."""
        for setting in ("PYTHONUTF8", "PYTHONIOENCODING", "-X utf8", "chcp"):
            self.assertNotIn(setting, self.text)

    def test_the_token_can_only_read_and_nothing_is_published(self):
        self.assertRegex(self.text, r"(?m)^permissions:\n  contents: read\n")
        self.assertIn("persist-credentials: false", self.text)
        for writing in ("contents: write", "id-token", "secrets.", "gh release", "upload-artifact"):
            self.assertNotIn(writing, self.text)

    def test_every_action_is_pinned_by_commit(self):
        uses = re.findall(r"uses:\s*(\S+)", self.text)
        self.assertTrue(uses)
        for action in uses:
            self.assertRegex(action, r"^[\w-]+/[\w-]+@[0-9a-f]{40}$")


class LineEndings(unittest.TestCase):
    def test_text_files_are_checked_out_with_lf_line_endings_on_every_system(self):
        self.assertIn("* text=auto eol=lf", read(ATTRIBUTES).splitlines())


if __name__ == "__main__":
    unittest.main()
