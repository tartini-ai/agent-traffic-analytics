"""The address of a page, where another text tells it with a secret in it: an event of a replay stored before 0.6.9,
a stylesheet in one, or a stack trace (replay_mask.py).

A browser and rrweb make each relative address whole by the page's own. Where the page has only # (a picture that is
yet to come, the colors that an SVG gradient takes from another), that is all of it, and in a style all up to its last
slash, which may be one in the query string. And a service that counts visits puts the page's address, encoded, in that
of a picture: https://ads.example/pixel?page=https%3A%2F%2Fshop.example%2Fcart%3Ftoken%3D...

So a page's address is told by what it begins with, decoded, up to its first "?" or "#", however often it is encoded,
as cake.js tells it (static/src/util.js). The secrets after that become `*` of the same length
(addresses.without_secrets), as far as the address goes in the text: to a quote, a space, a backslash, < or >, or a )
that it doesn't open unless it stands in quotes, as in a style's url(...); one that another carries, encoded from its
start on, also to an & or a # of that one's. What the address itself holds there need not be known: it may be masked
already, and what the page has made of it differs.

    start(url)            what the address begins with: from the last address in it on, as the address of another page
                          may be in its path, and without a name and a password; None when no secret follows
    without(text, own)    (text without the secrets in each address that begins with one of own, a set of start's
                          answers, in how many places it changed); however many are in own, it takes no longer
    told(con, session_id) the addresses of a session's pages, as its uploads tell them, masked or not (url_cleanup.py)
    in_trace(stack, mask, between) a stack trace through mask, frame by frame (between, what is between them), each
                          whole, as cake.js keeps one (C.traced)
"""
import json
import re

from agentcake.addresses import SECRET, without_secrets
from agentcake.datafiles import load

SIGN_IN = re.compile("^(https?://)[^/@]*@")  # protocol: the name and the password in an address (RFC 3986 3.2.1)
# how often an address may be encoded, as one in another that is in a third, as cake.js reads it; how many "?" its path
# may hold so
MOST = load("data/privacy.json")["page"]["encoded_most"]
# protocol: where an address begins, and its first ? or #, as they are or percent-encoded (RFC 3986 2.1)
ONCE = f"%(?:25){{0,{MOST - 1}}}"
MARKS = re.compile(rf"(?P<begin>https?(?::|{ONCE}3a)(?:/|{ONCE}2f){{2}})|[?#]|{ONCE}(?:3f|23)",
                   re.ASCII | re.IGNORECASE)
FIRST = re.compile("[?#]")
SCHEMES = re.compile("https?://", re.ASCII | re.IGNORECASE)  # protocol: its letters in either case (RFC 3986 3.1)
AUTHORITY = re.compile("[^/]*//[^/?#]*")  # protocol: the scheme and the host (RFC 3986 3)
DEFAULT_PORTS = "(?:443|80)"  # protocol: https's and http's (RFC 9110 4.2), the same as none (RFC 3986 6.2.3)
UNPORTED = re.compile(f":{DEFAULT_PORTS}\\Z")
SPACES = load("data/privacy.json")["page"]["address_spaces"]  # what JavaScript and Python each take for a space
STOPS = {False: SPACES + r"\"'\\<>", True: SPACES + r"\"'\\<>&#"}  # by whether another address carries it, encoded
ENDS = {(quoted, carried): re.compile(f"[^{stops}]*" if quoted else rf"(?:[^{stops}()]|\([^{stops}()]*\))*")
        for quoted in (True, False) for carried, stops in STOPS.items()}
# protocol: a character of more than one byte in UTF-8 (RFC 3629 4), each byte percent-encoded (RFC 3986 2.1), or one
# byte, as cake.js reads them
UTF8 = ("%(?:c[2-9a-f]|d[0-9a-f])%[89ab][0-9a-f]|%e0%[ab][0-9a-f]%[89ab][0-9a-f]|%e[1-9a-cef](?:%[89ab][0-9a-f]){2}"
        "|%ed%[89][0-9a-f]%[89ab][0-9a-f]|%f0%[9ab][0-9a-f](?:%[89ab][0-9a-f]){2}|%f[1-3](?:%[89ab][0-9a-f]){3}"
        "|%f4%8[0-9a-f](?:%[89ab][0-9a-f]){2}")
