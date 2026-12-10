"""Where a website loads cake.js from, by the settings of the AgentCake that says so (site_setup.same_site_path).

    python3 -I -m unittest discover -s tests -p test_site_route.py -v      (from the AgentCake folder)

A computer that names a server on the same-site path copies site_key and path_prefix from it, and not public_listen:
that would make this computer listen on the server's public address at its next start, open to its network, or not
start at all while a dev server holds the port. There snippet, setup --print --site and doctor --dir give the path on
the site's own domain, as the server does, and setup names no public listener, which this computer does not have. On
this computer alone, and on a computer of the subdomain route, they stay as they were. The server's own lines:
test_site_setup.py and test_doctor_site.py.

The site's server signs its tokens with the secret of the AgentCake that gets the visits, which checks them: so step 3
names this computer's secret when it is alone, and the server's on the other routes.
"""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentcake import config, doctor_site, paths, site_setup, wording  # noqa: E402
from cake_server import free_port  # noqa: E402
from site_fixtures import make_site  # noqa: E402

SITE_KEY = "ck_routetest"
DOMAIN = "brewbean.example"
SUBDOMAIN = "https://cake." + DOMAIN
ALONE = "this computer alone"  # the one route where this computer gets the visits; on the others the server does
# The settings a computer has on each route (never public_listen: that is the server's), and the page script's
# address there; None for this computer's own address, which has this run's port.
ROUTES = {"same-site path": ({"path_prefix": "/cake"}, "/cake/cake.js"),
          ALONE: ({}, None),
          "subdomain": ({"path_prefix": "/cake", "public_url": SUBDOMAIN}, SUBDOMAIN + "/cake/cake.js")}
SERVER = {"public_listen": "0.0.0.0:8080", "path_prefix": "/cake"}  # the server itself, on the same-site path

class Scratch(unittest.TestCase):
    """A scratch CAKE_HOME and a scratch website folder."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cake-test-")
        self.folder = tempfile.mkdtemp(prefix="cake-test-site-")
        for folder in (self.home, self.folder):
            self.addCleanup(shutil.rmtree, folder, True)
        env = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        env.start()
        self.addCleanup(env.stop)

    def settings(self, **values):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"site_key": SITE_KEY, **values}, f)
        return config.load_cfg()

    def printed(self, kind, folder=None):
        """setup --print --site for a new site of kind; kind None: a folder setup knows no framework of."""
        folder = folder or self.folder
        if kind:
            make_site(kind, folder, None, False)
        else:
            with open(os.path.join(folder, "README.md"), "w", encoding="utf-8") as f:
                f.write("A website.\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            site_setup.setup_print_site(folder)
        return out.getvalue()

    def script_line(self, src):
        """doctor --dir's line on the page script, for a static site whose pages load it from src."""
        c = config.load_cfg()
        make_site("static", self.folder, f'<script src="{src}" data-site="{SITE_KEY}" defer></script>')
        return doctor_site.website_checks(c, self.folder)[1]



class EachRoute(Scratch):
    def each_route(self):
        """(route, the page script's address there), with that route's settings in config.json."""
        for route, (values, src) in ROUTES.items():
            self.settings(**values)
            yield route, src or f"{config.base_url()}/cake.js"

    def test_snippet_gives_the_routes_address(self):
        for route, src in self.each_route():
            with self.subTest(route):
                self.assertEqual(site_setup.snippet(), f'<script src="{src}" data-site="{SITE_KEY}" defer></script>')

    def test_setup_print_site_gives_it(self):
        for route, src in self.each_route():
            with self.subTest(route):
                out = self.printed("static")
                self.assertIn(f"Page script:  {src}", out)
                self.assertIn(f'<script src="{src}" data-site="{SITE_KEY}" defer></script>', out)

    def test_doctor_dir_passes_the_pages_that_load_it(self):
        for route, src in self.each_route():
            with self.subTest(route):
                self.assertIs(self.script_line(src)[1], True)

    def test_doctor_dir_on_the_other_routes_does_not_take_the_same_site_path(self):
        """The server takes it on the subdomain route too, for a site moving between routes (test_doctor_site.py);
        a computer there names the subdomain only."""
        for route in (ALONE, "subdomain"):
            with self.subTest(route):
                self.settings(**ROUTES[route][0])
                self.assertIs(self.script_line(ROUTES["same-site path"][1])[1], False)


