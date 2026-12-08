"""`agentcake doctor`'s line on whether an opened page loads cake.js with this site key: agentcake/doctor_live.py's
script_check.

    python3 -I -m unittest discover -s tests -p test_doctor_live_script.py -v      (from the AgentCake folder)

cake.js takes its key from its own tag's data-site, and without one from the AgentCake that serves it, to which it
sends the visits. So a page whose cake.js tag holds another site's key fails on every route, wherever else the page
names this one, as the AgentCake refuses those visits; a tag without data-site passes. A tag counts only where it loads
cake.js from this AgentCake. Where no tag of the page loads cake.js, as where Next.js's Script adds the tag in the
browser (the App Router's page has a preload link, and the tag's properties in the data the browser adds it from),
the page's text is read as before: it names the address and the key. Next.js's Pages Router adds the tag in the
browser without a trace in the page its server sends (the Script is in the browser's code of pages/_app): on such a
site a page that names no cake.js is a SKIP that says how to check it in a browser, while a tag in its page counts as
on any other site. A tag a browser does not run (in a comment, a noscript or a template element, or written out as
text) counts nowhere. A <![ section that older builds of html.parser cannot read is a comment to the next >, as HTML
reads it: the page's tags around it decide on every build. Tags are read as a browser that runs scripts reads them, on
every build of html.parser: a <script/>, <noscript/> or <template/> stays open, as the / is ignored; what a browser
reads as text (a noscript, a textarea, a title, an iframe and the like) holds no tag; a script with a src runs no text
of its own; a <![ section is a comment to the next >, but a CDATA section in svg or math; and a src is read without
the spaces around it.
"""
import contextlib
import html
import os
import re
import sys
import unittest
from html.parser import HTMLParser
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_doctor_live import SITE_KEY, PageChecks, html_app  # noqa: E402  (its website)
from test_doctor_live_route import NAMES_A_SERVER, SERVERS, Routes  # noqa: E402
from agentcake import config, doctor_live, site_setup  # noqa: E402
from agentcake.doctor_lines import SKIP  # noqa: E402
from agentcake.page_script import ScriptTags  # noqa: E402
from agentcake.wording import text  # noqa: E402
from site_fixtures import page  # noqa: E402

OTHER_KEY = "ck_other"
ALONE = {"this computer alone": {}}
PAGE = "https://brewbean.example/"  # where the page came from: the line names it
NAMED = f'<meta name="brewbean-cake" content="{SITE_KEY}">'  # this site key, elsewhere in the page


def next_app(key):
    """The head of a Next.js App Router page with <Script src="/cake/cake.js" data-site="key"
    strategy="afterInteractive" />, in the form Next.js 14 writes it: a preload link, and the tag's properties in a
    string of the data the browser adds the tag from."""
    props = f'{{\\"src\\":\\"/cake/cake.js\\",\\"data-site\\":\\"{key}\\",\\"strategy\\":\\"afterInteractive\\"}}'
    return ('<link rel="preload" href="/cake/cake.js" as="script"/>'
            f'<script>self.__next_f.push([1,"6:[\\"$\\",\\"$L7\\",null,{props}]\\n"])</script>')


def next_pages():
    """Next.js's own scripts of a Pages Router page whose pages/_app has setup's <Script src="/cake/cake.js"
    data-site="..." strategy="afterInteractive" />, as Next.js 14 serves it: nothing of cake.js, which the browser's
    code of pages/_app adds."""
    return ('<script src="/_next/static/chunks/pages/_app-c850059f20f2706a.js" defer=""></script>'
            '<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{}},"page":"/","query":{},'
            '"buildId":"mUkAeUmNBW1KNvRgwaJW4","nextExport":true,"autoExport":true,"isFallback":false,'
            '"scriptLoader":[]}</script>')


def older_parser():
    """html.parser as Python builds from before CPython's 2025 change to it (gh-137836) read <![: as a marked section,
    in _markupbase's parse_marked_section, which raises AssertionError on one whose name it does not know."""
    def declaration(parser, i):  # HTMLParser.parse_html_declaration of those builds, for <![
        if parser.rawdata.startswith("<![", i):
            return parser.parse_marked_section(i)
        return HTMLParser.parse_html_declaration(parser, i)
    return mock.patch("agentcake.page_script.ScriptTags.parse_html_declaration", declaration)


