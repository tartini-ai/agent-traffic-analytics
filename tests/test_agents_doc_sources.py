"""docs/agents.md and what it is written from never cite a directory whose terms forbid reading it with scripts
(vouched.id and every host under it): not a company, a note, a source or a reason, in the page, in the words of its
generator (tools/agents_doc.json) or in the lists' recipe (sources.json, with AgentCake's own names). A citation is
found by its host whatever its case, a trailing dot or the way it is written: the page's "(https://…, read <date>)", a
Markdown link with or without its scheme, or a JSON string with its slashes escaped. Split from test_agents_doc.py.

    python3 -I -m unittest discover -s tests -p test_agents_doc_sources.py -v      (from the repository's folder)
"""
import json
import os
import re
import sys
import unittest
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools import build_agents_doc  # noqa: E402

PAGE = os.path.join(ROOT, "docs", "agents.md")
# A directory whose terms forbid reading it with scripts: no company or source may come from it (its host or one under
# it).
FORBIDDEN_HOST = "vouched.id"


def cites_forbidden(text):
    """Whether text links to the forbidden directory: a URL, in any case, whose host is FORBIDDEN_HOST or one under it,
    as the page cites ("(https://…, read 2026-12-05)") or as Markdown links (a comma or a ')' ends the address), with
    its scheme or without ("//vouched.id/…" is a link too), or as GitHub links a bare "www.vouched.id/…"."""
    for url in re.findall(r"(?:https?:)?//[^\s<>\"'`|,)\]]+|(?<![\w./-])www\.[^\s<>\"'`|,)\]]+", text, re.I):
        url = url if "//" in url[:8] else f"//{url}"  # www. alone: GitHub's autolink
        try:
            host = (urllib.parse.urlsplit(url).hostname or "").rstrip(".")
        except ValueError:  # an address in brackets, cut at its ']': no directory's
            continue
        if host == FORBIDDEN_HOST or host.endswith("." + FORBIDDEN_HOST):
            return True
    return False


def strings(value):
    """Every string a JSON value holds, keys included, as decoded: 'https:\\/\\/…' in a file is 'https://…'."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for name, item in value.items():
            yield name
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class ForbiddenDirectory(unittest.TestCase):
    def test_nothing_the_page_or_the_lists_are_made_from_cites_the_forbidden_directory(self):
        # every company, note, source and reason: the words, the recipe with AgentCake's own names, and the page
        for path in (build_agents_doc.WORDS_FILE, os.path.join(ROOT, "agentcake", "data", "lists", "sources.json")):
            self.assertFalse(any(cites_forbidden(text) for text in strings(json.loads(read(path)))), path)
        self.assertFalse(cites_forbidden(read(PAGE)), PAGE)

    def test_the_forbidden_directory_is_found_by_its_host(self):
        for text in ("https://vouched.id/agents", "see https://kya.vouched.id/x).", "https://WWW.Vouched.ID",
                     "HTTPS://VOUCHED.ID/x", "https://vouched.id./agents", "(https://vouched.id, read 2026-12-05)",
                     "[Vouched](//vouched.id/agents)", "see www.vouched.id/agents", "WWW.vouched.id."):
            self.assertTrue(cites_forbidden(text), text)
        escaped = json.loads('{"note": "see https:\\/\\/vouched.id\\/agents"}')  # as a JSON file may hold it
        self.assertTrue(any(cites_forbidden(text) for text in strings(escaped)))
        for text in ("https://vouched.id.example.org/", "https://notvouched.id/", "vouched.id without a link",
                     "https://[2001:db8::1]/x", "www.vouched.id.example.org", "notwww.vouched.id"):
            self.assertFalse(cites_forbidden(text), text)


if __name__ == "__main__":
    unittest.main()
