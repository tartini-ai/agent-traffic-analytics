"""The lists that ship with AgentCake: refreshed online before a release, checked when it is built.

As PostHog keeps its bot lists in the code and refreshes them with a script before a release
(products/web_analytics/scripts/refresh_bot_ip_ranges.py), AgentCake's lists, address ranges and signing keys
(tools/build_lists.py), the page that lists them (docs/agents.md, tools/build_agents_doc.py) and the time zone
database for computers without one together with each country's time zones, both from one tzdata release
(tools/build_zoneinfo.py; tools/build_timezones.py writes the second), are rebuilt by `release.py refresh` in the
working tree; the person releasing reads the summary and the diff, runs the tests and commits. `release.py build`
then works offline from that commit, and refuses one whose lists were built more than release.json "lists" ->
"max_age_days" before it: the age counts from the commit's time, not from today, so an old release still builds the
same later. It also refuses one whose lists its own list build didn't make: each list carries the fingerprint of the
sources.json, kinds.json and list-building code that made it (agentcake/detect/lists_recipe.py), and a change to them
after the refresh would ship lists that code didn't build; and one whose lists come from more than one refresh (their
built_at differ, as when a refresh's files were committed in part).
"""
import datetime
import json
import os
import subprocess
import sys

from agentcake.detect import lists, lists_recipe
from tools.releasing.settings import ROOT, ReleaseError


def refresh(repository, settings, run=subprocess.run):
    """Run the refresh scripts (they need the internet) in the repository, then list what they changed."""
    for script in settings["lists"]["refresh"]:
        print(f"release: running {script}", flush=True)
        if run([sys.executable, "-I", os.path.join(repository, script)], cwd=repository).returncode != 0:
            raise ReleaseError(f"{script} failed: nothing else was refreshed; the lists in the commit are unchanged "
                               "unless the script says otherwise")
    changed = run(["git", "-C", repository, "status", "--short", "--", *settings["lists"]["outputs"]],
                  capture_output=True, text=True, encoding="utf-8").stdout.strip()
    return changed


def built_date(tree, settings):
    """The day the lists in a tree were built (names.json "built")."""
    path = os.path.join(tree, settings["lists"]["names_file"])
    try:
        with open(path, encoding="utf-8") as f:
            return datetime.date.fromisoformat(json.load(f)["built"])
    except (OSError, KeyError, ValueError) as error:
        raise ReleaseError(f"cannot read the lists' build date from {settings['lists']['names_file']}: {error}") from None


def check_fresh(tree, settings, epoch):
    """Refuse a tree whose lists are older than max_age_days on the commit's day; returns their age in days."""
    built = built_date(tree, settings)
    committed = datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).date()
    age = (committed - built).days
    limit = settings["lists"]["max_age_days"]
    if age > limit:
        raise ReleaseError(f"the lists in this commit were built on {built}, {age} days before it (more than {limit}): "
                           "run `python3 -I tools/release.py refresh`, review and commit the result, then build again")
    return age


def check_recipe(tree, settings):
    """Refuse a tree whose lists don't each carry the fingerprint of the tree's own recipe and list-building code, or
    don't all come from one refresh (the same built_at)."""
    try:
        expected = lists_recipe.fingerprint([os.path.join(tree, os.path.relpath(path, ROOT))
                                             for path in lists_recipe.FILES])
    except OSError as error:
        raise ReleaseError(f"cannot read the list build of this commit: {error}") from None
    folder, refreshes = os.path.join(tree, os.path.dirname(settings["lists"]["names_file"])), set()
    for name in lists.SNAPSHOT_FILES:
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                head = json.load(f)
            recipe, built_at = head.get("recipe"), head.get("built_at")
        except (OSError, ValueError, AttributeError) as error:
            raise ReleaseError(f"cannot read the fingerprint of {name}: {error}") from None
        if recipe != expected:
            raise ReleaseError(f"{name} in this commit wasn't built by its own list build (its fingerprint is "
                               f"{recipe or 'missing'}, the commit's list build gives {expected}): run `python3 -I "
                               "tools/release.py refresh`, review and commit the result, then build again")
        refreshes.add(built_at if isinstance(built_at, str) else "missing")
    if len(refreshes) != 1 or "missing" in refreshes:
        raise ReleaseError("the lists in this commit come from more than one refresh (built_at "
                           f"{', '.join(sorted(refreshes))}): run `python3 -I tools/release.py refresh`, review and "
                           "commit all of its result, then build again")
