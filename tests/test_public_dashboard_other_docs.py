"""INSTALL.md and the other documents on the dashboard's two options: on the server only, through an SSH tunnel (the
default), or at a web address of the site owner's own, with a password. Split from test_public_dashboard_docs.py,
which tests SERVER.md and deploy/Caddyfile and holds the helpers both use.

    python3 -I -m unittest discover -s tests -p test_public_dashboard_other_docs.py -v      (from the AgentCake folder)
"""
import os
import re
import shlex
import unittest

from cake_server import ROOT, SERVER_MD, read
from manual_docs import MANUAL_EN, MANUAL_ZH
from test_hosting_docs import HOSTING_MD, link_problems
from test_install_docs import INSTALL_MD, README_MD, README_ZH, code_blocks, part, section
from test_public_dashboard_docs import (CHANGELOG_MD, COMPOSE_FILE, DOMAIN, FAQ_MD, INSTALL_NAME, MARK, OPTION_A,
                                        PRIVACY_MD, SECURITY_MD, TURN_ON, config_sets, inline_code, joined,
                                        release_entry, sed_expressions, subpart)

from agentcake import config
from agentcake.datafiles import load
from agentcake.wording import product

DASHBOARD_RELEASE = "0.6.5"  # the release whose CHANGELOG entry tells how to open the dashboard at a web address


class InstallMd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.install = read(INSTALL_MD)
        cls.server = read(SERVER_MD)
        cls.start_part = subpart(cls.install, "Start AgentCake on the server")
        cls.start = joined(cls.start_part)

    def test_step_3_asks_about_the_dashboards_address_for_a_server(self):
        # option A needs the subdomain option, with the release's Caddy (SERVER.md, "At a web address")
        self.assertIn("| Dashboard address | For the subdomain option: whether to open the dashboard at a web address, "
                      "such as "
                      "`agentcake.example.com`, with a password. By default, the dashboard opens only on the server, "
                      "through an SSH tunnel. |", section(self.install, "Step 3. Ask your questions"))

    def test_the_plan_names_the_choice(self):
        self.assertIn("| Dashboard address | Only on the server, through an SSH tunnel (default), or "
                      "`agentcake.example.com` with a password |", section(self.install, "Step 4. Propose a plan"))

    def test_the_dashboards_dns_record_is_dns_only_too(self):
        """Both records in one rule: a proxied dashboard name would put its password and pages through the proxy."""
        dns = joined(subpart(self.install, "Add the DNS record"))
        self.assertNotIn("Add only the record for the new subdomain.", dns)
        self.assertIn("Add only the records for the new subdomains: the subdomain that receives visits and, if the site "
                      "owner chose the dashboard at a web address, the dashboard's name", dns)
        self.assertIn("On Cloudflare, set each record's proxy status to **DNS only** (gray cloud).", dns)

    def test_the_dns_check_waits_for_the_dashboards_name_too(self):
        self.assertIn(f"also run `dig +short A {INSTALL_NAME}`", self.start)
        self.assertIn("pass only after the records point to the server", self.start)
        self.assertIn("To check the DNS records, run `dig +short A HOSTNAME`", self.start)

    def test_the_site_owner_creates_the_account_after_the_restart(self):
        """Whoever opens the address first creates the account (api/login.py sign_up): the agent sends the site owner
        there at once, and never opens it itself."""
        self.assertIn("Run both before the restart at the end of [SERVER.md, step 5](SERVER.md#5-configure-agentcake).",
                      self.start)
        self.assertIn("**The site owner creates the dashboard's account in their browser.** Right after that restart, "
                      "tell the site owner to open `https://DASHBOARD_HOSTNAME` at once and create the account there, "
                      "with their email address and a password.", self.start)
        self.assertIn("Until an account is set up, whoever opens that address first creates it", self.start)

    def test_the_google_cloud_password_command_is_written_out(self):
        command = product()["command"]
        self.assertRegex(self.start, rf"`gcloud compute ssh agentcake --account=ACCOUNT --project=PROJECT_ID "
                                     rf"--zone=ZONE --tunnel-through-iap --command=\"sudo docker compose -f "
                                     rf"agentcake-[\d.]+/docker-compose\.yml exec {command} python3 -I -m {command} "
                                     rf"dashboard password\" --ssh-flag=\"-t\"`")

    def test_the_site_owner_learns_where_to_type_it_and_its_rules(self):
        login = load("data/login.json")
        self.assertNotIn("doesn't work for it", self.start)
        self.assertIn("in a terminal app, such as Terminal on a Mac", self.start)
        self.assertIn(f"The password needs at least {login['min_chars']} characters.", self.start)
        self.assertIn("it can't be one character repeated", self.start)
        self.assertIn(f"It can't contain `{product()['command']}`, the site's domain or the dashboard's name", self.start)

    def test_registering_waits_on_either_address(self):
        self.assertIn("The first time they open the dashboard, on the local page or at its web address, AgentCake asks "
                      "them to register", joined(section(self.install, "Step 7. Finish the setup")))

    def test_the_dns_step_adds_the_dashboards_name_too(self):
        dns = joined(subpart(self.install, "Add the DNS record"))
        self.assertIn("agentcake.example.com", dns)

    def test_the_server_turns_the_block_on_with_servers_command(self):
        (inline,) = [joined(span) for span in inline_code(self.start_part)
                     if MARK.strip() in span and span.startswith("ssh <server> ")]
        words = shlex.split(inline)
        self.assertEqual(shlex.split(words[2])[:2], ["sed", "-i"], "in place, or the file stays as it was")
        expressions, target = sed_expressions(words[2])
        (server_command,) = [line for block in code_blocks(self.server) for line in block
                             if line.startswith("sed ") and TURN_ON in line]
        expected, _ = sed_expressions(server_command.replace(f"agentcake.{DOMAIN}", INSTALL_NAME))
        self.assertEqual(expressions, expected)
        self.assertRegex(target, r"^agentcake-[\d.]+/deploy/Caddyfile$")

    def test_the_settings_are_the_dashboards_two(self):
        """By value: a port other than the one the Caddyfile's block proxies to would answer every request with 502."""
        found = config_sets(self.start_part)
        server = config_sets(part(self.server, OPTION_A))
        self.assertEqual({key: found.get(key) for key in config.DASHBOARD_SETTINGS},
                         {"dashboard_listen": server["dashboard_listen"], "dashboard_url": f"https://{INSTALL_NAME}"})

    def test_only_the_site_owner_types_the_password(self):
        command = product()["command"]
        self.assertRegex(self.start, rf"`ssh -t <server> docker compose -f agentcake-[\d.]+/docker-compose\.yml exec "
                                     rf"{command} python3 -I -m {command} dashboard password`")
        self.assertIn("Never open the address yourself, never type the email address or the password, and never ask "
                      "for them.", self.start)
        self.assertIn("If the page asks the site owner to log in instead, someone created an account first.", self.start)
        self.assertIn("The same command sets a forgotten password again, and it can change the email address.",
                      self.start)

    def test_the_last_message_gives_the_web_address(self):
        self.assertRegex(section(self.install, "Step 7. Finish the setup"),
                         rf"https://(?:agentcake\.example\.com|{INSTALL_NAME})")


