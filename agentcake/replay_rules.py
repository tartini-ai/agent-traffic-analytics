"""What a replay stored before 0.6.9 may keep of an element's attributes and of a text: cake.js's own rules
(static/src/privacy.js), by the same lists (data/privacy.json). replay_mask.py knows where each of them stands.

    mask_attributes(attributes, tag, how, areas, around, mask), mask_text(holder, key, tag, areas)
                                 mask in place what rrweb recorded; how many places that changed
    tag_of(tag, attributes)      an element's tag, where it has rules of its own
    how_masked(tag, type)        how the value of a field or a custom element is masked
    says_edited(attributes)      whether an element says that the visitor may edit what stands in it
    without_own(text, hosts, own) a text without what the page's own address brings into it: a name and a password
                                 in the addresses of those hosts, and the secrets in those that begin as one of own
                                 does (own_address.py)
    unsigned(text)               (text without a name and a password in any address, in how many places): for a stack
                                 trace
    page_as_sent(url)            a page's address as cake.js sends it since 0.6.9: for one an older one sent

Masking what is masked changes nothing.
"""
import functools
import json
import re

from agentcake import own_address
from agentcake.addresses import masked, page_without_secrets, without_secrets
from agentcake.datafiles import load

MASK = "*"  # protocol: what rrweb masks a character with
BOX = "rr_width"  # protocol: the attribute of the empty box rrweb records for a private element
MARK = "data-cake-private"  # protocol: the attribute a site marks a private element with (PRIVACY.md)
PAGE_LINK = "#link"  # protocol: a link in the head to another page (page_link), as a tag with a rule of its own
RULES = load("data/privacy.json")["page"]
FIELDS, STYLES = frozenset(RULES["field_tags"]), frozenset((*RULES["style_tags"], PAGE_LINK))
CAPTIONS, LOOKS = frozenset(RULES["caption_input_types"]), frozenset(RULES["edited_kept_attributes"])
ADDRESS = re.compile(RULES["style_address"], re.IGNORECASE)
SOURCE = RULES["source"]
SHOWN, METAS = frozenset(SOURCE["shown_attributes"]), frozenset(SOURCE["meta_kept"])
MEDIA, LINKS = frozenset(SOURCE["media_tags"]), frozenset(SOURCE["link_tags"])
(CODE_ATTRIBUTE, CODE_ADDRESS, FILE_ADDRESS, SHOWN_FILE, HTML, JSON, ENCODED_JSON, NAMESPACE, TOKEN, TOKEN_ATTRIBUTE,
 LINK_TO_PAGE) = (
    re.compile(SOURCE[name]["pattern"], re.ASCII | (re.IGNORECASE if SOURCE[name]["flags"] else 0)) for name in (
        "code_attribute", "code_address", "file_address", "shown_file", "html", "json", "json_encoded",
        "json_namespace", "token", "token_attribute", "page_link"))
COMMENT = "#comment"  # protocol: the DOM's name of a comment, here as a tag with a rule of its own
# protocol: what JavaScript's \S matches, as cake.js masks the words of a text (ECMA-262 WhiteSpace, LineTerminator)
WORD_CHARACTER = re.compile("[^\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]")
PLACEHOLDER = "SCRIPT_PLACEHOLDER"  # protocol: what rrweb records for the text of a script
UNSEEN = frozenset((*RULES["unseen_tags"], COMMENT))
# How a value is masked: to its length, for what rrweb kept as it is; or to nothing, for a field rrweb masks itself.
TO_LENGTH, TO_NOTHING = "length", "nothing"
TAGS = STYLES | UNSEEN | MEDIA | LINKS | {"textarea", "option", "meta"}  # protocol: HTML's with rules of their own
KEPT_TYPES = frozenset(("hidden", "file", "checkbox", "radio"))  # protocol: input types rrweb masks no value of
PRIVATE, EDITED = 1, 1 << 1  # what a node stands in: bits, a node may stand in both
# protocol: what a name and a password in an address hold (RFC 3986 3.2.1), as cake.js reads them (static/src/util.js)
BOTH = f'[^/@{own_address.SPACES}"\\\\<>?#'
SIGNED = re.compile(f"//{BOTH}]+@")
AT = re.compile(own_address.ONCE + "40")  # protocol: an @ percent-encoded
LEVEL = r"(?:\2)"  # as often as the // before it (_signed_at)
SITE = re.compile(r"https?://(?:[^/?#]*@)?([^/?#@]+)")  # protocol: RFC 3986, the host and the port of a page's address


