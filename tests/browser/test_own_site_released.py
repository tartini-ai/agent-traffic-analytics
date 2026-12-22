"""The page script as a release ships it, in Chromium, WebKit and Firefox: minified (tools/releasing/cakejs.py), it
tells of a visit what the readable agentcake/static/cake.js tells, which the other tests open.

A minifier gives each name of the script's own a short one. So a function whose text cake.js hands on, as it does to
the worker that it compares with the page, may use no such name: the worker would stop, the website's own error handler
would hear of it, and AgentCake would lose a sign of automation.

The page is tests/browser/pages/own-names.html as it stands. Besides what the other browser tests need (harness.py), this
one needs esbuild, which minifies a release: npm ci --ignore-scripts in tools/releasing.
CAKE_SITE_BROWSERS names the browsers, as for the others (test_own_site_typed_values.py).
"""
import json
import os
import shutil
import subprocess
import unittest

from . import collector, harness, uploads
from tools.releasing import cakejs, settings  # (collector puts the repository on sys.path)

DRIVER = os.path.join(harness.HERE, "own_names.mjs")
NAMED = os.environ.get("CAKE_SITE_BROWSERS")
BROWSERS = (NAMED or "chromium,webkit,firefox").split(",")
RELEASE = settings.load()
RULES = RELEASE["cakejs"]
PROGRAMS, ESBUILD = os.path.split(os.path.join(harness.ROOT, RULES["tools_folder"], RULES["esbuild"]))


def minified():
    """The text of cake.js as the release makes it."""
    def esbuild(text):
        return subprocess.run([shutil.which(ESBUILD, path=PROGRAMS), *RULES["flags"]], input=text, check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout
    marker = cakejs.build_config(harness.ROOT, RELEASE)["runtime_marker"]
    return cakejs.minify(collector.read(collector.CAKE_JS), marker, RULES["runtime_slot"], esbuild)


def told(records):
    """What a page view's start-up tells: the names in its records of the environment and of automation, and all that
    the probes answered."""
    signals = {record["ty"]: record for record in records}
    return sorted(signals["env"]["env"]), sorted(signals["auto"]), dict(signals["probes"], t=0)


class Released(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lacking = harness.missing()
        if not shutil.which(ESBUILD, path=PROGRAMS):
            lacking.append(f"esbuild ({' '.join(RULES['install'][:3])} in {RULES['tools_folder']})")
        if lacking:
            raise unittest.SkipTest("these browser tests need " + "; ".join(lacking))
        cls.scripts = {"readable": None, "released": minified()}

    def visit(self, browser, script):
        """(what the driver says, the visit's signals)."""
        out = harness.out_dir(f"released-{script}-{browser}")
        server = collector.serve(out, script=self.scripts[script])
        try:
            walk = subprocess.run(["node", DRIVER, "--base", f"http://127.0.0.1:{server.server_address[1]}",
                                   "--browser", browser, "--names", "", "--until", "probes"], check=False,
                                  capture_output=True, text=True, encoding="utf-8", timeout=harness.DRIVE_TIMEOUT_S,
                                  env=dict(os.environ, CAKE_PLAYWRIGHT=harness.playwright_dir()))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(0, walk.returncode, f"own_names.mjs in {browser}:\n{walk.stdout}{walk.stderr}")
        run = json.loads(walk.stdout)
        if "missing" in run:
            return run, []
        return run, [record for entry in uploads.load(out) for record in entry["batch"]["x"]]

    def test_the_minified_script_tells_what_the_readable_one_tells(self):
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                (run, records), (released, its_records) = (self.visit(browser, script) for script in self.scripts)
                if "missing" in run and not NAMED:
                    self.skipTest(f"{browser} is not installed: {run['missing']}")
                self.assertEqual(([], "function"), (run["errors"], run["cake"]))
                self.assertEqual(([], "function"), (released["errors"], released["cake"]))
                self.assertEqual(told(records), told(its_records))
                self.assertEqual([], [record for record in its_records if record["ty"] == "err"])
                compared = told(records)[-1]["workerConsistency"]
                self.assertEqual([], compared.get("differs"), compared)
                self.assertIn("Mozilla/5.0", compared["worker"]["userAgent"])


if __name__ == "__main__":
    unittest.main()
