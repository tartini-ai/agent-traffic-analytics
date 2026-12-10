"""Which build made a copy of the lists: this version's recipe (sources.json, kinds.json) and the modules that turn it
into the lists (lists_build, lists_names, lists_keys, lists_ranges).

A dated update under <CAKE_HOME>/lists/ is used while it is at least as new as the release's own lists (lists.py). An
update another version of AgentCake made read the sources its own way, with other overrides, kinds, matching or code:
after an upgrade it can still be newer than the release's own lists, and it would undo what the release changed until
the next monthly update. So each build writes this fingerprint into the files it makes ("recipe"), and a dated copy
without this version's fingerprint isn't read: the release's own lists stay in use until this version's next update.

    current()           -> this version's fingerprint: fingerprint(FILES), read once per process
    fingerprint(files)  -> the SHA-256, as hex, of the files' names and bytes, in order, with CRLF read as LF
    check(files, own)   -> ValueError unless a dated copy's files (own False: not the release's own folder) are one
                           build of this version: each header an object with this version's fingerprint, all made at
                           the same moment ("built_at"); also when this version's build can't be read
"""
import functools
import hashlib
import os

from agentcake import paths

DETECT_DIR = os.path.dirname(os.path.abspath(__file__))
LISTS_DIR = os.path.join(paths.PACKAGE_DIR, "data", "lists")
FILES = (os.path.join(LISTS_DIR, "sources.json"), os.path.join(LISTS_DIR, "kinds.json"),
         *(os.path.join(DETECT_DIR, f"lists_{part}.py") for part in ("build", "names", "keys", "ranges")))


def fingerprint(files):
    digest = hashlib.sha256()
    for path in files:
        with open(path, "rb") as f:
            data = f.read().replace(b"\r\n", b"\n")  # a copy whose line endings were converted: the same build
        digest.update(f"{os.path.basename(path)}\0{len(data)}\0".encode("utf-8") + data)
    return digest.hexdigest()


@functools.cache
def current():
    """This version's fingerprint: the package's files don't change while it runs."""
    return fingerprint(FILES)


def check(files, own):
    """Raise ValueError when the snapshot files of a dated copy (own False) aren't one build of this version's: the
    loader then skips the copy (lists.py), and the release's own lists serve until this version's next update."""
    if own:
        return
    heads = list(files.values())
    if not all(isinstance(head, dict) for head in heads):
        raise ValueError("a file holds no header")
    try:
        ours = current()
    except OSError as error:  # a damaged install: its own lists still serve, and judging goes on
        raise ValueError(f"this version's list build can't be read: {error}") from error
    if any(head.get("recipe") != ours for head in heads):
        raise ValueError("made by another version's list build: this version's next update replaces it")
    if len({head.get("built_at") for head in heads}) != 1:
        raise ValueError("its files come from different updates")
