"""Whether an opened page loads the page script with this site key, as a browser runs it: loads_with_key(), for doctor's
Page loading cake.js line (doctor_live.script_check).

cake.js takes its key from its own tag's data-site, and without one (or an empty one) from the AgentCake that serves
it, to which it sends the visits (static/src/cake_main.js siteKey()). So the page's <script> tags that load cake.js
from one of this AgentCake's addresses (site_code.loads_from on the tag's src) decide: the page passes when one of them
has this site key or none, and fails when they have another site's key only, as the AgentCake refuses those visits
(collect.py). Where no tag loads cake.js, as where a framework adds the tag in the browser (Next.js's Script: the App
Router's page has a preload link, and the tag's properties in the data the browser adds it from), the page passes
when its text names one of the addresses and the site key. A tag that loads a script named cake.js from another
address (another AgentCake's) fails, as on any site. Where the page has no cake.js at all, loads_with_key gives None:
the page cannot tell, as where Next.js's Pages Router adds the tag in the browser and the page its server sends has no
trace of it (doctor's line is a SKIP there: data/frameworks.json script_in_browser). Tags are read as html.parser reads
them (their names in any case, of an attribute written twice the first, neither a script's text nor a comment a tag),
and as a browser that runs scripts reads them, on every build of html.parser: a <script/>, <style/>, <noscript/> or
<template/> is open, as the / is ignored outside svg and math; what a browser reads as text (AS_TEXT: a style, a
noscript, a textarea, a title and the like, and all after a plaintext) holds no tag; a <![ section is a comment to the
next >, but a CDATA section in svg or math, which ends at ]]>; and a src without the spaces around it nor any tab or
line break in it. svg and math are foreign as a whole, up to their end tags: where a browser reads HTML in them (a
foreignObject) or ends them early (at a <p>), this does not. Only what a browser runs counts, as a tag or in the text
read where no tag loads cake.js (each tag's attribute values and the text of each script without a src, as a browser
runs no other's): a script once its end tag is read, where a browser runs it (one still open where the page ends never
runs); never the text of a <script/> (the markup after it, which no script can run), a comment, the page's own text,
or what is in a template (inert where it is; a declarative shadow root's, which runs, is not counted either).
"""
from html.parser import HTMLParser

from agentcake.site_code import loads_from
from agentcake.site_setup import SCRIPT_PATH

SCRIPT, SOURCE, SITE = "script", "src", "data-site"  # protocol: HTML's script tag and its src; cake.js's key attribute
PLAINTEXT = "plaintext"  # protocol: HTML's element after which a browser reads all of the page as text
# protocol: the elements whose contents a browser that runs scripts reads as text up to their end tag, never as tags:
# HTML's raw text and RCDATA elements, a noscript where scripts run, and everything after a plaintext
AS_TEXT = ("style", "noscript", "textarea", "title", "iframe", "xmp", "noembed", "noframes", PLAINTEXT)
INERT = "template"  # protocol: HTML's element whose contents a browser parses but does not run where they are
FOREIGN = ("svg", "math")  # protocol: HTML's foreign elements, inside which <tag/> closes the element
CDATA_OPEN, CDATA_CLOSE = "<![CDATA[", "]]>"  # protocol: a CDATA section, which svg and math read to its end
URL_SPACE = "".join(map(chr, range(ord(" ") + 1)))  # protocol: the URL standard's C0 controls and space, cut off a URL
URL_TAB_OR_NEWLINE = dict.fromkeys(map(ord, "\t\n\r"))  # protocol: the URL standard's tab and newlines, cut out of one