PERCENT = re.compile(UTF8 + "|%[0-9a-f]{2}", re.ASCII | re.IGNORECASE)
# protocol: what follows # in a frame from Firefox, up to its line and column (what JavaScript's . matches), as
# cake.js drops it (C.traced)
FRAGMENT = re.compile(rf"(://[^{SPACES}#]*)#[^\n\r\u2028\u2029]*(?=:[0-9]+:[0-9]+)")


def start(url):
    url = SIGN_IN.sub(r"\1", url)
    rest = FIRST.search(url)
    if not rest or not SECRET.search(url[rest.start():]):
        return None
    text = _decoded(url)
    mark = FIRST.search(text)
    found = max((each.start() for each in SCHEMES.finditer(text, 0, mark.start())), default=-1)
    return _lowered(text[found:mark.end()]) if found >= 0 else None


def _lowered(start):
    """An address's scheme and host with their letters A to Z in lower case, and without a default port: they are the
    same so (RFC 3986 3.1, 3.2.2, 6.2.3); as cake.js reads them (lowered)."""
    found = AUTHORITY.match(start)
    if not found:
        return start
    return UNPORTED.sub("", re.sub("[A-Z]+", lambda each: each[0].lower(), found[0])) + start[found.end():]


def without(text, own):
    pieces, copied, places, begin, end, carried = [], 0, 0, None, 0, False
    for mark in MARKS.finditer(text) if own else ():
        if mark.start() < end:  # in the address before, which is done
            continue
        if mark["begin"]:
            begin, carried = mark.start(), "%" in mark["begin"]
            continue
        found, begin = begin, None  # an address is told by its first ? or #
        if found is None or _lowered(_decoded(text[found:mark.end()])) not in own:
            continue
        is_quoted = text[found - 1:found] in ('"', "'")
        end = ENDS[is_quoted, carried].match(text, mark.end()).end()
        while text[end - 1] == "," and end > mark.end():  # as in a list of addresses (srcset)
            end -= 1
        kept = without_secrets(text[mark.start():end])
        if kept != text[mark.start():end]:
            pieces += text[copied:mark.start()], kept
            copied, places = end, places + 1
    return "".join(pieces) + text[copied:], places


def told(con, session_id):
    """Each upload tells the page's address then, also one that the page went on to. A page that was open before this
    session began (after window.cake.reset(), say, or thirty quiet minutes) may still show one from then: the uploads
    of that session tell it. They are looked for only then, as that takes reading the whole table."""
    pages = con.execute("SELECT pv, MIN(seq), json_group_array(DISTINCT url) FROM batches WHERE session_id=? "
                        "GROUP BY pv", (session_id,)).fetchall()
    urls = {url for _, _, urls in pages for url in json.loads(urls)}
    before = [page for page, first, _ in pages if first > 0]
    if before:
        urls |= {url for (url,) in con.execute("SELECT DISTINCT url FROM batches WHERE pv IN (SELECT value FROM "
                                               "json_each(?))", (json.dumps(before),))}
    return urls


def in_trace(stack, mask, between):
    """A stack trace, each of its frames through mask (text -> text) whole: as cake.js masks a line of one, its line
    and its column go with a secret that runs on to them."""
    return between.join(mask(frame) for frame in stack.split(between))


def _decoded(text):
    """What an address says: each character in UTF-8, as a browser encodes a path that isn't ASCII, and each other byte
    as the character of that number, as a page in Latin-1 has it; as cake.js reads it (static/src/util.js)."""
    for _ in range(MOST):
        if "%" not in text:
            break
        text = PERCENT.sub(_character, text)
    return text


def _character(found):
    read = bytes.fromhex(found[0].replace("%", ""))
    return read.decode() if len(read) > 1 else read.decode("latin-1")