class SameSitePath(Scratch):
    """A computer that names a server on the same-site path: site_key and path_prefix, without public_listen."""

    def setUp(self):
        super().setUp()
        self.settings(**ROUTES["same-site path"][0])

    def test_setup_names_no_public_listener_and_says_where_browsers_reach_it(self):
        out = self.printed("static")
        self.assertIn(wording.text("setup_site_same_site_path", prefix="/cake"), out)
        self.assertNotIn("public listener", out)
        self.assertIn(wording.text("setup_site_tell_server_path", prefix="/cake", script="/cake/cake.js",
                                   collect="/cake/collect", legacy="/cake/c.js", secret_tell="").splitlines()[0], out)
        self.assertNotIn(wording.text("setup_site_tell_local").splitlines()[0], out)

    def test_wordpress_gets_the_full_address_on_the_sites_domain(self):
        self.settings(site_domain=DOMAIN, **ROUTES["same-site path"][0])
        out = self.printed("wordpress")
        self.assertIn(f"{wording.product()['name']} address: https://{DOMAIN}/cake", out)

    def test_doctor_dir_takes_the_full_address_the_wordpress_plugin_writes_and_not_this_computer(self):
        self.settings(site_domain=DOMAIN, **ROUTES["same-site path"][0])
        self.assertIs(self.script_line(f"https://{DOMAIN}/cake/cake.js")[1], True)
        self.assertIs(self.script_line(f"{config.base_url()}/cake.js")[1], False)


