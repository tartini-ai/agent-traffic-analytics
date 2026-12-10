"""What the tests stand on: stop_cake in tests/cake_server.py, the cleanup of a background cake a test started.

    python3 -I -m unittest discover -s tests -p test_cake_server.py -v      (from the AgentCake folder)

It returns only once `agentcake stop` has succeeded, `agentcake status` says that no cake answers (its exit 1; 2 is
the command's own error) and nothing accepts a connection on the port (a server whose health fails a moment still
listens); else it fails the test once its wait is over. Here the commands are stand-ins: nothing starts or stops.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cake_server  # noqa: E402
from cake_server import free_port  # noqa: E402

WAIT_S = 0.2  # how long stop_cake tries before it fails the test


class StopCake(unittest.TestCase):
    def stop_cake(self, status, listening=False):
        """stop_cake against stand-ins: stop succeeds, status exits with status, and the port listens or not."""
        port = free_port()
        if listening:
            server = socket.create_server(("127.0.0.1", port))
            self.addCleanup(server.close)

        def run(command, **_):
            return subprocess.CompletedProcess(command, status if command[-1] == "status" else 0, "", "")
        with mock.patch.object(cake_server.subprocess, "run", side_effect=run):
            cake_server.stop_cake({"CAKE_PORT": str(port)}, wait_s=WAIT_S)

    def test_a_cake_that_stopped_passes(self):
        self.stop_cake(cake_server.NOT_RUNNING)

    def test_a_status_that_failed_on_its_own_is_no_stop(self):
        with self.assertRaises(AssertionError):
            self.stop_cake(2)  # a usage error, say

    def test_a_port_that_still_takes_connections_is_no_stop(self):
        with self.assertRaises(AssertionError):
            self.stop_cake(cake_server.NOT_RUNNING, listening=True)


class Listening(unittest.TestCase):
    def test_a_port_nothing_listens_on_is_not_taken_for_a_listener(self):
        """Windows refuses a connection to a closed port of 127.0.0.1 only after about 2 s of retries: a shorter wait
        took the port for a listener, and every cleanup that stops a cake failed (the Windows run after round 6)."""
        self.assertFalse(cake_server.listening(free_port()))


class StoredFiles(unittest.TestCase):
    def test_owner_lock_is_read_past_the_byte_windows_locks_and_the_rest_whole(self):
        """While a server holds owner.lock, Windows lets no other process read its first byte (agentcake/locks.py), and
        the tests that look for a word in every file of a running server's folder failed on it there (test_logs.py,
        test_edge_api.py; the Windows run after round 6). Past that byte it holds only the holder's process id."""
        home = tempfile.mkdtemp(prefix="agentcake-stored-files-")
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, "replays"))
        for name, content in (("owner.lock", b"\n4242\n"), (os.path.join("replays", "chunk"), b"chunk")):
            with open(os.path.join(home, name), "wb") as f:
                f.write(content)
        self.assertEqual(dict(cake_server.stored_files(home)), {"owner.lock": b"4242\n", "chunk": b"chunk"})


class ThisCheckoutsServer(unittest.TestCase):
    def test_a_checkout_whose_path_ends_with_this_ones_runs_no_server_of_this_checkout(self):
        """Test cleanups end only this checkout's server: its script a whole argument of the command line."""
        script = os.path.join(cake_server.ROOT, "agentcake", "__main__.py")
        server = f"{sys.executable} -I -X utf8 {script} _serve\n"
        self.assertTrue(cake_server.this_checkouts_server(server))
        self.assertFalse(cake_server.this_checkouts_server(server.replace(script, "/elsewhere" + script)))
        self.assertFalse(cake_server.this_checkouts_server(None))


if __name__ == "__main__":
    unittest.main()