def mask_attributes(attributes, tag, how, areas, around, mask):
    """tag: the element's, where it has rules of its own (tag_of). how: how_masked's. areas: what the element stands in,
    itself included; around: what its parent stands in. mask: what its value becomes."""
    if BOX in attributes:
        return 0  # rrweb has left its class and size
    if areas & PRIVATE:
        return _empty(attributes)
    edited, places = around & EDITED and tag not in STYLES, 0
    for written, text in list(attributes.items()):
        name = written.lower()  # a page of XML has it as the page writes it
        if how and name == "value":
            places += replace(attributes, written, mask)
        elif name == "srcdoc" or (name == "selected" and tag == "option") or (  # which one the visitor chose
                edited and (written not in LOOKS or (name == "style" and _names_address(text)))):
            del attributes[written]
            places += 1
        elif tag == "meta" and name == "content":
            places += replace(attributes, written, nothing)
        elif name not in SHOWN:
            places += replace(attributes, written, lambda text, name=name: _without_source(name, text, tag))
    return places


def mask_text(holder, key, tag, areas):
    """tag: that of the element the text stands in, where it has rules of its own, or COMMENT for a comment."""
    # A textarea's text is recorded only of one that was empty: it is what the textarea held before.
    if areas & PRIVATE or tag == "textarea" or tag in UNSEEN:
        return replace(holder, key, nothing)
    return replace(holder, key, _words) if areas & EDITED and tag not in STYLES else 0


def tag_of(tag, attributes):
    """The tag when it has rules of its own, PAGE_LINK for a link in the head to another page, else None."""
    if tag == "link" and LINK_TO_PAGE.search(as_text(attributes.get("rel"))):
        return PAGE_LINK
    is_drawn = tag == "meta" and as_text(attributes.get("name")).lower() in METAS
    return tag if tag in TAGS and not is_drawn else None


def how_masked(tag, kind):
    """TO_LENGTH, TO_NOTHING, or None for the words on a button. kind: the element's type."""
    if tag not in FIELDS:
        return TO_LENGTH
    kind = as_text(kind).lower()
    if tag == "input" and kind in CAPTIONS:
        return None
    return TO_LENGTH if tag == "input" and kind in KEPT_TYPES else TO_NOTHING


def says_edited(attributes):
    """What privacy.json's mask_text_selector asks of an element."""
    value = attributes.get("contenteditable", False)
    return value is not False and value is not None and str(value).lower() != "false"


def without_own(text, hosts, own):
    """(the text so, in how many places it changed). hosts: the page's, or those of the session's pages where no
    event tells the page's."""
    signed = 0
    for host in hosts:
        text, places = without_sign_in(text, host)
        signed += places
    text, secret = own_address.without(text, own)
    return text, signed + secret


def unsigned(text):
    """A stack trace names nothing but the page's scripts, by the addresses that the browser made whole by the page's
    own, with the name and the password the page was opened with; cake.js 0.6.8 cut it short in a host too."""
    return SIGNED.subn("//", text) if "@" in text else (text, 0)


def page_as_sent(url):
    """A page's address as cake.js sends it since 0.6.9 (u: static/src/transport.js, currentUrl): the secrets in its
    query string masked, then without the name and the password in each address of its host that it holds, its path
    too, as C.unsigned takes them out. A page that was open before the upgrade goes on with the older cake.js, which
    sent it as it is."""
    kept, found = page_without_secrets(url), SITE.match(url)
    return without_sign_in(kept, found[1])[0] if found else kept


def without_sign_in(text, host):
    """(text without the name and the password in each address of host, its default port written or not, how many).
    Also where another address carries that one, percent-encoded as often as cake.js reads it, as that of a picture does
    that tells an ad network of the visit; as cake.js takes them out (C.unsigned)."""
    places = carried = 0
    written, encoded = _signed_at(host)
    if "@" in text:
        text, places = written.subn("//", text)
    if AT.search(text):
        text, carried = encoded.subn(r"\1", text)
    return text, places + carried


