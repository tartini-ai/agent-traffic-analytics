"""Where the release tests run. Each release test module that runs the release tools (tools/releasing) imports this
before its other imports from the repository: on Windows it stops the module, which unittest then reports as skipped,
with the reason below. test_release_workflow.py, which only reads release.yml and release.json, runs there too.

No release is built on Windows: .github/workflows/release.yml builds it on Linux, and one built by hand is built on
Linux or macOS. The release tests count on what those systems have: POSIX file modes (and the byte-for-byte rebuilds
that keep them), shasum, a venv's bin/ folder and sh scripts.
"""
import os
import unittest

if os.name == "nt":
    raise unittest.SkipTest("no release is built on Windows (release.yml builds on Linux): these tests count on POSIX "
                            "file modes, shasum, a venv's bin/ folder and sh")
