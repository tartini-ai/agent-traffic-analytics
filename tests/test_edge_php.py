"""The PHP site middleware (edge/php), checked from Python, so that the whole suite holds it on machines without PHP:
its settings are the Node middleware's, and the WordPress plugin carries this very middleware. Where a PHP the plugin
supports runs: PHP makes cake's token for the 300 requests the Node cross-check uses, from secrets with spaces, tabs or
line breaks around them; the middleware's own tests pass (edge/php/tests/run.php); and with a cake_edge.json from an
earlier release, the middleware turns itself off and the page is still served.

    python3 -I -m unittest discover -s tests -v      (from the repository root)
"""
import json, os, random, shutil, subprocess, tempfile, unittest

from edge_python_helpers import ROOT, VECTORS, edge_token
from test_edge_vectors import random_case  # noqa: E402  (the 300 requests the Node cross-check uses too)
from tools.releasing.middleware import header_field  # noqa: E402

PHP_FOLDER = os.path.join(ROOT, "edge", "php")
PLUGIN_FOLDER = os.path.join(ROOT, "edge", "wordpress", "agentcake")
PLUGIN_COPIES = ("cake_edge.php", "cake_edge_format.php", "cake_edge.json")
NODE_ONLY = {"verdict_wait_ms"}  # botscent's wait: botscent is a JavaScript library
# What a pipe, a paste or an editor leaves around a secret: (before, after).
PADDING = (("", "\n"), ("", "\r\n"), ("  \t", "\r\n\n"), ("\t", " "))
# A value the middleware reads that the cake_edge.json of an earlier release lacks (it came in 0.6.5).
NEWER_VALUE = "secret_trim_chars"
SECRET = "test-only secret for the PHP middleware, never used elsewhere"
PROBE_TIMEOUT_S = 60
RUN_TIMEOUT_S = 120
# A site's own PHP page that mounts the middleware from the folder it is in and prints what the middleware did. The
# secret comes on stdin.
SITE_PAGE = r"""<?php
declare(strict_types=1);
require __DIR__ . '/cake_edge.php';
$warnings = [];
$edge = new \AgentCake\Edge([
    'secret' => stream_get_contents(STDIN),
    'warn' => function (string $line) use (&$warnings): void {
        $warnings[] = $line;
    },
]);
echo json_encode(['enabled' => $edge->enabled(), 'warnings' => $warnings]);
"""


def read_json(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return json.load(f)


def php_or_why_not():
    """(the php command, None), or (None, why the cross-check cannot run here)."""
    php = shutil.which("php")
    if not php:
        return None, "php is not installed"
    with open(os.path.join(PLUGIN_FOLDER, "agentcake.php"), encoding="utf-8") as f:
        required = header_field(f.read(), "Requires PHP")
    try:
        probe = subprocess.run([php, "-r", f"exit(version_compare(PHP_VERSION, '{required}', '>=') ? 0 : 1);"],
                               capture_output=True, timeout=PROBE_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, f"php does not run here ({type(error).__name__})"
    if probe.returncode == 1:
        return None, f"php here is older than {required}, the oldest the plugin supports"
    if probe.returncode != 0:
        return None, f"php does not run here (exit status {probe.returncode})"
    return php, None


class Settings(unittest.TestCase):
    def test_the_values_are_the_node_middlewares(self):
        node, ours = read_json(ROOT, "edge", "node", "defaults.json"), read_json(PHP_FOLDER, "cake_edge.json")
        self.assertEqual(ours["fixed"], node["fixed"])
        self.assertEqual(ours["headers"], read_json(ROOT, "edge", "node", "headers.json"))
        node_options = {key: value for key, value in node["options"].items() if key not in NODE_ONLY}
        self.assertEqual(ours["options"], node_options)

    def test_the_wordpress_plugin_carries_this_very_middleware_and_its_settings(self):
        for name in PLUGIN_COPIES:
            with self.subTest(name), open(os.path.join(PHP_FOLDER, name), "rb") as ours, \
                    open(os.path.join(PLUGIN_FOLDER, name), "rb") as plugin:
                self.assertEqual(plugin.read(), ours.read(), f"copy edge/php/{name} into the plugin")


class WherePHPRuns(unittest.TestCase):
    """The tests that run PHP: skipped where no PHP the plugin supports runs."""

    @classmethod
    def setUpClass(cls):
        cls.php, why = php_or_why_not()
        if why:
            raise unittest.SkipTest(why)

    def run_php(self, script, given=""):
        return subprocess.run([self.php, "-d", "display_errors=stderr", script], input=given, capture_output=True,
                              text=True, encoding="utf-8", timeout=RUN_TIMEOUT_S)


class CrossLanguage(WherePHPRuns):
    def test_php_makes_cakes_token_from_a_secret_with_spaces_tabs_or_line_breaks_around_it(self):
        rng = random.Random(4110)
        cases, expected = [], []
        for n in range(300):
            c = random_case(rng, n)
            r, secret = c["request"], VECTORS["secrets"][c["secret"]]
            expected.append(edge_token.mint(secret.encode(), r["method"], r["path"], r["headers"], c["now_ms"],
                                            ip=c["client_ip"], token_id=c["id"], verdict=c["verdict"],
                                            version=c["version"]))
            before, after = PADDING[n % len(PADDING)]
            cases.append({**c, "secret": before + secret + after})
        self.assertGreater(sum(1 for token in expected if token), 80, "enough of them are pages (97 with this seed)")
        run = self.run_php(os.path.join(PHP_FOLDER, "tests", "cross_check.php"), json.dumps(cases))
        self.assertEqual(run.returncode, 0, run.stderr)
        made = json.loads(run.stdout)
        self.assertEqual(len(made), len(cases))
        for c, want, got in zip(cases, expected, made):
            with self.subTest(c["id"]):
                self.assertEqual(got, want, "the same token, read from the secret without what is around it")


class OwnTests(WherePHPRuns):
    def test_the_middlewares_own_tests_pass_on_this_php(self):
        run = self.run_php(os.path.join(PHP_FOLDER, "tests", "run.php"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


class EarlierSettings(WherePHPRuns):
    def mount(self, settings):
        """What SITE_PAGE prints beside this release's cake_edge.php and cake_edge_format.php and these settings."""
        folder = tempfile.mkdtemp(prefix="cake-php-")
        self.addCleanup(shutil.rmtree, folder, True)
        for name in ("cake_edge.php", "cake_edge_format.php"):
            shutil.copyfile(os.path.join(PHP_FOLDER, name), os.path.join(folder, name))
        for name, text in (("cake_edge.json", json.dumps(settings)), ("page.php", SITE_PAGE)):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                f.write(text)
        run = self.run_php(os.path.join(folder, "page.php"), SECRET)
        self.assertEqual(run.returncode, 0, f"the page fails: {run.stderr}")
        return json.loads(run.stdout)

    def test_a_cake_edge_json_from_an_earlier_release_turns_the_middleware_off_and_the_page_is_served(self):
        settings = read_json(PHP_FOLDER, "cake_edge.json")
        self.assertEqual(self.mount(settings), {"enabled": True, "warnings": []}, "with this release's own settings")
        del settings["fixed"][NEWER_VALUE]
        made = self.mount(settings)
        self.assertFalse(made["enabled"], "no token")
        self.assertEqual(len(made["warnings"]), 1, made["warnings"])
        self.assertIn("cake_edge.json", made["warnings"][0], "the line names the file to copy again")


if __name__ == "__main__":
    unittest.main()
