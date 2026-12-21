"""A web server's log format string, read as that server reads it, as the fields of the lines it writes.

    nginx(given) -> Template        a log_format directive pasted whole, its quoted strings, or the string alone
    apache(given) -> Template       a LogFormat directive pasted whole, its first argument, or the string alone

Template(fields, tail, escaped, empty): the fields in order, each with the text in front of it, the text after the last
one, whether the server escapes the values (nginx's escape=none writes them as they came), and what it writes where
there is none (-, but nothing under nginx's escape=json and escape=none). Field: its role (data/logs.json; None for one
AgentCake doesn't read), its request header, whether every line has it (Apache's %!200{...}i is written for some
statuses only), its kind (a NUMBER, a WORD, which holds no space, or None: what its role says, else any text) and what
the server writes for an empty query.

nginx's words are read as ngx_conf_read_token reads them: apart at spaces and line breaks, in ' or " or bare, with
\\", \\', \\\\, \\t, \\r and \\n undone and # starting a comment to the line's end; a log_format's strings are one
string. Apache's argument is read as ap_getword_conf reads it (in " or ' or bare, its own quote and \\\\ undone, a line
ending in \\ going on in the next), and the string as mod_log_config reads it: \\\\, \\t, \\r and \\n undone, then %,
modifiers, status codes and a {name} in any order, then a letter, or ^ and two letters (%^FB, %{Name}^ti). A string
given alone is read as what the configuration holds between its quotes.

Two addresses: the client's is the one read (nginx's $remote_addr, Apache's %a), else the one that may be a name (%h,
with HostnameLookups On), else the connection's other end ($realip_remote_addr, %{c}a), a load balancer's where there
is one. $is_args$args, the query with its ?, is one field, for which nginx writes - when there is no query: /a-. A
variable of the site's own right after $uri or $is_args is the query too: a map that leaves the tokens out of $args.
"""
import re
from dataclasses import dataclass, replace
from typing import Optional

from agentcake.datafiles import load

SPEC = load("data/logs.json")
HOST, SERVER_NAME = "host", "server_name"  # the Host as sent ($http_host, %{Host}i); the server's name ($host, %V)
TARGET, PATH, QUERY = "target", "path", "query"  # $request_uri; $uri and %U, its escapes undone; $args
MARKED_QUERY, QUESTION_MARK, PROTOCOL = "query_marked", "question_mark", "protocol"  # %q, with its ?; $is_args
ADDRESSES = ("ip", "host_or_ip", "peer_ip")  # the address fields, the client's own first
NUMBER, WORD = "number", "word"
EMPTY = "-"  # protocol: what nginx and Apache write where there is no value
BRACKETED_TIME, TIME_CLF = "time_clf_bracketed", "time_clf"  # Apache's %t, the time in brackets; the time alone
NGINX_VARIABLE = re.compile(r"\$(?:\{([A-Za-z0-9_]+)\}|([A-Za-z0-9_]+))")
APACHE_DIRECTIVE = re.compile(r"%((?:[<>!,0-9]|\{[^}]*\})*)(\^[A-Za-z0-9]{2}|[A-Za-z%])")  # protocol: parse_log_item
ARGUMENT = re.compile(r"\{([^}]*)\}")
LOG_FORMAT = re.compile(r"(?:^|[\s;{}])log_format(?=\s)")
STRINGS = re.compile(r"(?:(?<!\S)escape=\w+\s+)?(?:'(?:[^'\\]|\\.)*'\s*)+", re.S)  # a format's strings, side by side
# protocol: where a word may begin, one in ' or ", or a comment, to the line's end; and a line that is one
COMMENT = re.compile(r"""(?<![^\s;{}])(?:('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")|\#[^\n]*)""", re.S)
COMMENTED = re.compile(r"^[ \t]*#+", re.M)
# protocol: a word of nginx's configuration, after spaces: in ' or ", or bare
NGINX_WORD = re.compile(r"""\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|([^\s;'"](?:[^\s;\\]|\\.)*))""", re.S)
APACHE_WORD = re.compile(r"""(["'])((?:(?!\1)[^\\]|\\.)*)\1""", re.S)  # protocol: an argument in quotes
LOGFORMAT = "logformat"  # protocol: Apache reads a directive's name in any case
CONTINUED = re.compile(r"\\\r?\n")  # protocol: a line of Apache's configuration that goes on in the next
NGINX_ESCAPE, APACHE_ESCAPE = re.compile(r"\\([\"'\\trn])"), re.compile(r"\\([\\trn])")  # protocol: the two servers'
WRITTEN = {"t": "\t", "r": "\r", "n": "\n"}  # protocol: what \t, \r and \n in a format string write
ESCAPE, ESCAPE_NONE, ESCAPE_JSON = "escape=", "escape=none", "escape=json"  # protocol: nginx's parameter of log_format


@dataclass(frozen=True)
class Field:
    before: str
    role: Optional[str] = None
    header: Optional[str] = None
    every_line: bool = True
    kind: Optional[str] = None
    empty: str = ""


@dataclass(frozen=True)
class Template:
    fields: tuple
    tail: str
    escaped: bool = True
    empty: str = EMPTY


