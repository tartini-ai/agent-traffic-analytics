"""Browser tests of cake.js: Playwright drives Chromium, collector.py keeps the uploads.

Test discovery imports this package before any test module, so it starts the guard that keeps the tests out of the
person's own AgentCake data folder, ~/.cake (tests/cake_home.py): unless CAKE_HOME names a scratch folder, the run
fails here, a run of one module too.
"""
import os
import sys

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
import cake_home  # noqa: E402

cake_home.require()
