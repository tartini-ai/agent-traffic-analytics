"""What a command takes an answer of the local page for (daemon.py asks it, for start, stop, status, delete and
migrate): whether it names this data folder (here), which process (current, answers_as, names), whether it comes from
an AgentCake before 0.6.5 (older), whether the stop route took a request (acknowledges), and an error answer's own
words (said). Whatever listens on the port gives the answer, so each part is checked for what it is, and an answer is
read up to answer_max_bytes (data/local_answers.json, read): a longer one is a bad answer. An error's words are printed
as one line of printable text, cut at said_max_chars: never a terminal's escapes, line ends or megabytes. The folder
another folder's cake names (elsewhere) is printed with a question mark for each control character and each lone
surrogate (folder), which had ended stop and delete with a traceback, as no output encodes it. Every other character
stays, and the folder is never cut: the person sets CAKE_HOME to it as printed.

A folder is this one by any path or spelling (a link, another case where the disk ignores case): only the same path
written the same way needs no look, and any other is compared with os.path.samefile. Another case is looked at too:
a directory may tell case apart (on Windows, fsutil file setCaseSensitiveInfo), and there C:\\data\\Cake and
C:\\data\\cake are two folders. On Windows only this folder's own names are looked at, in another case or with / for
\\: any other path, a link's on a drive of this computer too, may lead to another computer's share, and a look would
reach the share with this user's credentials. So there any other path is no folder of this cake, a link to it too.

An AgentCake from before 0.6.5 names no process id in its health: only an answer that is ok and names a release before
the first that names it (data/processes.json), by number, is taken for one (0.6.10 is later than 0.6.5, and a number too
long for Python to read is none).
"""
import http.client
import json
import os
import re
import unicodedata

from agentcake import paths
from agentcake.datafiles import load

RELEASE = re.compile(r"[0-9]+(?:\.[0-9]+)*")  # a release number as /api/health names it: 0.6.4
SEPARATORS = re.compile(r"[\\/]+")  # Windows' between the names of a path: \ and /
ANSWER_MAX_BYTES = load("data/local_answers.json")["answer_max_bytes"]
SAID_MAX_CHARS = load("data/local_answers.json")["said_max_chars"]
NOT_SHOWN = ("Cc", "Cs")  # protocol: Unicode's general categories of a control character and of a surrogate


def read(response):
    """The JSON an answer's body holds, read up to answer_max_bytes: whatever listens on the port could send a body
    without end. ValueError for a longer one, as for one that is no JSON or nested deeper than Python's parser goes
    (its RecursionError, which went through ask() as a traceback). A body its Content-Length frames is read whole once
    that length is within the cap, so that one cut short raises http.client.IncompleteRead (read(amt) returns the part
    that came); any other body, up to one byte past the cap. A chunked body is a bad answer, unread: AgentCake frames
    every answer with its Content-Length, and http.client reads a chunk of size -1 to the end of the connection."""
    if getattr(response, "chunked", False) is True:  # http.client's word for Transfer-Encoding: chunked
        raise ValueError("a chunked answer")
    length = getattr(response, "length", None)  # what is left of its Content-Length (http.client), else None
    framed = type(length) is int
    if framed and length > ANSWER_MAX_BYTES:  # refused before it is read into memory
        raise ValueError(f"an answer longer than {ANSWER_MAX_BYTES} bytes")
    body = response.read() if framed else response.read(ANSWER_MAX_BYTES + 1)
    if len(body) > ANSWER_MAX_BYTES:
        raise ValueError(f"an answer longer than {ANSWER_MAX_BYTES} bytes")
    try:
        return json.loads(body)
    except RecursionError as error:  # no answer of AgentCake's is nested so deep
        raise ValueError("an answer nested too deep to read") from error


def older(health):
    """Whether a health answer is that of an AgentCake of this folder from before 0.6.5: ok, without the process id,
    and naming a release before the first that names it (data/processes.json), by number (0.6.10 is later than 0.6.5).
    Any other answer without the id comes from no AgentCake stop knows."""
    if not (here(health) and health.get("ok") is True and "pid" not in health):
        return False
    named = release(health.get("version"))
    return named is not None and named < release(load("data/processes.json")["first_naming_its_id"])


