"""docs/agents.md's text: what the lists hold, as GitHub's Markdown reads it, and the parts of the page that follow from
the lists and the local pages' words as a whole (tools/agents_doc_text.py, tools/build_agents_doc.py).

    python3 -I -m unittest discover -s tests -p test_agents_doc_text.py -v      (from the repository's folder)

A name, company or pattern from another repository stays one cell of one row whatever it holds (a line break,
backticks, markup); the sentence on the agents that show their form follows judging.en.json's list whatever its
length; a range counts as confirming names only when it names one, and the page says it confirms only those; a
product's form shows wherever the local pages would show it; a mismatched signature over what a proxy may rewrite
is worded as the verifier treats it; every link goes where its address does. Split from test_agents_doc.py.
"""
import copy
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools import agents_doc_text, build_agents_doc  # noqa: E402


class Cells(unittest.TestCase):
    def test_a_bar_in_a_name_does_not_split_the_row(self):
        self.assertEqual(build_agents_doc.cell("A | B"), "A \\| B")

    def test_a_line_break_in_a_name_does_not_end_the_row(self):
        # a blank line and then '# Names' would end the table and start a heading
        self.assertEqual(agents_doc_text.cell("Bot\n\n# Names"), "Bot # Names")
        self.assertEqual(agents_doc_text.table(("Name",), [("a\r\nb",)]), ["| Name |", "|---|", "| a b |"])

    def test_a_code_span_holds_any_run_of_backticks_and_its_spaces(self):
        self.assertEqual(agents_doc_text.code("Bot/1.0"), "`Bot/1.0`")
        self.assertEqual(agents_doc_text.code("a`b"), "`` a`b ``")
        self.assertEqual(agents_doc_text.code("a``b"), "``` a``b ```")  # two backticks closed a `` span early
        self.assertEqual(agents_doc_text.code(" Bot "), "`  Bot  `")  # GitHub drops one space from each end

    def test_a_link_goes_where_its_address_does_and_reads_as_written(self):
        link = agents_doc_text.link
        self.assertEqual(link("https://example.org/a)b"), "[example.org/a)b](https://example.org/a\\)b)")
        self.assertEqual(link("https://example.org/x_y"), "[example.org/x\\_y](https://example.org/x_y)")
        # GitHub reads '&copy;' in an address as '©': escaped, the address stays as written (third review)
        self.assertEqual(link("https://example.org/?s=&copy;"),
                         "[example.org/?s=\\&copy;](https://example.org/?s=\\&copy;)")

    def test_a_pattern_reads_as_its_match_needs_and_a_regex_without_the_guard(self):
        guard, forms = "(?<![A-Za-z0-9])", build_agents_doc.load()["words"]["pattern_forms"]
        entry = {"patterns": [{"match": "regex", "text": guard + "(?:Claude/.*Electron)"},
                              {"match": "word", "text": "Claude"}, {"match": "token", "text": "Claude"},
                              {"match": "versioned", "text": "GrokAgent"}, {"match": "exact", "text": "node"}]}
        self.assertEqual(build_agents_doc.ua_texts(entry, guard, forms),
                         ["`Claude/.*Electron` (a regular expression)", "`Claude`", "`GrokAgent/<version>`",
                          "`node` (the whole User-Agent)"])

    def test_a_date_reads_as_words(self):
        self.assertEqual(build_agents_doc.day("2026-12-02T01:43:51Z"), "December 2, 2026")
        self.assertEqual(build_agents_doc.month("2026-10"), "October 2026")
        self.assertEqual(build_agents_doc.month("2026-10-14"), "October 2026")