class SecretStep(Scratch):
    """Steps 3 to 5 on each route, for WordPress (the secret in wp-config.php) and for a framework that reads it from
    the environment (Express). This computer's command is a stand-in here, told apart from the server's `agentcake`
    (which a Windows checkout's bare command is too)."""
    LOCAL = "./this-computers-agentcake"
    DEPLOY = "Your coding agent can deploy your updated website"  # the line of step 5 after the secret

    def steps(self, kind, **values):
        """{number: text} of the steps setup --print --site gives for a new site of kind, with values set."""
        self.settings(**values)
        folder = tempfile.mkdtemp(prefix="cake-test-site-")
        self.addCleanup(shutil.rmtree, folder, True)
        with mock.patch.object(paths, "launcher", return_value=self.LOCAL):
            chunks = re.split(r"(?m)^(?=Step \d+\.)", self.printed(kind, folder))
        return {int(re.match(r"Step (\d+)", chunk).group(1)): chunk for chunk in chunks if chunk.startswith("Step ")}

    def test_step_3_names_the_secret_of_the_agentcake_that_gets_the_visits(self):
        product = wording.product()
        there = r"\s+".join([re.escape(product["command"]), "secret", "print", "on", "the", re.escape(product["name"]),
                             "server"])
        for kind in ("wordpress", "express"):
            for route, (values, _) in ROUTES.items():
                with self.subTest(kind=kind, route=route):
                    secret = self.steps(kind, **values)[3]
                    if route == ALONE:
                        self.assertIn(self.LOCAL + " secret init", secret)
                        self.assertNotRegex(secret, there)
                    else:
                        self.assertNotIn(self.LOCAL, secret)
                        self.assertNotIn("secret init", secret)
                        self.assertRegex(secret, there)
                    if kind == "wordpress":
                        self.assertIn("define(", secret)

    def test_on_the_server_it_is_its_own_as_before(self):
        for kind in ("wordpress", "express"):
            with self.subTest(kind):
                self.assertIn(self.LOCAL + " secret init", self.steps(kind, **SERVER)[3])

    def test_step_3_for_wordpress_changes_a_define_that_is_there_already_on_every_route(self):
        """The plugin reads a define first (edge/wordpress/agentcake), and PHP keeps the first value of a constant: a
        second define, or the environment variable, would leave a secret that wp-config.php defines already in effect.
        Each route, the server's and this computer alone's too, says to change the value there, and to set the
        variable only with no define left."""
        cases = {route: values for route, (values, _) in ROUTES.items()}
        cases["the server"] = SERVER
        for route, values in cases.items():
            with self.subTest(route):
                secret = " ".join(self.steps("wordpress", **values)[3].split())
                self.assertIn("or change the value where wp-config.php defines it already", secret)
                self.assertIn("with no such define left: the plugin reads a define first", secret)

    def test_step_4_on_a_computer_that_names_a_server_leaves_the_token_to_the_server(self):
        """doctor shows the token's line as skipped there (doctor_live.token_check), and its lines of AgentCake itself,
        Visit received among them (doctor.py): the server runs those, so no test visit to this computer is asked for."""
        for route, (values, _) in ROUTES.items():
            with self.subTest(route):
                check = self.steps("express", **values)[4]
                if route == ALONE:
                    self.assertIn("open the site in a browser", check)
                    self.assertIn(self.LOCAL + " ping", check)
                    self.assertNotIn("doctor --url", check)
                else:
                    self.assertIn("doctor --url", check)
                    self.assertNotIn("open the site in a browser", check)
                    self.assertNotIn("ping", check)
        on_the_server = self.steps("express", **SERVER)[4]
        self.assertIn("open the site in a browser", on_the_server)
        self.assertIn(self.LOCAL + " ping", on_the_server)

    def test_after_the_deploy_the_servers_doctor_is_told_the_framework_and_a_live_page(self):
        """The server has no site folder, so its doctor knows the framework only from this setting: without it a page
        with no token is the SKIP of a site that may have no middleware, which would pass a site whose middleware lost
        its secret. Step 5 of each server route names a live page as step 4 does (bare doctor on the server opens
        none), on the server itself too, whose step 4 checks the site only where it runs there."""
        command = wording.product()["command"]
        cases = {route: values for route, (values, _) in ROUTES.items() if route != ALONE}
        cases["the server"] = SERVER
        for route, values in cases.items():
            with self.subTest(route):
                steps = self.steps("express", **values)
                if values is not SERVER:
                    after_the_deploy = " ".join(steps[4].split())
                    self.assertIn(f"{command} config set framework express {command} doctor --url <a page of the live"
                                  " site>", after_the_deploy)
                check = " ".join(steps[5].split())
                self.assertIn(f"`{command} config set framework express`, and then `{command} doctor --url <a page"
                              " of the live site>` on the server", check)

    def test_a_framework_setup_cannot_tell_is_never_saved_as_unknown(self):
        """Each config set framework (step 1, and on the routes of a server steps 4 and 5 for the server) asks for the
        site's framework where setup cannot tell it, as doctor's line does: never "unknown", which would undo a
        framework saved by hand, on this computer or on the server."""
        cases = {route: values for route, (values, _) in ROUTES.items()}
        cases["the server"] = SERVER
        for route, values in cases.items():
            with self.subTest(route):
                words = " ".join(" ".join(self.steps(None, **values).values()).split())
                self.assertNotIn("config set framework unknown", words)
                self.assertIn("config set framework <", words)

    def test_step_5_says_before_the_deploy_that_a_wordpress_site_takes_wp_config_php_first(self):
        """The plugin reads the variable only when wp-config.php defines no secret (edge/wordpress/agentcake)."""
        cases = {route: values for route, (values, _) in ROUTES.items()}
        cases["the server"] = SERVER
        for route, values in cases.items():
            with self.subTest(route):
                step = self.steps("wordpress", **values)[5]
                if route == ALONE:  # step 5 sets no secret here
                    self.assertNotIn("wp-config.php", step)
                else:
                    self.assertIn("wp-config.php", step)
                    self.assertLess(step.index("wp-config.php"), step.index(self.DEPLOY))
        self.assertNotIn("wp-config.php", self.steps("express", **ROUTES["subdomain"][0])[5])


class ServerPathRules(SecretStep):
    """The server on the same-site path: its public listener answers under path_prefix, or at the site's root without
    one (site_setup.same_site_path). Step 5 names exactly the paths the load balancer sends it, as SERVER.md's path
    rules do, and the route line says where browsers reach it: neither writes //, nor sends the load balancer a whole
    path. The page script's shorter name, c.js, which pages of 0.3.x load and AgentCake serves the same (routes.py), is a
    third rule only where the pages load it, as SERVER.md says."""

    def test_under_a_path_and_at_the_sites_root(self):
        for prefix, sent in (("/cake", "/cake/cake.js and /cake/collect"), ("", "/cake.js and /collect")):
            with self.subTest(prefix=prefix):
                tell = self.steps("express", public_listen="0.0.0.0:8080", path_prefix=prefix)[5]
                route = site_setup.route_line(config.load_cfg())
                for printed in (tell, route):
                    self.assertNotIn("//", re.sub(r"https?://", "", printed))
                self.assertIn(sent, tell)
                self.assertNotIn("requests for", tell)
                self.assertIn(f"with the path {prefix or '/'}.", route)
                self.assertIn(f"Add {prefix}/c.js only if the site's pages load the script by that name.",
                              " ".join(tell.split()))


if __name__ == "__main__":
    unittest.main()
