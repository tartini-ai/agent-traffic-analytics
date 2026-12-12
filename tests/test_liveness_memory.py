"""The memory side of `agentcake serve`'s watch: agentcake/process_memory.py, and doctor's Memory line
(agentcake/doctor_memory.py).

    python3 -I -m unittest discover -s tests -p test_liveness_memory.py -v      (from the AgentCake folder)

The cgroup limit is read from stand-in cgroup folders (v2 and v1, as the host and as a container sees them), the least
along the path and never more than the machine's memory. serve settles its memory before anything else; on Linux
transparent huge pages are then off for its process (prctl) and glibc's malloc keeps fewer arenas (mallopt), checked in
a process of its own. Doctor's line takes each of its forms in at most 5 sentences and 54 words.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from agentcake import doctor_memory, liveness, process_memory, server  # noqa: E402
from agentcake.doctor_lines import WARN  # noqa: E402

MB = 1024 * 1024
V1_NO_LIMIT = "9223372036854771712"  # what cgroup v1 holds where no limit is set, with 4 KiB pages


class Memory(unittest.TestCase):
    """process_memory.py's cgroup limit, from stand-in cgroup folders."""

    def tree(self, files):
        root = tempfile.mkdtemp(prefix="cake-cgroup-")
        self.addCleanup(shutil.rmtree, root, True)
        for name, content in files.items():
            os.makedirs(os.path.dirname(os.path.join(root, name)), exist_ok=True)
            with open(os.path.join(root, name), "w", encoding="ascii") as f:
                f.write(content)
        return root

    def limit(self, files, cgroup):
        root = self.tree(dict(files, **{"proc/cgroup": cgroup}))
        names = dict(process_memory.settings(), cgroup_root=os.path.join(root, "fs"),
                     cgroup_file=os.path.join(root, "proc/cgroup"))
        with mock.patch.object(process_memory, "settings", return_value=names):
            return process_memory._cgroup_limit()

    def test_v2_the_least_along_the_path(self):
        files = {"fs/cgroup.controllers": "memory", "fs/system.slice/memory.max": "max",
                 "fs/system.slice/cake.service/memory.max": "629145600\n"}
        self.assertEqual(629145600, self.limit(files, "0::/system.slice/cake.service\n"))
        files["fs/system.slice/memory.max"] = "524288000"
        self.assertEqual(524288000, self.limit(files, "0::/system.slice/cake.service\n"))

    def test_v2_in_a_container_reads_its_own_root(self):
        files = {"fs/cgroup.controllers": "memory", "fs/memory.max": "629145600"}
        self.assertEqual(629145600, self.limit(files, "0::/\n"))

    def test_v2_without_a_limit(self):
        files = {"fs/cgroup.controllers": "memory", "fs/memory.max": "max"}
        self.assertIsNone(self.limit(files, "0::/\n"))

    def test_v1(self):
        files = {"fs/memory/docker/abc/memory.limit_in_bytes": "629145600",
                 "fs/memory/memory.limit_in_bytes": V1_NO_LIMIT}
        self.assertEqual(629145600, self.limit(files, "12:memory:/docker/abc\n3:cpu,cpuacct:/docker/abc\n"))

    def test_v1_in_a_container_reads_its_own_root(self):
        files = {"fs/memory/memory.limit_in_bytes": "629145600"}  # the mount is the container's cgroup: no docker/abc
        self.assertEqual(629145600, self.limit(files, "12:memory:/docker/abc\n"))

    def test_never_more_than_the_machine(self):
        machine = 1024 * MB
        with mock.patch.object(process_memory, "_linux", return_value=True), \
                mock.patch.object(process_memory, "_machine_bytes", return_value=machine):
            for cgroup, most in ((int(V1_NO_LIMIT), machine), (None, machine), (600 * MB, 600 * MB)):
                with mock.patch.object(process_memory, "_cgroup_limit", return_value=cgroup):
                    self.assertEqual(most, process_memory.limit_bytes(), cgroup)

    def test_off_linux_nothing_is_measured(self):
        with mock.patch.object(process_memory, "_linux", return_value=False):
            self.assertEqual((None, None, (False, False)), (process_memory.anon_bytes(), process_memory.limit_bytes(),
                                                            process_memory.settle()))

    def test_own_memory_counts_what_is_in_swap(self):
        for content, expected in (("Name:\tpython3\nRssAnon:\t  1000 kB\nRssFile:\t 50 kB\nVmSwap:\t  24 kB\n", 1024),
                                  ("RssAnon:\t  1000 kB\n", 1000), ("VmRSS:\t  1000 kB\n", None)):
            root = self.tree({"status": content})
            names = dict(process_memory.settings(), status_file=os.path.join(root, "status"))
            with mock.patch.object(process_memory, "settings", return_value=names), \
                    mock.patch.object(process_memory, "_linux", return_value=True):
                self.assertEqual(expected and expected * 1024, process_memory.anon_bytes(), content)

    def test_serve_settles_its_memory_first(self):
        class First(Exception):
            pass
        later = [mock.patch.object(server, name, side_effect=AssertionError(name + " came before settle()"))
                 for name in ("ensure_cfg", "make_listeners", "stop_on_signals")]
        with mock.patch.object(server.process_memory, "settle", side_effect=First), \
                later[0], later[1], later[2]:
            with self.assertRaises(First):  # before its settings, listeners and threads
                server._serve()

    @unittest.skipUnless(sys.platform.startswith("linux"), "prctl(PR_SET_THP_DISABLE) and glibc's mallopt are Linux's")
    def test_huge_pages_off_and_fewer_arenas_for_the_process(self):
        code = ("import ctypes, platform; from agentcake import process_memory; done = process_memory.settle(); "
                "print(done[0], ctypes.CDLL(None).prctl(42, 0, 0, 0, 0), done[1], platform.libc_ver()[0])")
        out = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); " + code,
                              os.path.dirname(HERE)], capture_output=True, encoding="utf-8", check=True).stdout.split()
        self.assertEqual(["True", "1"], out[:2])  # 42: PR_GET_THP_DISABLE, 1 once it is set
        self.assertEqual("True" if out[3] == "glibc" else "False", out[2])  # mallopt(M_ARENA_MAX) is glibc's