@functools.lru_cache  # a session has a host or two
def _signed_at(host):
    """As cake.js's signedAt: the host with its default port written or not, and an encoded address encoded as often all
    through as its // (LEVEL reads that again), as a name and a password write their own @ and / percent-encoded."""
    def port(colon):
        return "" if re.search(r":\d*\Z", host, flags=re.ASCII) else f"(?:{colon}{own_address.DEFAULT_PORTS})?"

    def written(is_encoded):  # protocol: what a host holds but letters, digits and - (RFC 3986 3.2.2)
        return re.sub(r"[^\w-]", lambda each: "\\." if each[0] == "." else f"{LEVEL}{ord(each[0]):x}" if is_encoded
                      else f"(?:\\{each[0]}|%{ord(each[0]):x})", host, flags=re.ASCII)  # as encodeURI writes [ : ] too
    return (re.compile(f"//{BOTH}]+@(?={written(False)}{port('(?::|%3a)')}(?![\\w.:-]|%3a))", re.ASCII | re.IGNORECASE),
            re.compile(f"(({own_address.ONCE})2f{LEVEL}2f)(?:(?!{LEVEL}(?:2f|40)){BOTH}&])+{LEVEL}40(?={written(True)}"
                       f"{port(LEVEL + '3a')}(?![\\w.-]|{LEVEL}3a))", re.ASCII | re.IGNORECASE))


def _empty(attributes):
    """An element in a private part keeps the site's mark, and that it asks for a slot, not which one: a visit that goes
    on is read again, and without its slot the element would seem to be in the component's default one."""
    gone = [key for key in attributes if key not in (MARK, "slot")]
    for key in gone:
        del attributes[key]
    return len(gone) + replace(attributes, "slot", stars)


def stars(text):
    return masked(text)


def nothing(text):
    return text if text in (MASK * len(text), PLACEHOLDER) else ""


def replace(holder, key, mask):
    """Mask holder[key], a text; 1 when that changed it, else 0."""
    text = holder.get(key)
    kept = mask(text) if isinstance(text, str) else text
    if kept == text:
        return 0
    holder[key] = kept
    return 1


def as_text(value):
    return value if isinstance(value, str) else ""  # an upload may hold anything


def _words(text):
    return WORD_CHARACTER.sub(lambda found: masked(found[0]), text)


def _names_address(style):
    return bool(ADDRESS.search(style if isinstance(style, str) else json.dumps(style)))


def _without_source(name, text, tag):
    """An attribute's text (name: in lower case) without what it holds for the page's scripts alone, and the address of
    a link, a form or a frame without the secrets in it."""
    if CODE_ATTRIBUTE.search(name) and re.search(r"\W", text, re.ASCII):
        return ""
    if TOKEN_ATTRIBUTE.search(name) and len(text) >= SOURCE["token_chars_min"] and not re.search(r"\s", text):
        return ""
    if CODE_ADDRESS.search(text):
        return "javascript:"
    for_scripts = name.startswith("data-")
    if FILE_ADDRESS.search(text):
        is_shown = not for_scripts and tag not in LINKS and (tag in MEDIA or SHOWN_FILE.search(text))
        return text if is_shown else "data:"
    is_html = HTML.search(text) and (for_scripts or text.lstrip().startswith("<"))
    if is_html or TOKEN.search(text) or _is_json(text):
        return ""
    # Last: JSON with a part masked is no JSON any more, and the address of a file can be as long as the file.
    is_way = tag in LINKS or tag == PAGE_LINK or name == "formaction"  # a button's: where the form goes
    return without_secrets(text) if is_way else text


def _is_json(text):
    """As cake.js tells it: read whole, or a long one by its end."""
    if ENCODED_JSON.search(text):
        return True
    text = NAMESPACE.sub("", text)
    if not JSON.search(text):
        return False
    if len(text) > SOURCE["json_read_chars_max"]:
        return text.rstrip().endswith(("}", "]"))
    try:
        json.loads(text)
    except (ValueError, RecursionError):
        return False
    return True