def nginx(given):
    text, escape = _nginx_string(given)
    spec, fields, at = SPEC["nginx"], [], 0
    for found in NGINX_VARIABLE.finditer(text):
        braced, bare = found.groups()  # ${name} or $name
        variable = (braced or bare).lower()  # nginx reads a variable's name in any case
        role = spec["roles"].get(variable)
        header = variable[len(spec["header_prefix"]):].replace("_", "-") \
            if role is None and variable.startswith(spec["header_prefix"]) else None
        fields.append(Field(text[at:found.start()], role, header, kind=_kind(spec, variable)))
        at = found.end()
    return _template(fields, text[at:], escape != ESCAPE_NONE, "" if escape in (ESCAPE_NONE, ESCAPE_JSON) else EMPTY)


def apache(given):
    text, spec, fields, at, before = _apache_string(given), SPEC["apache"], [], 0, ""
    for found in APACHE_DIRECTIVE.finditer(text):
        before += _written(text[at:found.start()])
        at = found.end()
        modifiers, letter = found.groups()
        if letter == "%":
            before += letter
            continue
        argument = next(iter(ARGUMENT.findall(modifiers)[-1:]), "")  # the last one given counts, as in Apache
        conditional = any(map(str.isdigit, ARGUMENT.sub("", modifiers)))  # %!200{...}i, %400,501{...}i
        role, header = None, None
        if letter == spec["header_letter"] and argument:
            role, header = (HOST, None) if argument.lower() == HOST else (None, argument.lower())
        elif argument and letter in spec["arguments"]:
            role = spec["arguments"][letter].get(argument)
        else:
            role = spec["roles"].get(letter)
        bracketed = role == BRACKETED_TIME
        fields.append(Field(before + "[" * bracketed, TIME_CLF if bracketed else role, header, not conditional,
                            _kind(spec, letter)))
        before = "]" * bracketed
    return _template(fields, before + _written(text[at:]))


def _kind(spec, name):
    return NUMBER if name in spec["numbers"] else WORD if name in spec["words"] else None


def _template(fields, tail, escaped=True, empty=EMPTY):
    """The fields with one kind of address read, and what stands in the query's place right after a path as a query."""
    present, out, path_before = {field.role for field in fields}, [], False  # a path, or a path and its ?
    address = next((role for role in ADDRESSES if role in present), None)
    for field in fields:
        if field.role in ADDRESSES:
            field = replace(field, role=ADDRESSES[0] if field.role == address else None)
        right_after = out[-1].role if out and not field.before else None
        own = path_before and right_after and field.role is field.header is field.kind is None
        if right_after == QUESTION_MARK and (own or field.role == QUERY):
            out[-1] = replace(out[-1], role=MARKED_QUERY, empty="" if own else empty)
        else:
            out.append(replace(field, role=MARKED_QUERY) if own else field)
        path_before = field.role == PATH or right_after == PATH and field.role == QUESTION_MARK
    return Template(tuple(out), tail, escaped, empty)


# ---------------------------------------------------------------- the string in the configuration
def _nginx_string(given):
    """(the format string, its escape parameter or None): of a pasted directive its strings, joined, after its name and
    that parameter; the same of its strings pasted alone, or after another setting's name (ingress-nginx's
    log-format-upstream); else the text as given. A directive that is commented out counts when there is no other."""
    for text in (given, COMMENTED.sub("", given)):
        text = COMMENT.sub(r"\1", text)
        for directive in LOG_FORMAT.finditer(text):
            words = _nginx_words(text, directive.end())[1:]  # without the format's name
            if "$" in "".join(words):
                return _joined(words)
        for strings in STRINGS.findall(text):
            if "$" in strings and strings.count("$") == text.count("$"):  # no variable stands outside them
                return _joined(_nginx_words(strings, 0))
    return NGINX_ESCAPE.sub(_escaped, given.strip()), None


def _joined(words):
    parameter = [word for word in words[:1] if word.startswith(ESCAPE)]
    return "".join(words[len(parameter):]), next(iter(parameter), None)


def _nginx_words(text, at):
    """The words from `at` to the ; that ends the directive (or the text), each as nginx takes it."""
    words, found = [], NGINX_WORD.match(text, at)
    while found:
        words.append(NGINX_ESCAPE.sub(_escaped, next(group for group in found.groups() if group is not None)))
        found = NGINX_WORD.match(text, found.end())
    return words


def _apache_string(given):
    """The format string: of a pasted LogFormat directive its first argument; of that argument pasted alone, with its
    quotes, what they hold; else the text as given."""
    text = CONTINUED.sub("", given).strip()
    directive = text[:len(LOGFORMAT)].lower() == LOGFORMAT and text[len(LOGFORMAT):len(LOGFORMAT) + 1].isspace()
    if directive:
        text = text[len(LOGFORMAT):].strip()
    found = APACHE_WORD.match(text)
    if found and (directive or "%" not in text[found.end():]):  # "%a" "%t"... is a string whose values stand in quotes
        quote, argument = found.groups()
        return re.sub(rf"\\([\\{quote}])", r"\1", argument)
    return re.sub(r'\\(["\\])', r"\1", text.split(None, 1)[0] if directive else text)


def _escaped(found):
    return WRITTEN.get(found.group(1), found.group(1))


def _written(text):
    return APACHE_ESCAPE.sub(_escaped, text)
