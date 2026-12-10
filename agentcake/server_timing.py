"""The Server-Timing response header as a browser reads it (the W3C Server Timing spec): its entries, each a name and
a description, as the page's navigation entry gives them to cake.js. doctor reads the token there as cake.js does
(doctor_live.cake_token).

Entries are separated by commas and an entry's parameters by semicolons, both outside double-quoted strings, in which
a backslash escapes the next character. A parameter's value is a token or a quoted string (its escapes undone), a
parameter without one is empty, a parameter's name counts in any case, and of an entry's desc parameters the first
counts. The middlewares split the header the same way (edge/python/cake_edge.py _entries, edge/node/lib/timing.js).
"""
import re

QUOTE, ESCAPE = '"', "\\"
DESCRIPTION = "desc"  # protocol: the Server Timing spec's description parameter
ESCAPED = re.compile(r"\\(.)", re.DOTALL)


def timing_entries(value):
    """[(name, description)] of a Server-Timing value, in order: "" for an entry without a description."""
    found = []
    for entry in outside_quotes(value, ","):
        name, *parameters = [part.strip() for part in outside_quotes(entry, ";")]
        if not name:
            continue
        description = None
        for parameter in parameters:
            key, _, written = parameter.partition("=")
            if key.strip().lower() == DESCRIPTION and description is None:
                description = unquoted(written.strip())
        found.append((name, description or ""))
    return found


def outside_quotes(text, mark):
    """text split at each mark outside double-quoted strings."""
    parts, start, quoted, i = [], 0, False, 0
    while i < len(text):
        if quoted and text[i] == ESCAPE:
            i += 1
        elif text[i] == QUOTE:
            quoted = not quoted
        elif text[i] == mark and not quoted:
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return parts


def unquoted(written):
    """A parameter's value: a quoted string without its quotes and with its escapes undone, else as written."""
    if len(written) > 1 and written.startswith(QUOTE) and written.endswith(QUOTE):
        return ESCAPED.sub(r"\1", written[1:-1])
    return written
