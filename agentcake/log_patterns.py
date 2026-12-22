"""The lines a web server's log format writes: from a format string's fields (log_templates.py) to a line's values.

    Reader(template).read(line) -> {field's index: the text as logged} of a line in the format, or None

Where a value ends. Most end at the first character they never hold: the server escapes a quote and a tab in every
value (but under nginx's escape=none), so one in quotes or between tabs ends at the next of them; an address, a time, a
status, a number and a protocol have one form; a method, a host, a target and a query hold no space. Any other value (a
user name, a list of upstreams, a path with its escapes undone, a User-Agent without quotes) ends where what the format
writes after it can be read, the way GoAccess ends a field at its delimiter.

That can be in more than one place, so every way to split the line is followed. Two that differ only in fields AgentCake
doesn't use are one, without those fields; a line that gives a field it uses two values is not read: text a visitor sent
must never pass for the next field, as a User-Agent with the format's separator in it would name another host.

The time a line takes is proportional to its length, whatever is in it (log lines hold what visitors send): a part of a
pattern either ends at one place or is a few characters long, and a line with more than most_places places where one
value could end (data/logs.json) is not read.
"""
import re
from dataclasses import dataclass
from typing import Optional

from agentcake.datafiles import load
from agentcake.log_templates import (HOST, MARKED_QUERY, NUMBER, PATH, PROTOCOL, QUERY, QUESTION_MARK, SERVER_NAME,
                                     TARGET)

SPEC = load("data/logs.json")
QUOTE, TAB, SLASH = '"', "\t", "/"
ESCAPED, MASK = re.compile(r"\\.", re.S), "\0\0"  # an escape in a value, and what stands for it while a line is split
# What a field writes: {its role or kind: (what it never holds, as the inside of a character class, its pattern)}
ANY, NO_DIGIT = r"\s\S", "^0-9"  # any character ends a value of one length
EPOCH = (NO_DIGIT, r"[0-9]{1,20}")
ONE_FORM = {
    "ip": (r"^0-9A-Za-z:.%_~\-", r"[0-9A-Fa-f:.]{2,45}(?:%[0-9A-Za-z._~\-]{1,64})?"),  # protocol: RFC 6874 2, a zone
    "status": (ANY, r"[0-9]{3}"), "time_s": (NO_DIGIT, r"[0-9]{1,20}\.[0-9]{1,9}"), "time_ms": EPOCH, "time_sec": EPOCH,
    "time_us": EPOCH,
    "time_clf": (ANY, r"[0-9]{2}/[A-Za-z]{3}/[0-9]{4}:[0-9]{2}:[0-9]{2}:[0-9]{2} [+-][0-9]{4}"),
    "time_iso": (ANY, r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?"
                      r"(?:Z|[+-][0-9]{2}:?[0-9]{2})"),
    # protocol: Apache's %D and %T are below zero for a request during which the system's clock was set back
    NUMBER: (r"^0-9.\-", r"(?:-?[0-9]{1,20}(?:\.[0-9]{1,9})?|-)?"),
    # protocol: HTTP's name and version (RFC 9112 2.3), with as many zeros as a visitor wrote (nginx serves
    # HTTP/1.000000001) and the spaces nginx keeps when the request line ended in some; or nothing, as nginx writes with
    # a 505, where no version stands right before: that was the protocol then
    PROTOCOL: (r"^HTPhtp0-9./ \-", r"(?:[Hh][Tt][Tt][Pp]/[0-9.]+ *|-|(?<!/[0-9][.][0-9] ))")}
SPACE, HOST_END = r"\s", r"\s/?"  # what a word never holds, and a host with its target behind it (RFC 3986 3.2)
WORDS = dict.fromkeys((HOST, SERVER_NAME, TARGET, QUERY, MARKED_QUERY, QUESTION_MARK), SPACE)
WORDS |= {"method": r"\s()<>@,;:/\[\]?={}", "scheme": r"\s:/"}  # protocol: a method is a token (RFC 9110 9.1, 5.6.2)
NO_STAR = r"(?<!\*)"


@dataclass(frozen=True)
class Searched:
    """A value whose end is searched: its field (None for one without a name), the pattern of the longest one, whether
    it has one form, its least length, and what stands in it, in this order (between fields read as one value)."""
    field: Optional[int]
    shape: re.Pattern
    one_form: bool
    least: int
    between: tuple


