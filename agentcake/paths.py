"""Where AgentCake's files are: the data folder $CAKE_HOME and the files that ship inside the package.

Data lives in $CAKE_HOME (default ~/.cake, the folder 0.3.x used): config.json, cake.db, cake.pid, cake.log and
srv_secret are named here; replays/ (replay_chunks.py), lists/ (detect/lists.py, filled by `agentcake lists update` and
the monthly update) and updates.json (updates.py) sit next to them. The functions read $CAKE_HOME on every call instead of once at import, so a test, or a process started with
another CAKE_HOME, gets its own folder without reloading anything. The package's own files (static/, data/, schema.sql)
sit next to this module, wherever the package was installed. launcher() is the command people are told to run, whichever
way this copy was installed. The compiled local pages (web/, built with `npm run build`) are found by
web_folder(): $CAKE_WEB_DIR when it is set; else the folder a release carries inside the package (the .pyz's unpacked
copy too); else web/dist next to the package, as a checkout has it (folder names: data/web.json; read here with json,
since datafiles.py reads its files through this module). nearest_existing() is where a folder not made yet would be
made: doctor, before the first start or after the data folder was deleted, asks that one; make_home() makes the data
folder, on Windows for its owner only.

On Windows (windows()) the commands are PowerShell's: launcher() puts each path in single quotes and the call
operator & in front, there is no bin/agentcake (an sh script) to name, and an installed wheel's command is
agentcake.exe. tilde() writes the home folder as ~ in paths shown to people, and page_launcher() the command the local
pages show, which on Windows writes it as $env:USERPROFILE, since PowerShell 5.1 passes a ~ on to a program unexpanded.
"""
import functools
import json
import ntpath
import os
import re
import shlex
import sys
import zipfile

PYZ_ENV = "AGENTCAKE_PYZ"  # the .pyz a run started from, handed to the processes it starts (start_command.start)
COMMAND_ENV = "AGENTCAKE_COMMAND"  # likewise the installed wheel's command a run started from
PYZ_SUFFIX = ".pyz"  # protocol: the file name ending of a Python zip application (zipapp)
EXE_SUFFIX = ".exe"  # protocol: the file name ending of a Windows program, such as the command pip and uv install
POWERSHELL_CALL = "& "  # protocol: PowerShell's call operator: without it a quoted first word is a string
POWERSHELL_QUOTES = "'\u2018\u2019\u201a\u201b"  # protocol: what ends a single-quoted PowerShell string
POWERSHELL_EXPANDED = "`$\"\u201c\u201d\u201e"  # protocol: what a double-quoted PowerShell string expands or ends at
POWERSHELL_ESCAPE = "`"  # protocol: PowerShell's escape character
PROFILE_VARIABLE = "USERPROFILE"  # protocol: Windows' variable for the user's home folder, which expanduser reads
POWERSHELL_HOME = "$env:" + PROFILE_VARIABLE  # protocol: PowerShell's way to read that variable
OWNER_ONLY_FOLDER = 0o700  # protocol: POSIX mode rwx------; Python on Windows makes it an owner-only access list
# Windows' extended and device forms of a path, written with backslashes: \\?\ or \\.\ in front, then UNC\ and a
# network path, or a drive letter and its path (any other is a volume by its GUID, or a device)
UNC_START = ntpath.sep * 2  # protocol: a network (UNC) path starts with two backslashes
EXTENDED_PATH = re.compile(r"\\\\[?.]\\(?:(?P<unc>unc\\)|(?P<drive>[a-z]:(?:\\|$)))?", re.IGNORECASE)

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
MAIN_FILE = os.path.join(PACKAGE_DIR, "__main__.py")
STATIC_DIR = os.path.join(PACKAGE_DIR, "static")
SCHEMA_FILE = os.path.join(PACKAGE_DIR, "schema.sql")
WEB_FILE = os.path.join(PACKAGE_DIR, "data", "web.json")
PRODUCT_FILE = os.path.join(PACKAGE_DIR, "data", "product.json")


def windows():
    """Whether this is Windows, where commands are PowerShell's and paths have no owner, group or mode bits. Every
    Windows branch asks this, so a test on macOS or Linux runs one by standing in True here."""
    return os.name == "nt"


