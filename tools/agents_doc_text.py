"""The text helpers tools/build_agents_doc.py writes docs/agents.md with: dates in words, and the lists' text made safe
for a GitHub Markdown table. A name or a pattern comes from another repository, so it must read as written: never a
link, an image or markup, never a new row, and never a code span closed early.

    day(text), month(text)  'December 2, 2026' and 'October 2026' from an ISO date or time
    cell(text)              one table cell: on one line (a line break would end the row), with '|' escaped
    plain(text)             a name or company as plain text: Markdown's and HTML's characters escaped
    code(text)              a code span that holds the text as written, whatever backticks or edge spaces it has
    table(header, rows)     a Markdown table's lines, every cell through cell()
    distinct(values)        the values in order, each once
    link(url)               a link that reads as the address without its scheme and goes where the address does
    destination(url)        a link's address as Markdown needs it to go where the address does
"""
import datetime
import re

MARKUP = re.compile(r"([\\`*_\[\]<>&~])")  # what makes Markdown or HTML of text in a table cell
DESTINATION = re.compile(r"([()\\&])")  # what ends a Markdown link's address early, or changes it (&copy; is ©)


def day(text):
    """'December 2, 2026' from an ISO date or time ('2026-12-02', '2026-12-02T01:43:51Z')."""
    when = datetime.date.fromisoformat(text[:len("2026-12-02")])
    return f"{when:%B} {when.day}, {when.year}"


def month(text):
    """'October 2026' from '2026-10' (or from a whole date, '2026-10-01')."""
    when = datetime.date.fromisoformat(f"{text[:len('2026-10')]}-01")
    return f"{when:%B} {when.year}"


def cell(text):
    """Text safe inside a Markdown table cell: one line, since a line break ends the row (and a blank line the table),
    and every '|' escaped, since GitHub splits a row on each one, even inside code."""
    return re.sub(r"\s*[\r\n]+\s*", " ", str(text)).replace("|", "\\|")


def plain(text):
    """A name or company from the lists as plain text: the lists come from other repositories, so a name such as
    '[Update](https://…)' or '<img …>' must read as written, not become a link or an image. Leaves '|' to cell()."""
    return MARKUP.sub(r"\\\1", str(text))


def code(text):
    """A code span holding text as written: its delimiter is one backtick longer than the longest run of backticks in
    the text, so none of them can close it early, and a space pads each end where GitHub drops one: beside a backtick,
    and when the text begins and ends with a space (CommonMark, code spans)."""
    fence = "`" * (max((len(run) for run in re.findall("`+", text)), default=0) + 1)
    pad = " " if "`" in text or (text[:1] == text[-1:] == " " and text.strip(" ")) else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows]


def distinct(values):
    return list(dict.fromkeys(values))


def link(url):
    """A link that reads as the address without its scheme, escaped like a name, and goes where the address does."""
    return f"[{plain(re.sub(r'^https?://', '', url))}]({destination(url)})"


def destination(url):
    """The address of a Markdown link as written: a parenthesis, a backslash or an ampersand in it is escaped, so a
    ')' doesn't end the link early and '&copy;' isn't read as '©'."""
    return DESTINATION.sub(r"\\\1", url)