class ScriptTags(HTMLParser):
    """The attributes of each <script> tag of a page that a browser runs, in order (tags), and the text a browser runs
    or reads as a tag's attributes (read): each start tag's attribute values and the text of each script without a
    src; none of it in a template, no tag in what a browser reads as text (AS_TEXT), and a script's only once its end
    tag is read, where a browser runs it (script holds its attributes and what of it is read until then)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags, self.read, self.inert, self.foreign, self.plaintext = [], [], 0, 0, False
        self.script, self.script_text = None, False
        self.cdata_sections()

    def cdata_sections(self):
        """Tells html.parser since CPython's 2025 changes to it whether a <![CDATA[ section ends at ]]>, as only in svg
        and math, or is a comment to the next >, as elsewhere: it reads one to ]]> wherever it is unless told
        (_set_support_cdata, to be called as svg and math start and end). Older builds come to parse_marked_section."""
        tell = getattr(self, "_set_support_cdata", None)
        if tell:
            tell(self.foreign > 0)

    def handle_starttag(self, tag, attrs):
        if self.plaintext:
            return
        if tag == INERT:
            self.inert += 1
        elif not self.inert:
            values = [value for _, value in attrs if value]
            if tag == SCRIPT:
                self.script = (dict(reversed(attrs)), values)  # an attribute written twice: the first, as browsers do
                self.script_text = SOURCE not in self.script[0]  # a script with a src runs that file alone
            else:
                self.read.extend(values)
        if tag in FOREIGN:
            self.foreign += 1
            self.cdata_sections()
        elif tag in AS_TEXT and not self.foreign:
            self.set_cdata_mode(tag)  # as html.parser does since CPython's 2025 changes to it, but for a noscript
            # all after a plaintext is text, no tag nor end tag: builds from before those changes (Python 3.11.9, the
            # last 3.11 built for Windows) end it at </plaintext> and read what follows as tags
            self.plaintext = tag == PLAINTEXT

    def handle_startendtag(self, tag, attrs):
        """<tag/>: a browser ignores the / outside svg and math, but on a void element (<br/>), so a <script/> is open,
        its text running to the next </script> (the markup after it, which it cannot run: never read), and so is a
        <template/> or an AS_TEXT element up to its end tag."""
        if self.plaintext:
            return
        foreign = self.foreign
        self.handle_starttag(tag, attrs)
        if foreign or tag not in (SCRIPT, INERT) + AS_TEXT:
            self.handle_endtag(tag)
        elif tag == SCRIPT:
            self.script_text = False
            self.set_cdata_mode(tag)

    def handle_endtag(self, tag):
        if self.plaintext:
            return
        if tag == INERT:
            self.inert = max(self.inert - 1, 0)
        elif tag == SCRIPT:
            if self.script:  # a browser runs it here: one still open where the page ends never runs
                self.tags.append(self.script[0])
                self.read.extend(self.script[1])
            self.script, self.script_text = None, False
        elif tag in FOREIGN:
            self.foreign = max(self.foreign - 1, 0)
            self.cdata_sections()

    def handle_data(self, data):
        if self.script_text:  # a script's start tag in a template sets neither
            self.script[1].append(data)

    def parse_marked_section(self, i, report=1):
        """A <![ section, which html.parser sends here before CPython's 2025 change to it (gh-137836), read as a browser
        reads it: a comment to the next >, but a CDATA section in svg or math, to ]]>; _markupbase reads the names it
        knows to ]]> and raises AssertionError on the others."""
        if self.foreign and self.rawdata.startswith(CDATA_OPEN, i):
            end = self.rawdata.find(CDATA_CLOSE, i + len(CDATA_OPEN))
            return -1 if end < 0 else end + len(CDATA_CLOSE)
        end = self.rawdata.find(">", i + len("<!["))
        return -1 if end < 0 else end + 1  # -1: html.parser reads the rest when the page ends


def loads_with_key(body, addresses, site_key):
    """Whether the page's text body loads cake.js from one of addresses with site_key; None where it has no cake.js:
    none of addresses in its text, and no tag that loads a script named cake.js from elsewhere."""
    parser = ScriptTags()
    parser.feed(body)
    parser.close()
    tags = [(source_url(tag.get(SOURCE) or ""), tag.get(SITE) or "") for tag in parser.tags]
    keys = [key for source, key in tags if any(loads_from(source, address) for address in addresses)]
    if keys:
        return any(key in ("", site_key) for key in keys)
    read = "\n".join(parser.read)  # one value or script a line: an address is never read across two
    if any(loads_from(read, address) for address in addresses):
        return site_key in read
    return False if any(loads_script(source) for source, _ in tags) else None


def source_url(source):
    """A src's URL as a browser reads it: without the C0 controls and spaces around it, nor any tab or line break."""
    return source.strip(URL_SPACE).translate(URL_TAB_OR_NEWLINE)


def loads_script(source):
    """Whether a tag's src loads a script named cake.js, from any address (its query and fragment left out)."""
    return ("/" + source.split("#", 1)[0].split("?", 1)[0]).endswith(SCRIPT_PATH)