class OtherDocs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.login = load("data/login.json")

    def test_no_document_says_the_dashboard_opens_only_through_a_tunnel(self):
        for path, old in ((SERVER_MD, "The dashboard is never exposed to the internet"),
                          (FAQ_MD, "The dashboard is available only at 127.0.0.1 on the server."),
                          (SECURITY_MD, "Anyone who can log in to the server can open the dashboard."),
                          (COMPOSE_FILE, "it never goes on the internet")):
            with self.subTest(document=os.path.relpath(path, ROOT)):
                text = re.sub(r"^\s*#", " ", read(path), flags=re.M) if path == COMPOSE_FILE else read(path)
                self.assertNotIn(old, joined(text), "a comment wrapped across lines is read whole")

    def test_security_md_scopes_the_login(self):
        security = joined(read(SECURITY_MD))
        scope = joined(section(read(SECURITY_MD), "What is in scope"))
        self.assertIn("The dashboard at a web address", scope)
        self.assertIn("Anyone who can log in to the server can open the local page.", security)

    def test_privacy_md_says_what_the_login_keeps(self):
        privacy = read(PRIVACY_MD)
        login = joined(section(privacy, "Opening the dashboard at a web address (optional)"))
        for words in (self.login["cookie"]["name"], f"{self.login['session_days']} days", "scrypt", "SHA-256",
                      f"first {self.login['log_hash_hex']} hexadecimal digits"):
            with self.subTest(words=words):
                self.assertIn(words, login)
        self.assertIn("the dashboard's password", joined(section(privacy, "What it never records")))
        self.assertIn("dashboard", re.search(r"^\| `cake\.db`.*$", privacy, re.M).group(0))
        self.assertIn("doesn't delete the dashboard's password", joined(section(privacy, "Deleting")))

    def test_privacy_md_says_what_it_changes_for_the_visitors_data(self):
        privacy = read(PRIVACY_MD)
        login = joined(section(privacy, "Opening the dashboard at a web address (optional)"))
        self.assertNotIn("None of it concerns your visitors.", login)
        self.assertIn("Anyone with the password, or with a login that hasn't ended, can open them from the internet. "
                      "They can also delete them, and change the settings that decide what new recordings hold, such "
                      "as **Mask elements**.", login)
        self.assertIn("The count for each address stays in memory only", login)
        self.assertIn("also turn off its block in the Caddyfile", login)
        self.assertIn("log in with it once", joined(section(privacy, "Checking")))
        raw_where = section(privacy, "Where it goes, and what goes online")
        self.assertIn("dashboard_url", raw_where)
        paragraph = raw_where.split("dashboard_url", 1)[1].split("\n\n", 1)[0]
        self.assertNotIn("no third party receives it", joined(paragraph), "the paragraph on the dashboard alone")
        where = joined(raw_where)
        self.assertIn("The dashboard's certificate makes its name public", where)
        self.assertIn("The data is stored only on your server.", where)
        self.assertIn("On Cloudflare, set the dashboard's DNS record to **DNS only**.", where)
        row = re.search(r"^\| `cake\.db`.*$", privacy, re.M).group(0)
        self.assertIn("the hash, start time and end time of each login", row)

    def test_the_other_documents_name_what_option_a_makes_public(self):
        faq = joined(section(read(FAQ_MD), "Can I run it on a server for a public website?"))
        self.assertIn("By default, only the page script and the collect endpoint are public.", faq)
        self.assertIn("Then its login page is public too.", faq)
        security = joined(read(SECURITY_MD))
        self.assertIn("the dashboard listener that Caddy reaches on 127.0.0.1 or [::1]", security)
        # an older release's entry has its own two options
        self.assertNotIn("With either option", release_entry(read(CHANGELOG_MD), DASHBOARD_RELEASE))

    def test_faq_and_readmes_name_the_web_address(self):
        self.assertIn("You can also open it at a web address of your own, such as `agentcake.example.com`, with a "
                      "password.", joined(section(read(FAQ_MD), "Can I run it on a server for a public website?")))
        self.assertIn("You can also open a server's dashboard at a web address of your own, with a password.",
                      joined(section(read(README_MD), "Install")))
        self.assertIn("也可以用你自己的网址打开服务器上的仪表板，需要输入密码。", section(read(README_ZH), "安装"))

    def test_hosting_md_prices_it(self):
        row = re.search(r"^\| Dashboard at a web address \(optional\) \| ([^|]+) \|", read(HOSTING_MD), re.M)
        self.assertTrue(row)
        self.assertEqual(row.group(1).strip(), "$0")

    def test_the_changelog_says_how_to_turn_it_on(self):
        text = joined(release_entry(read(CHANGELOG_MD), DASHBOARD_RELEASE))
        for words in ("dashboard_listen", "dashboard_url", "dashboard password"):
            with self.subTest(words=words):
                self.assertIn(words, text)

    def test_the_manuals_open_a_servers_dashboard_either_way(self):
        for path, words in (
                (MANUAL_EN, ("By default, you open the server's dashboard through an SSH tunnel, on port 7878 of your "
                             "computer.", "You can also open the dashboard at a web address of your own, such as "
                             "`https://agentcake.example.com`, with a password. See "
                             "[At a web address](../SERVER.md#at-a-web-address).")),
                (MANUAL_ZH, ("默认情况下，你要通过 SSH 隧道、从自己电脑的 7878 端口打开服务器的仪表板。",
                             "也可以用你自己的网址打开仪表板，例如 `https://agentcake.example.com`，需要输入密码。"
                             "请参阅 [At a web address](../../../SERVER.md#at-a-web-address)（英文）。"))):
            text = joined(read(path)) if path == MANUAL_EN else read(path)
            for sentence in words:
                with self.subTest(document=os.path.relpath(path, ROOT), sentence=sentence):
                    self.assertIn(sentence, text)

    def test_uninstalling_a_server_deletes_the_dashboards_records_too(self):
        """With Docker Compose and with systemd: a name that still points to a released address can send browsers to
        someone else's server."""
        for path, sentence in ((MANUAL_EN, "If you opened the dashboard at a web address, also delete its records, "
                                           "such as for `agentcake.example.com`."),
                               (MANUAL_ZH, "如果你用自己的网址打开过仪表板，也删除它的记录，例如 `agentcake.example.com` 的记录。")):
            text = joined(read(path)) if path == MANUAL_EN else read(path)
            with self.subTest(document=os.path.relpath(path, ROOT)):
                self.assertEqual(text.count(sentence), 2)

    def test_every_link_in_the_changed_documents_resolves(self):
        for path in (SERVER_MD, INSTALL_MD, SECURITY_MD, PRIVACY_MD, FAQ_MD, HOSTING_MD, README_MD, README_ZH,
                     CHANGELOG_MD, MANUAL_EN, MANUAL_ZH):
            with self.subTest(document=os.path.relpath(path, ROOT)):
                self.assertEqual(link_problems(path, read(path)), [])


if __name__ == "__main__":
    unittest.main()
