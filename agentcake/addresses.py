"""Addresses that pages and log lines send, read without failing on the ones that cannot be read.

urlsplit raises ValueError on some addresses anyone can send (an unclosed IPv6 bracket: "https://["). Such an address
is no address here, so it cannot stop the judging of a session or the matching of server log lines.

    split(url) -> urlsplit(url), or None when url is empty or cannot be read
    path(url)  -> its path ("" when it has none), or None when url is empty or cannot be read
    host(text, scheme=None, default=False) -> a host ("name", "name:port", "[v6]", "[v6]:port") as a signature's check
                  compares it: None when none is given, UNREADABLE when one given cannot be read (see host())
"""
import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit

from agentcake.detect.httpsig import DEFAULT_PORTS

UNREADABLE = "<unreadable>"  # a host given that cannot be read: no page's (no host can be written so)
DELIMITERS = frozenset("?#")  # protocol: a query's and a fragment's (RFC 3986 3); urlsplit drops one with nothing after
# protocol: an authority without credentials (RFC 3986 3.2.2): an IP literal, whose zone is of unreserved characters
# (RFC 6874 2), or a name of what a reg-name holds (a name's other letters IDNA writes), then a port
AUTHORITY = re.compile(r"(?:\[[0-9A-Za-z:.%_~-]+\]|[0-9A-Za-z._~!$&'()*+,;=%\x80-\U0010ffff-]+)(?::[0-9]*)?")
MOST_LABEL = 63  # protocol: the longest DNS label, written out (RFC 1035 2.3.4)
NAMEPREP_UNICODE = unicodedata.ucd_3_2_0  # protocol: the Unicode version IDNA 2003's nameprep normalizes by (RFC 3491)
LABEL_DOTS = re.compile("[.\u3002\uff0e\uff61]")  # protocol: what IDNA separates labels by (RFC 3490 3.1)


def split(url):
    if not url:
        return None
    try:
        return urlsplit(url)
    except ValueError:
        return None


def path(url):
    parts = split(url)
    return parts.path if parts else None


def host(text, scheme=None, default=False):
    """A host as the signature's check compares it (its @authority): lower case, a name without one final dot (one
    with two names none), an IP address in its usual form, an IPv6 literal's zone as written, a name in its ASCII form
    (IDNA, as a browser sends it) when that form writes it back, else as it is (IDNA 2003 writes some names as no
    browser does: ß as ss; and a name with a label over 63 characters, which no DNS holds, is not written), an IPv6
    address in brackets, as @authority writes it (RFC 3986 3.2.2), so that a host read once reads the same when read
    again; with its port unless that is the scheme's default (RFC 9110 4.2.3), and with default the scheme's default
    port written too, given or not (where a page was sent). None when none is given;
    UNREADABLE when one given cannot be read (no name, an address left open, a literal in brackets that is no IPv6
    address, a port that is not a number, or more than a host and a port: a path, a query, a fragment or credentials,
    which name no place; a ? or a # with nothing after it, a space or a control character too, which urlsplit drops,
    removes or keeps: tabs and line breaks it removes; a character no authority holds, such as a | in a name or what
    follows a literal's ] but its port: AUTHORITY)."""
    if not text:
        return None
    if any(char in DELIMITERS or char.isspace() or not char.isprintable() for char in text) \
            or not AUTHORITY.fullmatch(text):
        return UNREADABLE
    parts = split("//" + text)
    if parts is None or parts.path or parts.query or parts.fragment or "@" in parts.netloc:
        return UNREADABLE
    literal = parts.netloc.startswith("[")  # read as written: hostname lowercases a zone
    try:
        name = _literal(parts.netloc[1:parts.netloc.find("]")]) if literal else _name(_one_dot(parts.hostname or ""))
        port = parts.port if name else None
    except ValueError:
        return UNREADABLE
    if not name:
        return UNREADABLE
    standard = DEFAULT_PORTS.get((scheme or "").lower())
    port = standard if port is None and default else port
    if port is None or (port == standard and not default):
        return name
    return f"{name}:{port}"


def _literal(name):
    """An IP literal's address in brackets, or None for one that is no IPv6 address (urlsplit takes [v1.example]
    for a future one: no place this compares)."""
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return None
    return f"[{address}]" if isinstance(address, ipaddress.IPv6Address) else None


def _one_dot(name):
    """A name without its final dot, the same name written whole (RFC 1034 3.1); "" for one ending in two, whose last
    label is empty."""
    name = name[:-1] if name.endswith(".") else name
    return "" if name.endswith(".") else name


def _name(name):
    try:
        return str(ipaddress.ip_address(name))
    except ValueError:
        pass
    if name.isascii():
        return name or None
    labels = LABEL_DOTS.split(name)
    if any(len(label) > MOST_LABEL for label in labels):
        return name  # a label longer than DNS allows: as written, as IDNA would leave it
    if any(not label.isascii() and NAMEPREP_UNICODE.normalize("NFKC", label) != label for label in labels):
        return name  # a label nameprep changes (not in NFKC form) never writes back: as written, as below
    try:
        written = name.encode("idna").decode("ascii")
        return written if written.encode("ascii").decode("idna") == name else name
    except UnicodeError:  # a name IDNA cannot write: compared as it is
        return name
