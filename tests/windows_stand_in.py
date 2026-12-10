"""Windows stood in on macOS and Linux, for the words AgentCake shows there: paths.windows() answers True, and the home
folder, this Python and the .pyz it runs from are made-up Windows paths (the words that name them need no file).

    with windows():          the Windows branches run, with HOME as $env:USERPROFILE and PYTHON PYZ as the launcher
"""
import contextlib
import os
import sys
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentcake import paths  # noqa: E402

HOME = "C:\\Users\\Jane Doe"
PYTHON = HOME + "\\AppData\\Local\\Python\\pythoncore-3.14-64\\python.exe"
PYZ = HOME + "\\agentcake\\agentcake.pyz"
PAGE_LAUNCHER = ('& "$env:USERPROFILE\\AppData\\Local\\Python\\pythoncore-3.14-64\\python.exe" '
                 '"$env:USERPROFILE\\agentcake\\agentcake.pyz"')


@contextlib.contextmanager
def windows(pyz=PYZ, python=PYTHON, home=HOME):
    with mock.patch.object(paths, "windows", return_value=True), mock.patch.dict(os.environ, {"USERPROFILE": home}), \
            mock.patch.object(paths, "running_pyz", return_value=pyz), mock.patch.object(sys, "executable", python):
        yield