def home():
    return os.path.abspath(os.path.expanduser(os.environ.get("CAKE_HOME") or "~/.cake"))


def make_home():
    """Make the data folder when it is missing. On Windows with mode 0o700, which Python 3.12.4 and later (the fix for
    CVE-2024-4030) turn into an access list of this user, SYSTEM and the Administrators only: there srv_secret's 0o600
    only sets read-only, so the folder keeps other users out. An older Python gives the folder the access list of the
    folder it is in (python.org's Windows installers of 3.11 all came before the fix). macOS and Linux keep the mode
    the umask gives, as before."""
    if windows():
        os.makedirs(home(), mode=OWNER_ONLY_FOLDER, exist_ok=True)
    else:
        os.makedirs(home(), exist_ok=True)


def nearest_existing(path):
    """path, or the nearest path above it that exists."""
    path = os.path.abspath(path)
    while not os.path.exists(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return path


def archive():
    """The zip the package is imported from, or None. tools/releasing/pyz_main.py runs --version and help from inside
    agentcake.pyz without unpacking it into CAKE_HOME (a coding agent's sandbox may not write there), and the
    package's own files are then read from the zip (datafiles.read)."""
    found = nearest_existing(PACKAGE_DIR)
    return found if found != PACKAGE_DIR and zipfile.is_zipfile(found) else None


def sqlite_uri(path, query):
    """The URI SQLite opens path by (sqlite3.connect(uri, uri=True)), with query (mode=ro and the like) after it. The
    path is quoted, as #, ? and % mean something else in a URI: on macOS and Linux by its bytes, as the file system
    keeps the name (which need not be UTF-8: Path.as_uri's way); on Windows as urllib.request.pathname2url writes it,
    the path written plainly first (windows_uri_path). SQLite takes no server in the URI's authority, which comes after
    file:// up to the next /: a path with two slashes in front (a Windows network path, \\\\server\\share\\..., which
    Python 3.14 and 3.12.16 write //server/share/...) keeps them in the path, after an empty authority, as older
    Pythons write it (////server/share/...). urllib is imported here: every command and the .pyz's start import this
    module, and few of them open a database."""
    import urllib.parse
    import urllib.request
    if windows():
        url = urllib.request.pathname2url(windows_uri_path(path))
    else:
        url = urllib.parse.quote_from_bytes(os.fsencode(path))
    if url.startswith("//") and not url.startswith("///"):
        url = "//" + url
    return f"file:{url}?{query}"


def windows_uri_path(path):
    """A Windows path written plainly, which pathname2url converts the same in every Python: with backslashes only,
    and Windows' extended forms (\\\\?\\ or \\\\.\\ in front) of a network path and of a drive's path as the plain
    ones, \\\\server\\share\\... and C:\\..., where each Python reads them its own way (3.11 took \\\\?\\UNC\\server\\share
    for a path on the current drive). Any other such path (a volume by its GUID, a device) has no URI SQLite opens:
    ValueError, so that no other file is opened."""
    plain = path.replace(ntpath.altsep, ntpath.sep)
    extended = EXTENDED_PATH.match(plain)
    if not extended:
        return plain
    if extended.group("unc"):
        return UNC_START + plain[extended.end():]
    if extended.group("drive"):
        return plain[extended.start("drive"):]
    raise ValueError(f"SQLite opens a database by a URI, which cannot name {path}: give the data folder a path with a "
                     "drive letter or a network share's")


def config_file():
    return os.path.join(home(), "config.json")


def config_lock_file():
    """Held by each writer of config.json from its read to its write (config.writing)."""
    return os.path.join(home(), "config.lock")


def owner_lock_file():
    """Held by the process that owns the data folder: serve, or a command that writes it (locks.owner)."""
    return os.path.join(home(), "owner.lock")


def db_file():
    return os.path.join(home(), "cake.db")


def pid_file():
    return os.path.join(home(), "cake.pid")


def log_file():
    return os.path.join(home(), "cake.log")


def secret_file():
    return os.path.join(home(), "srv_secret")


def web_folder(package_dir=PACKAGE_DIR):
    """The compiled local pages (not part of the data folder, so not a *_dir like the others here)."""
    if os.environ.get("CAKE_WEB_DIR"):
        return os.path.abspath(os.path.expanduser(os.environ["CAKE_WEB_DIR"]))
    folders = _web_folders()
    released = os.path.join(package_dir, folders["release"])
    if os.path.isdir(released):
        return released
    return os.path.join(os.path.dirname(package_dir), *folders["checkout"])


@functools.lru_cache(maxsize=None)
def _web_folders():
    with open(WEB_FILE, encoding="utf-8") as f:
        return json.load(f)["folders"]


@functools.lru_cache(maxsize=None)
def _command_name():
    """The command's name, data/product.json "command" (read here with json, as data/web.json is)."""
    with open(PRODUCT_FILE, encoding="utf-8") as f:
        return json.load(f)["command"]


def running_pyz():
    """The .pyz AgentCake runs from, by its full path, or None. The .pyz unpacks the package under
    $CAKE_HOME/pyz/ and runs it in the same process, so the script this process was started with is the .pyz; a process
    started from such a run (start_command.start, or a bootstrap that starts a new Python) is told it in $AGENTCAKE_PYZ.
    On Windows its name may end in .pyz in any letter case, as Windows does not tell them apart."""
    for candidate in (sys.argv[0] if sys.argv else "", os.environ.get(PYZ_ENV, "")):
        if (candidate.lower() if windows() else candidate).endswith(PYZ_SUFFIX) and zipfile.is_zipfile(candidate):
            return os.path.abspath(candidate)
    return None


def running_command():
    """The `agentcake` command an installed wheel put in its environment's bin folder (pip, pipx, uv), by its full path,
    when this process was started with it, or None. That folder may be on no PATH (uv's often is not), so people are
    told to run the command by this path. A process started from such a run (start_command.start) is told it in
    $AGENTCAKE_COMMAND, since its own argv names agentcake/__main__.py."""
    for candidate in (sys.argv[0] if sys.argv else "", os.environ.get(COMMAND_ENV, "")):
        program = _installed_program(candidate)
        if program:
            return os.path.abspath(program)
    return None


def _installed_program(candidate):
    """The installed command's file that candidate names, or None. On Windows it is agentcake.exe, which starts Python
    with its own path minus .exe as argv[0], as pip's and uv's launchers do: .exe is added back (in any letter case
    candidate has, as Windows does not tell them apart)."""
    if not windows():
        return candidate if os.path.basename(candidate) == _command_name() and os.path.isfile(candidate) else None
    stem = candidate[:-len(EXE_SUFFIX)] if candidate.lower().endswith(EXE_SUFFIX) else candidate
    named = ntpath.basename(stem).lower() == _command_name().lower()
    return stem + EXE_SUFFIX if named and os.path.isfile(stem + EXE_SUFFIX) else None


def bin_script():
    """bin/agentcake of this release folder or checkout, or None (an installed wheel, the .pyz's unpacked copy, and
    Windows, where that sh script does not run)."""
    if windows():
        return None
    script = os.path.join(os.path.dirname(PACKAGE_DIR), "bin", "agentcake")
    return script if os.path.isfile(script) else None


def _launcher_words():
    """The paths launcher() is made of, or None when it is the bare command name."""
    pyz = running_pyz()
    if pyz:
        return [sys.executable, pyz]
    script = bin_script() or running_command()
    return [script] if script else None


def launcher():
    """The command people are told to run, a command line that works from any folder: when AgentCake runs from
    its .pyz, this Python and the .pyz, both by their full paths (the unpacked copy has no bin/, `agentcake` may be on
    no PATH, and the python3 on PATH may be too old); bin/agentcake of this release folder or checkout, by its full
    path; an installed wheel's command by its full path (running_command); else the bare command name:
    `python3 -m agentcake` started this run, which SERVER.md's alias and docker exec give that name."""
    words = _launcher_words()
    return command_line(words) if words else _command_name()


def quoted(word):
    """word as one word of a command line: sh's quoting (shlex.quote), or on Windows PowerShell's single quotes, in
    which a quote character is doubled and nothing else is special."""
    if not windows():
        return shlex.quote(word)
    return "'" + "".join(char + char if char in POWERSHELL_QUOTES else char for char in word) + "'"


def command_line(words):
    """A command line of words, the first one the program: on Windows with the call operator in front, as quoted()
    puts every path in quotes there."""
    line = " ".join(quoted(word) for word in words)
    return POWERSHELL_CALL + line if windows() else line


def page_launcher():
    """launcher() as the local pages show it, without the user's name: a path in the home folder starts with ~, which
    sh expands back where it is outside quotes; PowerShell 5.1 passes a ~ on to a program unexpanded, so on Windows such
    a path starts with $env:USERPROFILE, in double quotes, which PowerShell expands."""
    words = _launcher_words()
    if not words:
        return _command_name()
    line = " ".join(_page_word(word) for word in words)
    return POWERSHELL_CALL + line if windows() else line


def _page_word(path):
    """A path of page_launcher(): in the home folder, ~/ and the rest as sh quotes it; on Windows, in the home folder
    that $env:USERPROFILE names, that variable and the rest in double quotes, with what PowerShell would expand there
    escaped (letter cases compared as Python compares Windows paths, ntpath.normcase); elsewhere as quoted() writes
    it."""
    prefix = _home_prefix() if not windows() or os.environ.get(PROFILE_VARIABLE) else None
    flavour = ntpath if windows() else os.path
    if not prefix or flavour.normcase(path[:len(prefix)]) != flavour.normcase(prefix):
        return quoted(path)
    if not windows():
        return "~" + os.sep + shlex.quote(path[len(prefix):])
    rest = "".join(POWERSHELL_ESCAPE + char if char in POWERSHELL_EXPANDED else char for char in path[len(prefix):])
    return '"' + POWERSHELL_HOME + ntpath.sep + rest + '"'


def _home_prefix():
    """The home folder and the separator after it, as the paths in it start; None when there is nothing to hide (no
    home folder, or the root folder)."""
    flavour = ntpath if windows() else os.path
    folder = flavour.expanduser("~")
    if folder == "~" or flavour.dirname(folder) == folder:
        return None
    return folder.rstrip(flavour.sep + (flavour.altsep or "")) + flavour.sep


def in_home(path):
    """Whether path is the home folder or a path in it, both where their links lead (on Windows in any letter case)."""
    prefix = _home_prefix()
    if not prefix:
        return False
    flavour = ntpath if windows() else os.path
    path, home = (flavour.normcase(flavour.join(os.path.realpath(folder), "")) for folder in (path, prefix))
    return path.startswith(home)


def inside_home(path):
    """Whether path, where its links lead, is in a folder of the home folder at any depth: not the home folder itself,
    which can be a service account's data folder (the Dockerfile's and SERVER.md's cake account: /var/lib/cake). By
    the paths' words (in_home), and else by what the file system says is the same folder (os.path.samestat) for each
    folder path is in, so that letter case on a file system that ignores it and Windows' long-path prefix do not hide
    the home folder; not where the home folder has no file number (st_ino 0, on some network shares), as there any two
    folders would be the same."""
    prefix = _home_prefix()
    if not prefix:
        return False
    home, folder = os.path.realpath(prefix), os.path.realpath(path)
    if in_home(folder):
        flavour = ntpath if windows() else os.path
        return flavour.normcase(folder) != flavour.normcase(home)
    try:
        own = os.stat(home)
    except OSError:
        return False
    parent = os.path.dirname(folder)
    while own.st_ino and parent != folder:
        try:
            if os.path.samestat(os.stat(parent), own):
                return True
        except OSError:
            pass
        folder, parent = parent, os.path.dirname(parent)
    return False


def tilde(s):
    """Pages show the home folder as ~ (no user name on screen); the shell expands ~ back. On Windows paths are
    separated with \\ (or /, which Windows takes too, kept as it was written) and compared without regard to letter
    case."""
    prefix = _home_prefix()
    if not prefix:
        return s
    flavour = ntpath if windows() else os.path
    if flavour.normcase(s) == flavour.normcase(prefix.rstrip(flavour.sep)):  # the home folder itself
        return "~"
    if not windows():
        return s.replace(prefix, "~" + os.sep)
    either = "".join("[\\\\/]" if char in "\\/" else re.escape(char) for char in prefix)
    return re.sub(either, lambda found: "~" + found.group(0)[-1], s, flags=re.IGNORECASE)
