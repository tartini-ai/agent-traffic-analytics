"""What the tests of docs/manual-install.md and its Chinese translation share, so that each of their modules does one
job: where the documents are, how a document of the repository is read, how a manual's parts, code blocks, tables,
headings, paragraphs, sentences and numbered steps are found, and what the command line's code says about its
commands, its words, its default data folder and the lines that doctor leaves to the server on a computer that names
one. tests/test_manual_install_docs.py, tests/test_manual_uninstall_docs.py, tests/test_manual_upgrade_docs.py and
tests/test_server_upgrade_docs.py use it; it holds no test.

Every document is read through read_here: only a plain file of the repository, reached without a symbolic link, is
opened.
"""
import ast
import contextlib
import datetime
import io
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import config, doctor, doctor_public  # noqa: E402  (needs the path above)
from agentcake.cli import OPTIONS, WITH_VALUE, stray_option  # noqa: E402
from agentcake.doctor_lines import VERDICT_WORDS  # noqa: E402
from agentcake.wording import raw  # noqa: E402
from cake_server import ROOT, free_port, read  # noqa: E402
from doctor_public_fixtures import FakeNet  # noqa: E402
from test_install_docs import INSTALL_MD, code_blocks, part, release_tag, repositories, section  # noqa: E402

MANUAL_EN = os.path.join(ROOT, "docs", "manual-install.md")
MANUAL_ZH = os.path.join(ROOT, "docs", "locales", "zh-CN", "manual-install.md")
SERVER_MD = os.path.join(ROOT, "SERVER.md")
PATHS_PY = os.path.join(ROOT, "agentcake", "paths.py")
# The settings that make a computer name its AgentCake server (site_setup.names_a_server): on the subdomain route,
# and on a path of the site's own.
NAMING_ROUTES = ({"public_url": "https://cake.example.com", "path_prefix": "/cake"}, {"path_prefix": "/cake"})

# One fenced code block exactly as written: its fences, its language and every line between them.
FENCED = re.compile(r"^[ \t]*```[^\n]*\n.*?^[ \t]*```[ \t]*$", re.M | re.S)
INLINE_CODE = re.compile(r"`([^`\n]+)`")
# A fenced code block (its lines) or an inline code, whichever comes first in the text.
SHOWN = re.compile(r"^[ \t]*```[^\n]*\n(.*?)^[ \t]*```|`([^`\n]+)`", re.M | re.S)


def fenced(markdown):
    """Each fenced code block of a text, exactly as written, in the text's order."""
    return FENCED.findall(markdown)


def manual_part(markdown, level, heading):
    """The text under a `## heading` (section) or a `### heading` (part)."""
    return section(markdown, heading) if level == "##" else part(markdown, heading)


def parts_blocks(markdown, parts):
    """The fenced code blocks of the given parts, part after part."""
    return [block for level, name in parts for block in fenced(manual_part(markdown, level, name))]


def heading_starts(markdown, parts):
    """Where each (level, heading) of parts begins in a text."""
    return [re.search(rf"^{level} {re.escape(name)}\n", markdown, re.M).start() for level, name in parts]


def table_rows(markdown, header):
    """The cells of each row of the table under the header line `header`."""
    lines = markdown.splitlines()
    rows = []
    for line in lines[lines.index(header) + 2:]:  # the header, then its line of dashes
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def anchors(markdown):
    """The anchors GitHub gives a document's headings: lower case, punctuation dropped, spaces as dashes, a number
    after a repeated one. Code blocks are left out: their lines that start with # are comments."""
    prose = re.sub(r"^[ \t]*```.*?^[ \t]*```", "", markdown, flags=re.M | re.S)
    found, seen = set(), {}
    for heading in re.findall(r"^#{1,6} (.+?)[ \t]*$", prose, re.M):
        slug = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        found.add(f"{slug}-{seen[slug]}" if slug in seen else slug)
        seen[slug] = seen.get(slug, 0) + 1
    return found


def chinese_date(english):
    """"November 20, 2026" as the Chinese manual writes it: "2026 年 11 月 20 日"."""
    day = datetime.datetime.strptime(english, "%B %d, %Y")
    return f"{day.year} 年 {day.month} 月 {day.day} 日"


def default_data_folder():
    """The data folder paths.home() falls back to without CAKE_HOME, read from its code. A test never calls it without
    CAKE_HOME: the person's own data folder is theirs, and no test computes, reads or lists it."""
    home, = (node for node in ast.parse(read_here(PATHS_PY)).body
             if isinstance(node, ast.FunctionDef) and node.name == "home")
    default, = {node.value for node in ast.walk(home)
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith("~")}
    return default


def windows_path(path):
    """A path in the user folder, ~/..., as a PowerShell command writes it: "$env:USERPROFILE\\...", in double quotes,
    which PowerShell expands (Windows PowerShell 5.1 passes a ~ on to a program unchanged)."""
    if not path.startswith("~/"):
        raise AssertionError(f"not in the user folder: {path}")
    return '"$env:USERPROFILE\\' + path[2:].replace("/", "\\") + '"'


def commands(markdown):
    """Every line of every code block."""
    return [line for block in code_blocks(markdown) for line in block]


def shown_in_order(markdown):
    """Each line of each code block and each inline code, in the order of the text."""
    found = []
    for match in SHOWN.finditer(markdown):
        block, inline = match.groups()
        found += [line.strip() for line in block.splitlines() if line.strip()] if block is not None else [inline]
    return found