class FromTheWholeLists(unittest.TestCase):
    def setUp(self):
        self.files = build_agents_doc.load()

    def page_with(self, edit):
        files = copy.deepcopy(self.files)
        edit(files)
        return build_agents_doc.render(files)

    def test_the_forms_sentence_follows_the_products_whatever_their_number(self):
        def products(names):
            return lambda files: files["labels"]["forms"].update(products=names)

        sentence = "the agent label on AgentCake's pages shows the form after the name."
        self.assertNotIn(sentence, self.page_with(products([])))  # none: no sentence, and no error
        for names, said in ((["Muse"], "For Muse, "), (["Muse", "ChatGPT"], "For Muse and ChatGPT, "),
                            (["Muse", "Instinct", "ChatGPT"], "For Muse, Instinct and ChatGPT, "),
                            (["Muse", "Instinct", "ChatGPT", "Comet"], "For Muse, Instinct, ChatGPT and Comet, ")):
            self.assertIn(said + sentence, self.page_with(products(names)), names)

    def test_a_range_label_or_company_reads_as_written(self):
        def marked(files):
            for spec in files["ip_ranges"]["ranges"]:
                spec.update(label="[Update](https://example.com) | x", operator="<b>Example</b>")

        page = self.page_with(marked)
        self.assertIn("\\[Update\\](https://example.com) \\| x", page)
        self.assertIsNone(re.search(r"(?<!\\)\[Update\]", page))  # in the shopping and the long tables too
        self.assertIn("\\<b\\>Example\\</b\\>", page)
        self.assertNotIn("<b>Example</b>", page)

    def test_only_a_range_that_names_someone_counts_as_confirming_names(self):
        confirming = build_agents_doc.Page(self.files).counts()["naming_ranges"]
        files = copy.deepcopy(self.files)
        next(spec for spec in files["ip_ranges"]["ranges"]
             if spec["kind"] in build_agents_doc.NAMING_RANGES and spec["verifies"])["verifies"] = []
        self.assertEqual(build_agents_doc.Page(files).counts()["naming_ranges"], confirming - 1)

    def test_a_products_form_shows_wherever_the_pages_show_it(self):
        # Without Muse's cloud-browser rule, a verified muse.ai signature still shows Muse · Cloud browser
        files = copy.deepcopy(self.files)
        files["rules"] = [rule for rule in files["rules"]
                          if not (rule.get("names") == "muse" and rule.get("form") == "cloud_browser")]
        self.assertLess(len(files["rules"]), len(self.files["rules"]), "Muse has a cloud-browser rule to take away")
        muse = next(entry for entry in files["names"]["names"] if entry["id"] == "muse")
        self.assertIn("Cloud browser", build_agents_doc.Page(files).forms(muse).split(", "))
        # a rule that only a setting turns on (hook_dom's) gives a form as well
        files = copy.deepcopy(self.files)
        files["setting_rules"].append({"id": "env.test.instinct-dom", "names": "instinct", "form": "extension",
                                       "setting": "hook_dom", "title": "Instinct's page traces"})
        instinct = next(entry for entry in files["names"]["names"] if entry["id"] == "instinct")
        self.assertIn(files["labels"]["kinds"]["extension"]["label"],
                      build_agents_doc.Page(files).forms(instinct).split(", "))

    def test_a_planned_agent_a_signature_names_already_says_how_it_shows(self):
        self.assertIn("So a dots visit with that signature shows as ChatGPT · Cloud browser",
                      build_agents_doc.render(self.files))
        files = copy.deepcopy(self.files)
        del files["signers"]["signers"]["chatgpt.com"]  # the signer the sentence names is gone: the page can't say it
        with self.assertRaisesRegex(ValueError, "ChatGPT dots: chatgpt.com"):
            build_agents_doc.render(files)
        files = copy.deepcopy(self.files)  # a note that speaks of its signer and names none: never "as None"
        dots = next(agent for agent in files["words"]["planned"]["agents"] if agent["name"] == "ChatGPT dots")
        del dots["signer"]
        with self.assertRaisesRegex(ValueError, "ChatGPT dots: its note speaks of its signer"):
            build_agents_doc.render(files)
        dots["note"] = "As {signer!s}."  # the field converted (fourth Codex review)
        with self.assertRaisesRegex(ValueError, "ChatGPT dots: its note speaks of its signer"):
            build_agents_doc.render(files)
        dots["note"] = "Written {{signer}}, in braces."  # no field at all
        self.assertIn("Written {signer}, in braces.", build_agents_doc.render(files))
        del dots["list_id"]  # a signer that signs as nothing on the lists (fifth review)
        dots.update(signer="signer.example", note="As {signer}.")
        with self.assertRaisesRegex(ValueError, "ChatGPT dots: signer.example"):
            build_agents_doc.render(files)

    def test_every_link_on_the_page_goes_where_its_address_does(self):
        def edit(files):
            files["words"]["planned"]["agents"][0]["source"]["url"] = "https://example.org/a)b"
            files["signers"]["signers"]["chatgpt.com"]["directory"] = "https://example.org/c)d&copy;"
            files["names"]["sources"]["posthog"]["url"] = "https://example.org/e)f"

        page = self.page_with(edit)
        self.assertIn("](https://example.org/a\\)b)", page)  # a planned agent's page
        self.assertIn("](https://example.org/c\\)d\\&copy;)", page)  # a signer's key directory
        self.assertIn("](https://example.org/e\\)f)", page)  # a list source (fourth Codex review)

    def test_a_name_more_entries_share_shows_the_user_agent_text_that_tells_it_apart(self):
        # the lists keep names PostHog gives to more than one of its patterns (test_lists_display_names): every table
        # says which entry it means, a range's Confirms cell and the signers' table included
        page, names = build_agents_doc.render(self.files), build_agents_doc.Page(self.files)
        shown = [names.name(entry) for entry in self.files["names"]["names"]]
        self.assertEqual(len(set(shown)), len(shown), "every entry reads as itself")
        kimibot = next(entry for entry in self.files["names"]["names"] if entry["id"] == "kimibot")
        self.assertEqual(names.name(kimibot), "Kimi (`KimiBot/`)")  # a plain text before a regular expression
        self.assertIn("| Shap (`Shap-User`) |", page)  # the signers' table: Shap-User signs, ShapBot doesn't
        self.assertIn("| ChatGPT |", page)  # a name no other entry has stays as it is
        self.assertIn("the User-Agent text that tells it apart, or its list id when it has none", page)  # Page.name
        muse = next(entry for entry in self.files["names"]["names"] if entry["id"] == "muse")  # traces only
        twin = dict(muse, id="muse-twin", patterns=[{"match": "token", "text": "MuseTwin", "source": "posthog"}])
        files = copy.deepcopy(self.files)
        files["names"]["names"].append(twin)
        self.assertEqual(build_agents_doc.Page(files).name(muse), "Muse (`muse`)")  # no pattern: its list id
        files = copy.deepcopy(self.files)  # a range that confirms one of them says which in its Confirms cell
        spec = next(spec for spec in files["ip_ranges"]["ranges"] if spec.get("verifies"))
        spec["verifies"].append("kimibot")
        row = next(line for line in build_agents_doc.render(files).splitlines()
                   if line.startswith(f"| {agents_doc_text.plain(spec['label'])} |"))
        self.assertIn(", Kimi (`KimiBot/`)", row)

    def test_a_company_no_page_names_is_said_as_the_tables_show_it(self):
        unknown, page = self.files["words"]["unknown_company"], build_agents_doc.render(self.files)
        unnamed = [entry for entry in self.files["names"]["names"] if entry["operator"] is None]
        self.assertTrue(unnamed)
        self.assertTrue(unknown.strip(), "the words for an unknown company show")  # an empty cell (fourth review)
        self.assertIn(f"or **{unknown}** when no page names one", page)
        names = build_agents_doc.Page(self.files)
        for entry in unnamed:  # and each such name's row says it (ABEvalBot's, ...), never an empty cell
            with self.subTest(name=entry["name"]):
                self.assertIn(f"\n| {agents_doc_text.cell(names.name(entry))} | {unknown} |", page)

    def test_a_signature_over_what_a_proxy_rewrites_is_worded_as_the_verifier_treats_it(self):
        # verdict_identity._invalid_signature: such a mismatch is unverifiable, not impersonation; the name is then
        # checked as one without a signature (verdict_address.verify_name): verified by an address in a range that
        # confirms it, impersonation outside those ranges, likely at most with no range or no address (local mode,
        # none read, a CDN's: test_verdict_identity)
        with open(os.path.join(ROOT, "agentcake", "data", "verdict.json"), encoding="utf-8") as f:
            rewritable = json.load(f)["signature_proxy_components"]
        self.assertLessEqual({"@path", "@query"}, set(rewritable), "the page names the path and the query")
        likely, page = self.files["labels"]["likely"]["label"], build_agents_doc.render(self.files)
        self.assertIn("A signature that covers such a part and doesn't match isn't impersonation by itself, because "
                      "a proxy may have changed that part. AgentCake then checks the name that the signature reports "
                      "as it checks a name without a signature: an address in a range that confirms the name verifies "
                      "it, an address outside those ranges is impersonation, and when there is no range or no "
                      f"visitor's address to check, the name is at most **{likely}**.", page)
        self.assertNotIn("AgentCake can't check the signature", page)  # it checks it: the signature doesn't match
        self.assertNotIn("Signature-Agent header, labeled", page)

    def test_claude_duet_keeps_the_source_of_its_name(self):
        # names.json's claude-agent: Anthropic's help center names Claude Duet as one product that uses its hosted
        # browser, so every visit of that browser shows as Claude Duet; the page says so and where it was read
        page = build_agents_doc.render(self.files)
        self.assertIn("Anthropic's help center names Claude Duet as a product that uses this browser, and other Claude "
                      "products may use it too ([Claude Help Center](https://support.claude.com/en/articles/18234133-"
                      "how-do-anthropic-hosted-browsers-identify-themselves-when-they-browse-the-web-on-a-user-s-behalf"
                      "), read December 5, 2026). Their visits also show as Claude Duet.", page)

    def test_a_range_is_said_to_confirm_only_the_names_it_lists(self):
        # verdict_address.verify_name: only a name some range lists under "verifies" is checked against the ranges,
        # and a verified signature stands before them (_verify; test_verdict_identity)
        verified, page = self.files["labels"]["verified"]["label"], build_agents_doc.render(self.files)
        self.assertIn("So is a name that a published IP address range confirms, reported from an address outside the "
                      "ranges that confirm it, unless a signature verifies the visit.", page)
        self.assertIn("On a server that sees the visitor's address, a confirmed name from an address in a range that "
                      f"confirms it is labeled **{verified}**, and from any other address it's dropped as "
                      "impersonation. A signature that verifies, or that doesn't match its key, decides before the "
                      "range does. When a signature that doesn't match covers a part that a proxy may rewrite, the "
                      "range decides, as described above.", page)  # fourth Codex review: a signature comes first;
        # the public repository's #38: not one a proxy may have broken (test_verdict_identity)
        self.assertNotIn("The same name from another address is dropped as impersonation.", page)
        # _verify_name: no address (local mode, none read, or a CDN's: address_check), no range is checked (Claude's
        # review of the text)
        self.assertIn("AgentCake checks IP address ranges only on a server that sees the visitor's address", page)

    def test_a_company_shows_in_place_of_a_name_only_when_nothing_else_names_the_visit(self):
        # verdict_identity: an agent range gives its company when no name holds; traces still name (fourth review)
        page = build_agents_doc.render(self.files)
        self.assertIn("A visit from a range that a company publishes for its agents, which AgentCake can't otherwise "
                      "name, shows that company in place of a name.", page)
        self.assertIn("a visit from an Agent range that AgentCake can't otherwise name shows the company in place of a "
                      "name.", page)
        self.assertNotIn("reports no name", page)


if __name__ == "__main__":
    unittest.main()
