"""How `doctor` says its checks: one line each, then one line for the whole.

A check is (name, verdict, info). verdict True passes and False fails, as since 0.3.x; WARN works but needs attention
(lists past their age, another `agentcake` first on PATH); SKIP was not checked here (a sandbox in the way, the server
half of a static site, a page doctor was not given). Only a failed check fails doctor. The words are in
data/copy.en.json.
"""
import re

from agentcake.datafiles import load
from agentcake.wording import text

WARN, SKIP = "warn", "skip"
FULL_STOP = re.compile(r"\.\s")  # a full stop that ends a sentence: one with a space or a tab after it
VERDICT_WORDS = {True: "doctor_pass", False: "doctor_fail", WARN: "doctor_warn", SKIP: "doctor_skip"}


def passed(checks):
    """Whether no check failed: each passed, or was a WARN or a SKIP."""
    return all(verdict is True or verdict in (WARN, SKIP) for _, verdict, _ in checks)


def print_checks(checks):
    for check, verdict, info in checks:
        print(text("doctor_line", verdict=text(VERDICT_WORDS[verdict]), check=check, info=info))


def summary(checks, base):
    """The last line: all passed (and how many warnings), or some failed."""
    if not passed(checks):
        return text("doctor_some_failed")
    warnings = sum(1 for _, verdict, _ in checks if verdict == WARN)
    return text("doctor_all_passed_warn", count=warnings, base=base) if warnings else text("doctor_all_passed", base=base)


def skipped(keys, why):
    """A SKIP line for each of the copy keys: not checked, and why (a line it needs failed, or what it lacks)."""
    return [(text(key), SKIP, text("doctor_public_not_checked", why=why)) for key in keys]


def said(error):
    """An error's own words as a line says them: its strerror, else what it says, within data/doctor.json's
    error_words (bounded)."""
    return bounded(getattr(error, "strerror", None) or str(error), load("data/doctor.json")["error_words"])


def bounded(value, words, chars=None):
    """What a line prints of a value it did not write (a header that came, an error's own message): up to chars
    characters, up to a full stop inside it (a sentence of its own would count as one of the line's), and at most
    words words, with the sign of a cut after it (copy.en.json doctor_public_cut) when any of them cut it."""
    whole = str(value)
    kept = whole[:chars] if chars else whole
    stop = FULL_STOP.search(kept)
    kept = kept[:stop.start()] if stop else kept
    if len(kept.split()) > words:
        kept = " ".join(kept.split()[:words])
    return whole if kept == whole else text("doctor_public_cut", value=kept.rstrip())
