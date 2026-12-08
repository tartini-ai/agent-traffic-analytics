"""The words AgentCake prints: its name, command and minimum Python from data/product.json, and the
copy of the command line, setup, doctor, ping and the server from data/copy.en.json.

{source} is the repository at this version's tag (product.json "source", with the version filled in): a wheel or a
.pyz carries the package only, so a sentence that names SERVER.md or PRIVACY.md gives it as {source}/SERVER.md.
{guide} is INSTALL.md at the same tag as a raw file (product.json "guide"), the guide a coding agent downloads with curl
or the GitHub CLI: the page at {source}/INSTALL.md is HTML.

text(entry, **values) fills a copy entry's {placeholders} ({name}, {command} and {python} always work); an entry that
is a list of lines comes back joined into one string. raw(entry) returns an entry as it is in the file. one_line(value)
and error_line(error) give what a line of the log takes of a text it does not choose (an error's message, an address)
on one line and at most so long: data/sizes.json log_error characters. On Windows
(paths.windows) the commands people run are PowerShell's, so an entry with a Windows variant, the entry of the same
name with WINDOWS_SUFFIX after it, is used there in its place, by raw() and text() alike.
"""
from agentcake import __version__, datafiles, paths

COPY_FILE = "data/copy.en.json"
WINDOWS_SUFFIX = "_windows"  # <entry>_windows: what Windows prints instead of <entry>


def product():
    """{"name": "AgentCake", "command": "agentcake", "python": "3.11", "source": "https://github.com/…/blob/v<version>",
    "guide": "https://raw.githubusercontent.com/…/v<version>/INSTALL.md"}"""
    facts = datafiles.load("data/product.json")
    return dict(facts, **{key: facts[key].format(version=__version__) for key in ("source", "guide")})


def raw(entry):
    copy = datafiles.load(COPY_FILE)
    if paths.windows() and entry + WINDOWS_SUFFIX in copy:
        return copy[entry + WINDOWS_SUFFIX]
    return copy[entry]


def text(entry, /, **values):
    template, fill = raw(entry), dict(product(), **values)
    if isinstance(template, list):
        return "\n".join(line.format(**fill) for line in template)
    return template.format(**fill)


def one_line(value):
    """value on one line, each run of white space a single space, cut to log_error characters (data/sizes.json)."""
    return " ".join(str(value).split())[:datafiles.sizes()["max_chars"]["log_error"]]


def error_line(error):
    """An error's kind and what it says, as one_line() writes them."""
    return one_line(f"{type(error).__name__}: {error}")