def release(version):
    """A release number as whole numbers, (0, 6, 10) for 0.6.10; None for anything else, a part too long for Python to
    read as a number too (sys.get_int_max_str_digits)."""
    if not (isinstance(version, str) and RELEASE.fullmatch(version)):
        return None
    try:
        return tuple(int(part) for part in version.split("."))
    except ValueError:  # a part past Python's limit: no release
        return None


def current(health):
    """Whether a health answer is that of a cake that names its process id (0.6.5 and later): ok, as /api/health always
    says, and a whole number for the id."""
    return isinstance(health, dict) and health.get("ok") is True and type(health.get("pid")) is int


def known(health):
    """Whether a command may ask the cake that gave this health answer: one that names its id (current), which the
    request names in turn, or an AgentCake before 0.6.5 (older), which names none and ignores one. Any other answer
    comes from no cake a command can check."""
    return current(health) or older(health)


def answers_as(health, pid):
    """Whether a health answer is that of process pid: a current one (current) naming the id."""
    return current(health) and health["pid"] == pid


def elsewhere(health, pid):
    """Whether a health answer is that of process pid as the cake of another data folder, which it names (a data
    folder copied with its cake.pid, say)."""
    return answers_as(health, pid) and isinstance(health.get("home"), str) and bool(health["home"]) and not here(health)


def folder(health):
    """The data folder a health answer names, as printed: each control character (a terminal's escape, a line end) and
    each lone surrogate (no output encodes one) a question mark, which no Windows path has. Every other character is
    the folder's own, a no-break space and a zero-width non-joiner too, and stays."""
    return "".join("?" if unicodedata.category(char) in NOT_SHOWN else char for char in health["home"])


def names(answer, pid):
    """Whether an answer names process pid: a whole number, as /api/stop takes it (true equals 1)."""
    return isinstance(answer, dict) and type(answer.get("pid")) is int and answer["pid"] == pid


def acknowledges(answer, pid):
    """Whether an answer to POST /api/stop is the server's word that it is stopping: exactly {"pid": <its id>}, as
    api/stop.py answers. One that names the id beside anything else (a health answer, an error) is not."""
    return isinstance(answer, dict) and set(answer) == {"pid"} and names(answer, pid)


def here(health):
    """Whether a health answer names this data folder: the same folder by any path or spelling (a link, another case
    where the disk ignores case). Only the same path written the same way needs no look, and on Windows only this
    folder's own names are looked at (the module docstring)."""
    home = health.get("home") if isinstance(health, dict) else None
    if not (isinstance(home, str) and home):
        return False
    ours = paths.home()  # absolute, as the server's own answer names its folder
    if home == ours:
        return True
    if paths.windows() and _names(home) != _names(ours):
        return False
    try:
        return os.path.samefile(home, ours)
    except (OSError, ValueError):  # a folder that is not there, or a name no path can have (a NUL)
        return False


def _names(path):
    """Windows: the names a path goes through, in order, in one case. C:\\Users\\me\\.cake and c:/users/me/.cake/ give
    the same names; C:Users\\me\\.cake (where C: was last), \\\\host\\share\\.cake, \\\\?\\C:\\Users\\me\\.cake and
    C:\\Users\\me\\.\\.cake give others."""
    return [name.lower() for name in SEPARATORS.split(path) if name]


def said(error):
    """The words of an error answer's JSON body as one line of printable text, at most said_max_chars long, or None: no
    body, one cut short or too long, not JSON, or nothing printable. A control character (a terminal's escape, a line
    end), a format one (a right-to-left override) or one no output encodes (a lone surrogate) becomes a space."""
    try:
        with error:
            words = read(error).get("error")
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        return None
    if not isinstance(words, str):
        return None
    shown = "".join(char if char.isprintable() else " " for char in words[:SAID_MAX_CHARS])
    return " ".join(shown.split()) or None