def older_raw_text():
    """html.parser as builds from before CPython's 2025 changes to it read the elements whose contents a browser reads
    as text: only a script's and a style's, up to the end tag (a textarea's, a title's or an iframe's as tags); and an
    element read as text, a plaintext too, ends at its end tag, as their set_cdata_mode has it (Python 3.11.9, the last
    3.11 built for Windows), its text not unescaped."""
    def cdata_mode(parser, elem, **_):
        parser.cdata_elem, parser._escapable = elem.lower(), False
        parser.interesting = re.compile(r"</\s*%s\s*>" % parser.cdata_elem, re.I)
    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch.object(ScriptTags, "CDATA_CONTENT_ELEMENTS", ("script", "style")))
    stack.enter_context(mock.patch.object(ScriptTags, "RCDATA_CONTENT_ELEMENTS", (), create=True))
    stack.enter_context(mock.patch.object(ScriptTags, "set_cdata_mode", cdata_mode))
    return stack


class OnEachRoute(Routes):
    def script_line(self, head):
        return self.line(self.checks(self.serve(html_app(page("Brew Bean", head)))), "doctor_live_script")[0]

    def test_a_cake_js_tag_with_another_sites_key_fails_wherever_else_the_page_names_this_one(self):
        for route in self.each({**ALONE, **NAMES_A_SERVER, **SERVERS}):
            with self.subTest(route):
                tag = site_setup.snippet(config.load_cfg())
                self.assertIs(self.script_line(tag.replace(SITE_KEY, OTHER_KEY) + NAMED), False)
                self.assertIs(self.script_line(tag + NAMED), True)

    def test_a_pages_router_page_that_names_no_cake_js_is_a_skip_that_says_how_to_check_it(self):
        for route in self.each({**ALONE, **NAMES_A_SERVER, **SERVERS}):
            with self.subTest(route):
                url = self.serve(html_app(page("Brew Bean", next_pages())))
                ok, info = self.line(self.checks(url, framework="next-pages"), "doctor_live_script")
                self.assertIs(ok, SKIP)
                self.assertTrue(info.endswith(": " + text("doctor_live_script_in_browser")), info)
                self.assertIn("pages/_app", info)  # where setup puts the Script, to check where no visit shows
                for framework in ("next-app", "flask", "unknown"):
                    self.assertIs(self.line(self.checks(url, framework=framework), "doctor_live_script")[0], False)