class DoctorLine(unittest.TestCase):
    """doctor's Memory line, in each of its forms, in at most 5 sentences and 54 words."""

    def lines(self, used, restarts=()):
        health = {"memory": {"used_bytes": used, "limit_bytes": 600 * MB, "restarts": list(restarts)}}
        return doctor_memory.lines(health, {"timezone": "UTC"})

    def test_forms(self):
        now = liveness.now_ms()
        long_ago = now - 30 * 24 * 3600 * 1000
        cases = ((100 * MB, (), True), (400 * MB, (), WARN), (100 * MB, ({"at_ms": long_ago, "why": "memory"},), True),
                 (100 * MB, ({"at_ms": now, "why": "memory", "used_bytes": 480 * MB, "limit_bytes": 600 * MB},), WARN),
                 (100 * MB, ({"at_ms": now, "why": "stalled", "address": "[::1]:8080"},) * 3, WARN))
        for used, restarts, verdict in cases:
            (name, got, info), = self.lines(used, restarts)
            self.assertEqual(verdict, got, info)
            self.assertLessEqual(len([s for s in info.replace(". ", ".\n").splitlines() if s.strip()]), 5, info)
            self.assertLessEqual(len(info.split()), 54, info)

    def test_one_restart_is_counted_in_words_that_fit(self):
        restart = {"at_ms": liveness.now_ms(), "why": "stalled", "address": "127.0.0.1:8080"}
        (_, _, info), = self.lines(100 * MB, (restart,))
        self.assertIn("Restarts: 1.", info)

    def test_nothing_to_say(self):
        for health in (None, {}, {"memory": {"used_bytes": None, "limit_bytes": None, "restarts": []}}):
            self.assertEqual([], doctor_memory.lines(health, {}))


if __name__ == "__main__":
    unittest.main()