def paragraphs(markdown):
    """Each paragraph outside the code blocks, its lines joined with spaces."""
    return [" ".join(text.split()) for text in re.split(r"\n[ \t]*\n", FENCED.sub("", markdown)) if text.strip()]


def prose_sentences(markdown, chinese):
    """(paragraph number, sentence) for each sentence outside the code blocks, the lines of a list item or of a
    paragraph joined."""
    found = []
    for number, paragraph in enumerate(re.split(r"\n[ \t]*\n", FENCED.sub("", markdown))):
        for item in re.split(r"\n(?=[ \t]*(?:[-*+]|\d+\.) |#)", paragraph):
            text = " ".join(item.split())
            split = re.split(r"(?<=。)" if chinese else r"(?<=[.?!])\s+(?=[A-Z`\[*])", text)
            found += [(number, sentence) for sentence in split if sentence]
    return found


def position(markdown, sentence):
    """Where a sentence of prose_sentences begins in the text, whatever its line breaks."""
    return re.search(r"\s+".join(map(re.escape, sentence.split()[:8])), markdown).start()


def numbered_steps(markdown):
    """The first paragraph of each numbered step, with its indented lines, in the order a reader sees them."""
    return re.findall(r"^\d+\. (.*(?:\n {3}\S.*)*)", markdown, re.M)


def whole_steps(markdown):
    """Each numbered step with all that it holds, its code blocks and later paragraphs too, up to the next step or
    heading."""
    return re.findall(r"^\d+\. (.*?)(?=^\d+\. |^#|\Z)", markdown, re.M | re.S)


def whole_command(words):
    """Whether the words after `agentcake` make a command that the command line runs as it is: `--version`; one of
    cli.OPTIONS' commands with only its options, each that takes a value with a value that is not another option;
    `config set` with a key and a value that config.coerce accepts, as the command line checks it; `config get`. A code
    block holds only such commands: the reader pastes them."""
    command, rest = words[0], words[1:]
    if command == "--version":
        return not rest
    if command in OPTIONS:
        values = [rest[at + 1] for at, word in enumerate(rest[:-1]) if word in WITH_VALUE]
        return stray_option(rest, OPTIONS[command]) is None and not any(v.startswith("-") for v in values)
    if command == "config" and rest[:1] == ["set"] and len(rest) >= 3:
        try:
            config.coerce(rest[1], " ".join(rest[2:]))
        except (KeyError, ValueError):
            return False
        return True
    return command == "config" and rest == ["get"]


def without_links(path):
    """Whether path, spelled inside the repository, reaches its file with no symbolic link on the way: each folder
    from the repository's root down and the file itself, looked at with lstat, which never follows a link. So nothing
    outside the repository is looked at, and a link out of it is refused before its file is opened."""
    step = ROOT
    for name in os.path.relpath(path, ROOT).split(os.sep):
        step = os.path.join(step, name)
        if os.path.islink(step):
            return False
    return True


def read_here(path):
    """A file of the repository, opened only after without_links has looked at its way from the root: a document of
    the repository that became a symbolic link, or a path out of it, is refused before anything is read."""
    path = os.path.normpath(path)
    if os.path.commonpath([ROOT, path]) != ROOT or not without_links(path):
        raise AssertionError(f"{path} is not a plain file of the repository")
    return read(path)


def doctor_tags():
    """How doctor's lines begin, one tag a verdict: "[PASS]" and the others."""
    return {raw("doctor_line").format(verdict=raw(word), check="", info="").split()[0]
            for word in VERDICT_WORDS.values()}


def skipped_by_a_computer_that_names(route):
    """What `agentcake doctor` leaves to the server on a computer that names one by route's settings: (how many of its
    lines come first as SKIPs, the checks of the last of those and of each later SKIP). It runs with a data folder of
    its own, a free port where nothing listens and no name resolving (doctor_public_fixtures)."""
    home = tempfile.mkdtemp(prefix="cake-test-")
    try:
        with mock.patch.dict(os.environ, {"CAKE_HOME": home, "CAKE_PORT": str(free_port())}), \
                mock.patch.object(doctor_public, "Network", lambda: FakeNet(None, {}, {})), \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            config.save_user(site_key="ck_manualdocs", **route)
            doctor.doctor()
    finally:
        shutil.rmtree(home, True)
    skip = raw("doctor_line").format(verdict=raw("doctor_skip"), check="", info="").split()[0]
    lines = [(tag, rest.split(": ", 1)[0]) for tag, _, rest in
             (line.partition(" ") for line in printed.getvalue().splitlines()) if tag in doctor_tags()]
    first = next(i for i, (tag, _) in enumerate(lines) if tag != skip)
    return first, tuple(check for tag, check in lines[first - 1:] if tag == skip)


class ManualDocuments(unittest.TestCase):
    """INSTALL.md and both manuals, read once for each class of tests; manuals gives each manual's text by its path."""

    @classmethod
    def setUpClass(cls):
        cls.install, cls.en, cls.zh = read_here(INSTALL_MD), read_here(MANUAL_EN), read_here(MANUAL_ZH)
        cls.manuals = {MANUAL_EN: cls.en, MANUAL_ZH: cls.zh}
        cls.version, cls.tag = release_tag()
        cls.repository, = repositories(cls.install)
