"""What the code checks share (tools/check_hardcode.py, check_size.py, check_imports.py and check_agent_mcp.py): where
the repository is, their settings in tools/limits.json, how they read their command line and how they write a path.

    limits(check)                                   the check's section of tools/limits.json
    folder_argument(argv, doc[, default, what])     the folder the command line names, or default (the repository)
    repository_path(path, start)                    path relative to start, with / as tools/limits.json writes it

The checks run as scripts (python3 -I tools/check_size.py), so each puts the repository's root on sys.path before it
imports this module.
"""
import argparse
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIMITS = os.path.join(ROOT, "tools", "limits.json")
REPOSITORY = "the repository folder (default: the folder above tools/)"


def limits(check):
    """The check's section of tools/limits.json: "check_size", "check_hardcode", "check_imports" or
    "check_agent_mcp"."""
    with open(LIMITS, encoding="utf-8") as f:
        return json.load(f)[check]


def folder_argument(argv, doc, default=ROOT, what=REPOSITORY):
    """The folder named on the command line (default when none is), read as any command reads its line: --help
    prints the usage (doc's first paragraph, the check's docstring), and a folder that is not there is a usage error
    (exit 2), not a check of nothing."""
    parser = argparse.ArgumentParser(description=doc.split("\n\n")[0])
    parser.add_argument("folder", nargs="?", default=default, help=what)
    folder = os.path.abspath(parser.parse_args(argv).folder)
    if not os.path.isdir(folder):
        parser.error(f"{folder} is not a folder")
    return folder


def repository_path(path, start, paths=os.path):
    """path relative to start (the folder a check reads), as tools/limits.json writes paths and the checks print
    them: with / between the folders on every system. On Windows os.walk and os.path give \\, and a check that
    compared those with limits.json would report the files it exempts. paths is os.path, or ntpath in a test of
    Windows' rules."""
    return paths.relpath(path, start).replace(paths.sep, "/")