class TheTag(PageChecks):
    """On a computer that names a server on the same-site path, whose pages load /cake/cake.js."""

    def setUp(self):
        super().setUp()
        config.save_user(path_prefix="/cake")

    def passes(self, head):
        return doctor_live.script_check(config.load_cfg(), PAGE, 200, page("Brew Bean", head))[1]

    def test_its_data_site_decides(self):
        self.assertIs(self.passes(f'<SCRIPT DATA-SITE="{SITE_KEY}" SRC="/cake/cake.js?v=2" defer></SCRIPT>'), True)
        self.assertIs(self.passes(f'<script src="/cake/cake.js" data-site="{OTHER_KEY}"></script>{NAMED}'), False)

    def test_a_tag_without_a_data_site_passes_as_cake_js_takes_the_key_of_the_agentcake_that_serves_it(self):
        for tag in ('<script src="/cake/cake.js" defer></script>', '<script src="/cake/cake.js" data-site=""></script>'):
            with self.subTest(tag):
                self.assertIs(self.passes(tag), True)

    def test_a_tag_counts_only_where_it_loads_cake_js_from_this_agentcake(self):
        other = f'<script src="https://stats.example.com/cake/cake.js" data-site="{SITE_KEY}"></script>'
        self.assertIs(self.passes(other), False)

    def test_on_a_pages_router_site_a_tag_in_its_page_counts_as_on_any_other(self):
        def line(head):
            return doctor_live.script_check(config.load_cfg(), PAGE, 200, page("Brew Bean", head), "next-pages")[1]
        self.assertIs(line(f'<script src="/cake/cake.js" data-site="{SITE_KEY}" defer></script>' + next_pages()), True)
        self.assertIs(line(f'<script src="/cake/cake.js" data-site="{OTHER_KEY}"></script>{NAMED}'), False)
        elsewhere = '<script src="https://stats.example.com/cake/cake.js?v=2" defer></script>'  # another AgentCake's
        self.assertIs(line(elsewhere + next_pages()), False)
        self.assertIs(line(next_pages() + NAMED), SKIP)

    def test_where_no_tag_loads_it_the_pages_text_names_the_address_and_the_key(self):
        self.assertIs(self.passes(next_app(SITE_KEY)), True)
        self.assertIs(self.passes(next_app(OTHER_KEY)), False)

    def test_a_tag_a_browser_does_not_run_is_not_counted(self):
        """A cake.js tag in a comment, in a noscript element (text where scripts run), in a template (run only when a
        script uses it) or written out as the page's text loads nothing: it counts neither as a tag nor in the text read
        where no tag loads cake.js, which is each tag's attribute values and each script's text. So is the App Router's
        form inside a noscript element."""
        tag = f'<script src="/cake/cake.js" data-site="{SITE_KEY}"></script>'
        written = html.escape(tag, quote=False)  # the tag as a page's text, as a guide to installing it shows it
        for unused in (f"<!-- {tag} -->", f"<noscript>{tag}</noscript>", f"<template><div>{tag}</div></template>",
                       f"<noscript>{next_app(SITE_KEY)}</noscript>", f"<pre>{written}</pre>"):
            with self.subTest(unused):
                self.assertIs(self.passes(unused), False)
                self.assertIs(self.passes(unused + tag), True)

    def test_a_section_older_parsers_cannot_read_is_a_comment_and_the_tags_around_it_decide(self):
        """Older builds of html.parser (older_parser) raise AssertionError on a <![ section whose name _markupbase does
        not know (<![foo[, <![ CDATA[): it is a comment to the next >, as HTML reads it and html.parser since. So the
        page's tags before and after it decide, the same on every build, and doctor prints its line, never a
        traceback: a live tag with another site's key fails beside this site's key in a comment, and a live tag
        without data-site passes."""
        this, other = (f'<script src="/cake/cake.js" data-site="{key}"></script>' for key in (SITE_KEY, OTHER_KEY))
        bare = '<script src="/cake/cake.js" defer></script>'
        for build, reading in (("older", older_parser), ("this", contextlib.nullcontext)):
            for marked in ("<![foo[x]]>", "<![ CDATA[x]]>"):
                section = f"<p>a {marked} b</p>"
                with self.subTest(build=build, section=marked), reading():
                    self.assertIs(self.passes(section + this), True)
                    self.assertIs(self.passes(section), False)
                    self.assertIs(self.passes(f"<!-- {this} -->{other}{section}"), False)
                    self.assertIs(self.passes(f"{section}{other}<!-- {this} -->"), False)
                    self.assertIs(self.passes(bare + section), True)
                    self.assertIs(self.passes(section + bare), True)


    def test_a_tag_closed_with_a_slash_stays_open_as_a_browser_reads_it(self):
        """A browser ignores the / of <script ... />, <noscript/> and <template/> (but in svg and math, and on a void
        element such as <br/>): what follows up to </script> is that script's text, which a script with a src never
        runs, and what follows a <noscript/> or a <template/> up to its end tag is in it. html.parser closes them at
        once, so a cake.js tag right after a script written so passed, though it never loads."""
        tag = f'<script src="/cake/cake.js" data-site="{SITE_KEY}"></script>'
        for opened, closing in (('<script src="/js/menu.js" />', ""), ("<noscript/>", "</noscript>"),
                                ("<template/>", "</template>")):
            with self.subTest(opened):
                self.assertIs(self.passes(opened + tag + closing), False)
                self.assertIs(self.passes(opened + tag + closing + tag), True)
        for closed in ('<svg><script href="/js/icons.js"/></svg>', "<br/>", '<script src="/js/menu.js"></script>'):
            with self.subTest(closed):
                self.assertIs(self.passes(closed + tag), True)

    def test_a_script_counts_once_it_ends_and_a_script_or_style_written_closed_holds_what_follows(self):
        """A browser runs a script at its end tag: one still open where the page ends never runs, as a cake.js tag
        written <script ... /> with no </script> after it. What follows a <script/> without a src up to </script>, or
        a <style/> up to </style>, is that element's text, as the / is ignored there too: markup a script cannot run
        (a SyntaxError), or CSS. Such a script's text was read as one a browser runs, a tag counted at its start, and
        html.parser closes a <style/> at once: so each of these passed, though cake.js never loads."""
        opened = f'<script src="/cake/cake.js" data-site="{SITE_KEY}"'
        tag = opened + "></script>"
        for build, reading in (("older", older_raw_text), ("this", contextlib.nullcontext)):
            with self.subTest(build=build), reading():
                self.assertIs(self.passes(opened + " />"), False)  # no </script> after it, up to the page's end
                self.assertIs(self.passes(opened + ">"), False)
                self.assertIs(self.passes(opened + ' /><p>Menu</p><script>var shop = "brewbean";</script>'), True)
                self.assertIs(self.passes('<script type="text/javascript" />' + tag), False)
                self.assertIs(self.passes('<script type="text/javascript" />' + tag + tag), True)
                self.assertIs(self.passes('<style type="text/css" />' + tag + "<style>p {}</style>"), False)
                self.assertIs(self.passes('<style type="text/css" /><style>p {}</style>' + tag), True)

    def test_what_a_browser_reads_as_text_holds_no_tag_on_any_build(self):
        """A browser that runs scripts reads what a noscript, a textarea, a title, an iframe, an xmp, a noembed or a
        noframes element holds as text, up to its first end tag, and everything after a plaintext; html.parser builds
        from before CPython's 2025 changes to it (older_raw_text) read a script's and a style's only so. A cake.js tag
        shown in a textarea, as a guide to installing it does, loads nothing on any build; a noscript ends at its first
        end tag, whatever it holds."""
        tag = f'<script src="/cake/cake.js" data-site="{SITE_KEY}"></script>'
        for build, reading in (("older", older_raw_text), ("this", contextlib.nullcontext)):
            for element in ("textarea", "title", "iframe", "xmp", "noembed", "noframes", "noscript"):
                with self.subTest(build=build, element=element), reading():
                    self.assertIs(self.passes(f"<{element}>{tag}</{element}>"), False)
                    self.assertIs(self.passes(f"<{element}>{tag}</{element}>{tag}"), True)
            with self.subTest(build=build, element="plaintext and noscript's end"), reading():
                self.assertIs(self.passes(f"<plaintext>{tag}</plaintext>{tag}"), False)
                self.assertIs(self.passes(f"<noscript></template>{tag}</noscript>"), False)
                self.assertIs(self.passes(f"<noscript><noscript></noscript>{tag}"), True)

    def test_a_marked_section_is_read_as_a_browser_reads_it_on_every_build(self):
        """A browser reads a <![ section as a comment to the next >, but a <![CDATA[ section in svg or math, which ends
        at ]]> (Chromium 149). html.parser since CPython's 2025 change to it (gh-137836) reads the others so, and a
        CDATA section to ]]> wherever it is unless told it is outside svg and math; older builds (older_parser) read
        the names _markupbase knows (include, ignore, temp, rcdata, cdata in any case) to ]]>. Read as a browser reads
        them, the tags after such a section decide alike on every build."""
        tag = f'<script src="/cake/cake.js" data-site="{SITE_KEY}"></script>'
        for build, reading in (("older", older_parser), ("this", contextlib.nullcontext)):
            for name in ("include", "ignore", "temp", "rcdata", "IGNORE", "cdata", "CDATA"):
                with self.subTest(build=build, name=name), reading():
                    self.assertIs(self.passes(f"<![{name}[ > {tag} ]]>"), True)
            for element in ("svg", "math"):
                with self.subTest(build=build, cdata_in=element), reading():
                    self.assertIs(self.passes(f"<{element}><![CDATA[ > {tag} ]]></{element}>"), False)
                    self.assertIs(self.passes(f"<{element}><![CDATA[ > {tag} ]]></{element}>{tag}"), True)
                    self.assertIs(self.passes(f"<{element}></{element}><![CDATA[ > {tag} ]]>"), True)

    def test_a_tags_src_is_read_without_the_spaces_around_it_as_a_browser_reads_it(self):
        """A browser strips the spaces around a URL attribute's value and every tab and line break in it: a tag that
        loads cake.js from another address (another AgentCake's) fails on a Pages Router site too, never a SKIP."""
        def line(head):
            return doctor_live.script_check(config.load_cfg(), PAGE, 200, page("Brew Bean", head), "next-pages")[1]
        for source in (" https://stats.example.com/cake/cake.js ", "https://stats.example.com/cake/cake.js\n",
                       "https://stats.example.com/cake/cake.js\n?v=2", "https://stats.example.com/cake/\tcake.js"):
            with self.subTest(source):
                self.assertIs(line(f'<script src="{source}" defer></script>' + next_pages()), False)
        self.assertIs(self.passes(f'<script src=" /cake/cake.js\t" data-site="{OTHER_KEY}"></script>{NAMED}'), False)


if __name__ == "__main__":
    unittest.main()
