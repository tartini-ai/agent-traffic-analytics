"""Two writers of config.json at once (agentcake/config.py): the settings page, `agentcake config set` and a first
start making the site key can run together, in one process or in several.

    CAKE_HOME="$(mktemp -d)" python3 -I -X warn_default_encoding -W default -W error::EncodingWarning \\
        -m unittest discover -s tests -p test_config_lock.py -v

Each writer reads config.json, changes it and writes it back through config.json.tmp. A second writer in between
reads the settings without the first one's change and writes over it, or swaps in its own config.json.tmp, which was
the first one's, before the first one does. The tests stop the first writer just before its swap (files.replace) and
run the second meanwhile in another thread: both changes must be kept, and two first starts must agree on one site
key. The last test stops a writer in another process instead, as `agentcake config set` runs while the settings page
writes: the lock holds across processes, not only across threads.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agentcake import config, files, paths  # noqa: E402

WAIT_S = 5  # at most this long for a thread at each step
SECOND_GETS_IN_S = 0.3  # the time the second writer has to write while the first one is stopped
# The first writer in a process of its own (CAKE_HOME and this repository, argv[1], as the test's): it sets
# retention_days, says "stopped" just before its swap, goes on once told to, and says "done" once it is written.
STOPS_BEFORE_ITS_SWAP = """\
import sys
sys.path.insert(0, sys.argv[1])
from agentcake import config, files, paths
real_replace = files.replace


def replace(src, dst):
    if dst == paths.config_file():
        print("stopped", flush=True)
        sys.stdin.readline()
    real_replace(src, dst)


files.replace = replace
config.save_user(retention_days=30)
print("done", flush=True)
"""


class TwoWriters(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-config-lock-")
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"CAKE_HOME": self.home})
        env.start()
        self.addCleanup(env.stop)

    def first_stopped_before_its_swap(self, first, second):
        """Run first() in a thread stopped just before it swaps config.json in, second() in another meanwhile, then let
        the first go on; returns what each returned."""
        stopped, go, results, errors = threading.Event(), threading.Event(), {}, []
        real_replace = files.replace

        def replace(src, dst):
            if threading.current_thread().name == "first" and dst == paths.config_file():
                stopped.set()
                go.wait(WAIT_S)
            real_replace(src, dst)

        def run(work):
            try:
                results[threading.current_thread().name] = work()
            except Exception as error:  # the test reports it: a thread's own error would only be printed
                errors.append(f"{threading.current_thread().name}: {error!r}")

        with mock.patch.object(files, "replace", replace):
            one = threading.Thread(target=run, args=(first,), name="first")
            one.start()
            self.assertTrue(stopped.wait(WAIT_S), "the first writer reached its swap")
            two = threading.Thread(target=run, args=(second,), name="second")
            two.start()
            two.join(SECOND_GETS_IN_S)  # without a lock it writes now; with one it waits for the first
            go.set()
            one.join(WAIT_S)
            two.join(WAIT_S)
        self.assertEqual(errors, [], "a writer failed")
        return results.get("first"), results.get("second")

    def test_two_changes_at_once_are_both_kept(self):
        config.save_user(budget_mb=500)
        self.first_stopped_before_its_swap(lambda: config.save_user(retention_days=30),
                                           lambda: config.save_user(budget_mb=800))
        user = config.user_settings()
        self.assertEqual((user.get("retention_days"), user.get("budget_mb")), (30, 800))

    def test_two_first_starts_at_once_make_one_site_key(self):
        first, second = self.first_stopped_before_its_swap(config.ensure_cfg, config.ensure_cfg)
        key = config.user_settings()["site_key"]
        self.assertEqual((first["site_key"], second["site_key"]), (key, key))

    def test_a_change_another_process_makes_at_the_same_time_is_kept_too(self):
        config.save_user(budget_mb=500)
        first = subprocess.Popen([sys.executable, "-I", "-c", STOPS_BEFORE_ITS_SWAP, ROOT], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, text=True, encoding="utf-8")
        try:
            self.assertEqual(first.stdout.readline().strip(), "stopped", "the other process reached its swap")
            second = threading.Thread(target=config.save_user, kwargs={"budget_mb": 800})
            second.start()
            second.join(SECOND_GETS_IN_S)  # without a lock across processes it writes now
            said, _ = first.communicate("go\n", timeout=WAIT_S)
            second.join(WAIT_S)
        finally:
            if first.poll() is None:
                first.kill()
                first.communicate()
        self.assertEqual(said.strip(), "done", "the other process wrote its change")
        self.assertFalse(second.is_alive(), "this one wrote once the other let go")
        user = config.user_settings()
        self.assertEqual((user.get("retention_days"), user.get("budget_mb")), (30, 800))


if __name__ == "__main__":
    unittest.main()