class Reader:
    """A format's lines are split into parts, each a pattern that ends itself: what stands before the first value whose
    end is searched, between two of them, and after the last one; with the fields in it, as its groups."""

    def __init__(self, template):
        self.fields, self.tail, self.empty = template.fields, template.tail, template.empty
        literals = "".join(field.before for field in self.fields) + self.tail
        self.masks = template.escaped and "\\" not in literals
        self.escaped = QUOTE + TAB * (TAB in literals) if self.masks else ""  # what no value holds
        self.with_query = {index for index in range(len(self.fields)) if self._with_query(index)}
        self.used = {index for index, field in enumerate(self.fields)
                     if field.role not in (None, PROTOCOL, QUESTION_MARK)
                     or field.header in SPEC["send_headers"]["names"]}
        self.searched, patterns, read, last = [], [""], [[]], -1
        while last + 1 < len(self.fields):
            first = last + 1
            last = self._last(first)
            field, (never, shape) = self.fields[first], self._shape(first, last)
            after_host = first > 0 and not field.before and field.role in (TARGET, PATH)  # $host$request_uri
            patterns[-1] += self._target_begins(first, last) if after_host else re.escape(field.before)
            between = tuple(one.before for one in self.fields[first + 1:last + 1]) if self._skipped(first) else ()
            named = bool(field.role or field.header) and not between
            if not between and self._ends_itself(first, last, never):
                patterns[-1] += f"({shape})" if named else f"(?:{shape})"
                read[-1] += [first] * named
            else:
                self.searched.append(Searched(first if named else None, re.compile(shape, re.ASCII),
                                              bool(_one_form(field)), len(self.empty) * after_host, between))
                patterns.append("")
                read.append([])
        patterns[-1] += re.escape(self.tail) + r"\Z"
        self.parts = [(re.compile(pattern, re.ASCII), fields) for pattern, fields in zip(patterns, read)]

    def read(self, line):
        if len(line) > SPEC["max_line_chars"]:
            return None
        text = ESCAPED.sub(MASK, line) if self.masks and "\\" in line else line
        after, fields = self.parts[0]
        found = after.match(text)
        ways = {found.end(): _spans(found, fields)} if found else {}
        for value, (after, fields) in zip(self.searched, self.parts[1:]):
            ways = self._onward(text, ways, value, after, fields)
        way = next(iter(ways.values()), None)  # every way ends where the line does
        return None if way is None else self._read_out(line, way)

    def _onward(self, text, ways, value, after, fields):
        """{where the next value starts: the way there}, for a value that starts in ways and ends where `after` can be
        read. A way: _spans of all it read, or None where two ways there read otherwise."""
        ends = {start: (_past(text, start + value.least, value.between), found.end())  # {its start: first, last end}
                for start in ways if (found := value.shape.match(text, start))}
        ends = {start: (least, most) for start, (least, most) in ends.items() if least is not None and least <= most}
        found, out, places = after.search(text, min(ends.values())[0]) if ends else None, {}, 0
        furthest = max(most for _, most in ends.values()) if ends else 0
        while found and found.start() <= furthest:
            places += 1
            if places > SPEC["most_places"]:
                return {}
            (at, end), then = found.span(), _spans(found, fields)
            for start, (least, most) in ends.items():
                if least <= at <= most and (not value.one_form or value.shape.fullmatch(text, start, at)):
                    way = ways[start]
                    if way is not None:
                        way = (*way, *then) if value.field is None else (*way, (value.field, start, at), *then)
                    out[end] = self._one(out[end], way) if end in out else way
            found = after.search(text, at + 1) if at < len(text) else None
        return out

    def _one(self, way, other):
        """Two ways to one place as one, without the fields they read otherwise; None when one of those is used."""
        if way is None or other is None or any(span[0] in self.used for span in {*way} ^ {*other}):
            return None
        return tuple(span for span in way if span in other)

    def _read_out(self, line, way):
        values = {field: line[start:end] for field, start, end in way}
        for first in self.with_query:
            path, mark, query = values[first].partition("?")
            values[first] = path if mark else path.removesuffix(self.fields[first + 1].empty)
            values[first + 1] = mark + query
        return values

    # ---------------------------------------------------------------- the fields
    def _last(self, first):
        """The last field of the value this one begins: a path and the query right after it are one, and so are fields
        side by side that AgentCake doesn't use and that may hold anything."""
        if first in self.with_query:
            return first + 1
        last = first
        while (self._skipped(first) and last + 1 < len(self.fields) and self._skipped(last + 1)
               and not set(self.fields[last + 1].before) & set(self.escaped)):
            last += 1
        return last

    def _skipped(self, index):
        return index not in self.used and _any_text(self.fields[index])

    def _with_query(self, index):
        """Whether a field is a path with its query right after it."""
        behind = [(field.before, field.role) for field in self.fields[index + 1:][:1]]
        return self.fields[index].role == PATH and behind == [("", MARKED_QUERY)]

    def _shape(self, first, last):
        """(what a value never holds, as the inside of a character class; its pattern)."""
        field, never, following = self.fields[first], "", self._following(last)
        if _one_form(field):
            return _one_form(field)
        if first == last and not _any_text(field) and not self._parted(first, last):
            never = HOST_END if self._before_target(first) else WORDS.get(field.role, SPACE)
        elif first == last and field.role == PATH and following == "?":
            never = following
        never += self.escaped
        shape = f"[^{never}]*" if never else ".*"
        if field.role is None and field.header is None and self.escaped:
            shape += f'(?:""{shape})*'  # protocol: Apache's %u writes "" for an empty user name (log_remote_user)
        return never, shape

    def _ends_itself(self, first, last, never):
        """Whether a value ends at the first character it never holds; after one whose end is searched it must start
        after such a character too, so that no text is read again from each place tried (a protocol is none by its first
        letters). With a target right after it, what follows that must end it too: w*;a/b is a host w with the target *,
        or a host w*;a with the target /b."""
        before, following = self.fields[first].before[-1:], self._following(last)
        if following == SLASH and last + 1 < len(self.fields) and not self.fields[last + 1].before:
            beyond = self._following(last + 1 + self._with_query(last + 1))
            if beyond == SLASH or not (beyond == "" or _in(never, beyond)):
                return False
        return (following == "" or _in(never, following)) and (
            not self.searched or _in(never, before) or self.fields[first].role == PROTOCOL)

    def _following(self, last):
        """The character after field `last`: a target's or path's / when one comes at once, "" at the line's end, None
        when nothing parts it from the next field."""
        if last + 1 == len(self.fields):
            return self.tail[:1]
        after = self.fields[last + 1]
        return after.before[:1] or (SLASH if after.role in (TARGET, PATH) else None)

    def _parted(self, first, last):
        """Whether what stands on both sides of a value (or the line's end) is what no value holds: quotes, tabs."""
        before, following = self.fields[first].before[-1:], self._following(last)
        return bool(self.escaped and following is not None and (before or not first)
                    and before in self.escaped and following in self.escaped)

    def _target_begins(self, first, last):
        """What a target right after a host begins with: a / or a ? (http://shop.example?a, RFC 9112 3.2.2), or (alone)
        the * of OPTIONS or what the server writes where there was no request line (nothing: a * before it is the
        target)."""
        following, query = self._following(last), self.fields[last].empty if last > first else ""
        end = "" if following is None else re.escape(following) or r"\Z"
        return rf"(?=[/?]|(?:\*|{re.escape(self.empty) or NO_STAR}){re.escape(query)}{end})"

    def _before_target(self, index):
        """Whether a target comes right after a host, or after its port: $host$request_uri, $host:$server_port$uri."""
        if self.fields[index].role not in (HOST, SERVER_NAME, None):  # None: %v, $server_name
            return False
        if self._following(index) == ":" and index + 1 < len(self.fields) and self.fields[index + 1].kind == NUMBER:
            index += 1
        return self._following(index) == SLASH


def _past(text, at, between):
    """Where the last of these texts ends, each searched from the end of the one before; None when one is missing."""
    for one in between:
        found = text.find(one, at)
        if found < 0:
            return None
        at = found + len(one)
    return at


def _spans(found, fields):
    """((field, start, end) of each field a part reads)."""
    return tuple((field, *found.span(group)) for group, field in enumerate(fields, 1))


def _one_form(field):
    return ONE_FORM.get(field.role) or ONE_FORM.get(field.kind)


def _any_text(field):
    """Whether a field may hold anything, spaces too."""
    return field.kind is None and field.role not in (*ONE_FORM, *WORDS)


def _in(never, character):
    return bool(never and character and re.match(f"[{never}]", character, re.ASCII))
