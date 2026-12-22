"""Where an upload came from: the website, or another site.

classify(headers, batch_url, c, public) -> "site" | "other". The page an upload came from is its Origin header (browsers
send it with every POST, cake.js's included), else its Referer, else the batch's own URL (what cake.js read from
location; all a non-browser sender shows). On the local listener, any page on this computer counts as the site: a dev
server. The site is site_domain (a leading "www." left out) and its subdomains; without a site_domain there is nothing
to check against and every upload counts as the site. (Until 0.4.0, a page under /demo on cake's own port was cake's demo
shop, "demo"; the sessions it recorded keep that origin and are shown like the site's, api/visits.py.) An upload from
anywhere else (another domain, an opaque "null" origin, no page at all) is "other": collect still records it, and the
dashboard leaves it out (someone else's copy of the page script, a staging site, a forged upload). A sender that is not
a browser can claim any origin; this check is about browsers on other sites, not about forgery.

as_sent(domain) -> a domain as browsers send it. They write a name beyond ASCII in its ASCII form in every address and
header: the URL standard's domain to ASCII, which is UTS 46 (https://www.unicode.org/reports/tr46/), not transitional.
site_domain keeps what was typed, which the dashboard shows; whatever compares or asks for it reads it as sent.
url_as_sent(url) -> a page's address as a browser asks for it: its host as sent, the rest in UTF-8, percent-encoded.
"""
import ipaddress
import re
import string
import unicodedata
from urllib.parse import quote, urlsplit, urlunsplit

from agentcake.datafiles import sizes

SITE, OTHER = "site", "other"
LOOPBACK_NAMES = ("127.0.0.1", "localhost", "::1")  # protocol: this computer's names in a URL
LOOPBACK_SUFFIX = ".localhost"  # protocol: RFC 6761, every name below localhost is this computer
WWW = "www."
LABEL_DOTS = re.compile("[.\u3002\uff0e\uff61]")  # protocol: what separates a name's labels (UTS 46 2.3)
ACE_PREFIX = "xn--"  # protocol: a label in its ASCII form, RFC 5890's A-label, the rest Punycode (RFC 3492)
MOST_LABEL = 63  # protocol: the longest DNS label (RFC 1035 2.3.4)
MOST_DOMAIN = 259  # protocol: the longest name, 253 characters as written (RFC 1035 2.3.4), and a port (:65535)
# protocol: what UTS 46 drops from a label: a soft hyphen, zero-width characters, variation selectors (an emoji's)
IGNORED = re.compile("[\u00ad\u034f\u180b-\u180f\u200b\u2060\u2064\ufe00-\ufe0f\ufeff]")
# protocol: what UTS 46 keeps that folding case would change (its deviations), and the capital of the first
KEPT = {"\u00df": "\u00df", "\u1e9e": "\u00df", "\u03c2": "\u03c2"}
JOINERS = "\u200c\u200d"  # protocol: the two a word may hold, invisible as they are (RFC 5892 A.1 and A.2)
NO_LETTERS = "CZ"  # protocol: Unicode's categories of control characters and separators, which no name holds


def classify(headers, batch_url, c, public):
    host = _place(page_of(headers, batch_url))[0]
    if not public and is_loopback(host):
        return SITE
    domain = site_host(c)
    if domain is None:
        return SITE
    return SITE if host is not None and (host == domain or host.endswith("." + domain)) else OTHER


def page_of(headers, batch_url):
    """The page an upload says it came from: the Origin header, else the Referer, else the batch's URL (or None)."""
    for value in (headers.get("Origin"), headers.get("Referer"), batch_url):
        if value:
            return value
    return None


def site_host(c):
    """The site's host name from site_domain, lower case, without a leading www. (None when it is not set)."""
    host = _place("//" + as_sent(c["site_domain"]))[0] if c.get("site_domain") else None
    return host[len(WWW):] if host and host.startswith(WWW) else host


def as_sent(domain):
    """A domain, with a port or without, as browsers send it: bücher.example is xn--bcher-kva.example. One in ASCII,
    and one no browser would send (a character no name holds, a label or a name too long), is given back as it is."""
    if domain.isascii() or len(domain) > MOST_DOMAIN:
        return domain
    name, colon, port = domain.partition(":")
    labels = [_label(label) for label in LABEL_DOTS.split(name)]
    return domain if None in labels else ".".join(labels) + colon + port


def url_as_sent(url):
    parts = urlsplit(url)
    user, at, place = parts.netloc.rpartition("@")
    return quote(urlunsplit(parts._replace(netloc=user + at + as_sent(place))), safe=string.punctuation)


def _label(label):
    """A label as browsers send it, or None for one they refuse (as_sent)."""
    if label.isascii():
        return label
    label = IGNORED.sub("", label)
    if len(label) > MOST_LABEL:
        return None
    folded = "".join(KEPT.get(char) or unicodedata.normalize("NFKC", char).casefold() for char in label)
    mapped = unicodedata.normalize("NFKC", folded)
    if any(unicodedata.category(char)[0] in NO_LETTERS and char not in JOINERS for char in mapped):
        return None
    sent = mapped if mapped.isascii() else ACE_PREFIX + mapped.encode("punycode").decode("ascii")
    return sent if len(sent) <= MOST_LABEL else None


def _place(url):
    """(host, port) of a URL, host lower case, without a trailing dot, as browsers send it; (None, None) for a URL
    without a usable host (no host, an unclosed IPv6 bracket, a port out of range). A URL is read as far as a batch
    keeps its page's, well past the longest name: a header holds 64 KB of any text, and on Windows Python takes seconds
    to split off a long host beyond ASCII."""
    try:
        parts = urlsplit(str(url or "")[:sizes()["max_chars"]["url"]])
        host, port = parts.hostname, parts.port
    except ValueError:
        return None, None
    return (as_sent(host.rstrip(".")) or None, port) if host else (None, None)


def is_loopback(host):
    """Whether a URL's host is this computer: localhost, a name below it, any loopback address (all of 127.0.0.0/8,
    RFC 6890 2.2.2), or 0.0.0.0 and ::, which dev servers that listen on every address print as theirs."""
    if host is None or host in LOOPBACK_NAMES or host.endswith(LOOPBACK_SUFFIX):
        return host is not None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:  # a name
        return False
    address = getattr(address, "ipv4_mapped", None) or address
    return address.is_loopback or address.is_unspecified

