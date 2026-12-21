#!/usr/bin/env python3
"""Refresh agentcake/data/zoneinfo/, the compiled IANA time zone database that AgentCake reads on a computer that has
none of its own (Windows: agentcake/timezone.py), and agentcake/data/timezones.json, the zones of each country, from the
newest tzdata package on PyPI: both from one IANA release.

    python3 -I tools/build_zoneinfo.py      (from the AgentCake folder; needs the internet)

tzdata (github.com/python/tzdata, the package Python's zoneinfo documentation names for computers without a database)
holds the IANA database's zones as zic compiles them from IANA's signed release, unaltered: TZif files (RFC 8536)
under tzdata/zoneinfo/, listed in tzdata/zones, beside IANA's zone.tab. The data is in the public domain (the tz
database's LICENSE); the package around it is Apache-2.0, and none of it is copied. The tool asks PyPI's JSON API for
the newest release and downloads its wheel. It checks that the wheel's sha256 is the one PyPI publishes for it, that
its TZif files are the zones tzdata/zones lists, each one zoneinfo reads, under names that stay apart as file names on
every system, and that zone.tab lists only those zones. Then it puts the TZif files, under their zone names, in the
folder's place (the package's Python files, zone.tab, tzdata.zi and leapseconds stay out), and timezones.json, which
tools/build_timezones.py writes from that zone.tab, in its own, as pytz reads its country_timezones from the zone.tab
of the release its zones come from. Nothing is written when a check fails, and the folder and timezones.json stay as
they were when putting the new ones in place fails or is stopped before the new list is in place (once it is, the new
pair stays: install). `release.py refresh` runs it with the other lists;
then update tzdata's version in THIRD_PARTY.md. Run one refresh at a time in a checkout, as the one person releasing
does: one that failed could put back the folder as it was before another one's new list, and the two would not match.
"""
import ast
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
import zipfile
import zoneinfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agentcake import downloads  # noqa: E402  (the repository goes on sys.path first)
from tools import build_timezones  # noqa: E402

PYPI_JSON = "https://pypi.org/pypi/tzdata/json"  # PyPI's JSON API: the newest release, its files and their sha256
OUT = os.path.join(ROOT, "agentcake", "data", "zoneinfo")
ZONES_FOLDER = "tzdata/zoneinfo/"  # where the wheel holds zic's output
ZONE_LIST = "tzdata/zones"  # the wheel's list of its compiled zones, one name a line
ZONE_TAB = "tzdata/zoneinfo/zone.tab"  # IANA's zone.tab: each country's zones
VERSION_FILE = "tzdata/__init__.py"  # its IANA_VERSION names the IANA release, "2026f"
IANA_RELEASE = re.compile(r"[0-9]{4}[a-z]+")  # IANA names its releases by the year and letters: "2026f"
TZIF = b"TZif"  # protocol: RFC 8536 3.1, the magic that begins a compiled zone
SHA256 = re.compile(r"[0-9a-f]{64}")  # a sha256 as PyPI's JSON API writes it
ZONE_NAME = re.compile(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*")  # IANA's names: "Etc/GMT+5", "America/Port-au-Prince"
# protocol: the names Windows keeps for devices in any case (learn.microsoft.com, "Naming Files, Paths, and Namespaces")
WINDOWS_DEVICE = re.compile(r"(?i)CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]")
TIMEOUT_S = 60  # one download of about 350 kB


class RefreshError(Exception):
    """A check failed; nothing was written."""


class ZoneBytes(io.BytesIO):
    """A compiled zone's bytes as zoneinfo's reader takes them, reading past their end refused (EOFError): the reader
    of Python 3.11, 3.12, 3.13 before 3.13.12 and 3.14 before 3.14.3 asks for the next byte of a footer without its
    closing newline forever (zoneinfo/_common.py load_data, `while (c := fobj.read(1)) != b"\n"`); later ones raise
    ValueError."""

    def read(self, size=-1):
        data = super().read(size)
        if size is not None and len(data) < size:
            raise EOFError(f"the file ends {size - len(data)} bytes early")
        return data


def fetch_url(url):
    try:
        with downloads.urlopen(url, TIMEOUT_S) as answer:
            body = answer.read()
            downloads.check_whole(answer, len(body))
    except downloads.ATTEMPT_ERRORS as error:
        raise RefreshError(f"{url}: {error}") from error
    return body


def newest_wheel(fetch):
    """{"version", "url", "sha256"} of the wheel of tzdata's newest release, as PyPI's JSON API lists it: its fields
    of the kinds that API gives, before anything is downloaded."""
    try:
        answer = json.loads(fetch(PYPI_JSON))
        version = answer["info"]["version"]
        wheels = [{"url": entry["url"], "sha256": entry["digests"]["sha256"]} for entry in answer["urls"]
                  if entry["packagetype"] == "bdist_wheel" and not entry["yanked"]]
        if not isinstance(version, str) or not all(map(as_pypi_lists, wheels)):
            raise ValueError(f"a version, URL or sha256 PyPI does not write: {version!r}, {wheels!r}")
    except (ValueError, LookupError, TypeError) as error:
        raise RefreshError(f"{PYPI_JSON} is not an answer of PyPI's JSON API: {error!r}") from error
    if len(wheels) != 1:
        raise RefreshError(f"{PYPI_JSON} lists {len(wheels)} wheels of tzdata {version}, not one")
    return dict(wheels[0], version=version)


def as_pypi_lists(wheel):
    """Whether a wheel's URL and sha256 are written as PyPI's JSON API writes them: https to a host (a port that is
    none raises ValueError), 64 hexadecimal digits."""
    url, sha256 = wheel["url"], wheel["sha256"]
    if not isinstance(url, str) or not isinstance(sha256, str):
        return False
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" and bool(parts.hostname) and parts.port != 0 and bool(SHA256.fullmatch(sha256))


def checked(wheel, fetch):
    """The wheel's bytes, once their sha256 is the one PyPI publishes."""
    data = fetch(wheel["url"])
    found = hashlib.sha256(data).hexdigest()
    if found != wheel["sha256"]:
        raise RefreshError(f"{wheel['url']} has sha256 {found}, not {wheel['sha256']} as PyPI publishes")
    return data


def read_wheel(data, url):
    """(compiled zones, IANA version, zone.tab's {zone: countries}) of the wheel's bytes; an error names url. Any
    error reading them is a RefreshError: zipfile's own and its decoders' differ with the compression and the Python
    (zlib.error, OSError of bz2, LZMAError, ZstdError on 3.14, RuntimeError for an encrypted member, KeyError for a
    missing one), as do those of a version file or a zone.tab that is not one (SyntaxError, ValueError)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            zones = compiled_zones(archive)
            return zones, iana_version(archive), countries(archive, zones)
    except RefreshError as error:
        raise RefreshError(f"{url}: {error}") from error
    except Exception as error:
        raise RefreshError(f"{url} cannot be read as a tzdata wheel: {error!r}") from error


def compiled_zones(archive):
    """{zone name: TZif bytes} of every compiled zone the wheel holds: exactly the ones its zone list names, each one
    zoneinfo reads, under names that stay apart in the folder on every system. Each member is read by its own entry,
    and a name the wheel holds twice is refused: read by name, only the last of them would be."""
    zones, members = {}, set()
    for member in archive.infolist():
        if member.filename in members:
            raise RefreshError(f"the wheel holds {member.filename} twice")
        members.add(member.filename)
        if member.filename.startswith(ZONES_FOLDER):
            data = archive.read(member)
            if data.startswith(TZIF):
                zones[member.filename[len(ZONES_FOLDER):]] = data
    check_names(zones)
    listed = set(archive.read(ZONE_LIST).decode("utf-8").split())
    if not listed or set(zones) != listed:
        raise RefreshError(f"the wheel's compiled zones are not the ones its {ZONE_LIST} lists: missing "
                           f"{sorted(listed - set(zones))}, not listed {sorted(set(zones) - listed)}")
    for zone, data in zones.items():
        try:  # a damaged file raises ValueError, struct.error, AssertionError or (ZoneBytes) EOFError
            zoneinfo.ZoneInfo.from_file(ZoneBytes(data), key=zone)
        except Exception as error:
            raise RefreshError(f"zoneinfo cannot read the wheel's zone {zone}: {error!r}") from error
    return zones


def check_names(zones):
    """Each zone's name is IANA's characters, with no part that leaves the folder or that Windows keeps for a device,
    and no two paths the zones make in the folder (the zones and the folders they are in) differ only in case or are a
    zone and a folder: Windows and macOS find files whatever the case, so one would take the other's place."""
    paths = {}  # each path's lower case: (the path, "zone" or "folder")
    for zone in zones:
        parts = zone.split("/")
        if not ZONE_NAME.fullmatch(zone) or ".." in parts or any(WINDOWS_DEVICE.fullmatch(part) for part in parts):
            raise RefreshError(f"the wheel holds a zone whose name is not a time zone's: {zone!r}")
        for depth in range(1, len(parts) + 1):
            path = ("/".join(parts[:depth]), "zone" if depth == len(parts) else "folder")
            other = paths.setdefault(path[0].lower(), path)
            if other != path:
                raise RefreshError(f"the wheel's zones would share a file name: {other} and {path}")


def iana_version(archive):
    for node in ast.parse(archive.read(VERSION_FILE).decode("utf-8")).body:
        names = [getattr(target, "id", None) for target in node.targets] if isinstance(node, ast.Assign) else []
        if "IANA_VERSION" in names:  # a string written as it is: nothing of the file is evaluated
            value = node.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str) and IANA_RELEASE.fullmatch(value.value):
                return value.value
            raise RefreshError(f"the wheel's {VERSION_FILE} names no IANA release: "
                               f"IANA_VERSION = {ast.unparse(value)}")
    raise RefreshError(f"the wheel's {VERSION_FILE} names no IANA_VERSION")


def countries(archive, zones):
    """zone.tab's {zone name: [country codes]}, each zone one the wheel compiles (a line that is no zone's: ValueError,
    build_timezones.zone_countries)."""
    found = build_timezones.zone_countries(archive.read(ZONE_TAB).decode("utf-8").splitlines())
    if not found or set(found) - set(zones):
        raise RefreshError(f"the wheel's zone.tab lists zones it does not compile: {sorted(set(found) - set(zones))}")
    return found


def install(zones, out, listed_text, listed):
    """Write zones, and listed_text, into a folder of this run's own beside out (tempfile.mkdtemp: new, no other run's
    and no link), then put both in place: out's files move into the run's folder first, the new zones take out's place,
    and the new list takes listed's last (os.replace: whole, or not at all). When a step fails or is stopped, out and
    listed are left as they were, unless the list is in place by then (Python raises a Ctrl+C that comes during a call
    once the call returns): the new pair stays. Were putting them back to fail, or where things are not to be found
    out, out's own entry stays in the run's folder (.zoneinfo-<letters>/old, beside out), which a note on the error
    names, and nothing removes it. One refresh at a time (the module's docstring)."""
    scratch = tempfile.mkdtemp(prefix=f".{os.path.basename(out)}-", dir=os.path.dirname(out))
    new, old, new_list = (os.path.join(scratch, name) for name in ("new", "old", "list"))
    staged = False
    try:
        os.mkdir(new)
        for zone, data in zones.items():
            path = os.path.join(new, *zone.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        with open(new_list, "w", encoding="utf-8", newline="\n") as f:  # "\n" on Windows too: the same bytes
            f.write(listed_text)
        staged = True
        if os.path.isdir(out):
            os.rename(out, old)
        os.rename(new, out)
        os.replace(new_list, listed)
    except BaseException as error:
        if paired(out, new if staged else None, new_list, old, error):
            remove(scratch, error)
        raise
    shutil.rmtree(scratch)


def paired(out, new, new_list, old, error):
    """Whether out and listed are a pair again after error: the new pair, when the last step took the list; else out
    as it was, the new zones, staged in new (None: not yet), leaving its place when they took it, and out's own entry,
    when it moved to old, coming back. Where each one is is read from the entries themselves (a rename is whole, or
    not done; out may be a link, which points nowhere from old), so a stop between two steps leaves nothing out. False,
    with a note on error saying where out's own entry is, when putting it back fails or is stopped too, unless the last
    rename was done before the stop was raised."""
    try:
        if new and not present(new_list):
            return True
        if new and not present(new):
            os.rename(out, new)
        if present(old):
            os.rename(old, out)
        return True
    except BaseException as again:  # error, the first, is raised: the note keeps this one and where out's entry is
        if not present(old) and (not new or present(new)):
            return True
        kept = f": it is kept as {old}" if os.path.lexists(old) else ""  # the note's words only: nothing is removed
        error.add_note(f"{out} could not be put back as it was ({again!r}){kept}")
        return False


def present(path):
    """Whether path is an entry (a link, wherever it points); an error other than its absence is raised: os.path.lexists
    and exists answer no for a path they cannot look up (a permission, a disk's error), which would take a step for done
    and the run's folder, out's only copy in it, for no longer needed."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    return True


def remove(scratch, error):
    """The run's folder gone, once out and listed are a pair again; when it cannot be, a note on error names it, and
    error stays the one raised."""
    try:
        shutil.rmtree(scratch)
    except OSError as again:
        error.add_note(f"{scratch} could not be removed ({again!r})")


def refresh(fetch, out=OUT, timezones=build_timezones.OUT):
    """Replace out with the newest tzdata wheel's compiled zones, and timezones with its zone.tab's zones; returns what
    was written."""
    wheel = newest_wheel(fetch)
    zones, iana, zone_tab = read_wheel(checked(wheel, fetch), wheel["url"])
    install(zones, out, build_timezones.text(zone_tab, iana, build_timezones.other_names(zones, zone_tab)), timezones)
    return dict(wheel, iana=iana, zones=len(zones), listed=len(zone_tab))


def main():
    try:
        release = refresh(fetch_url)
    except RefreshError as error:
        print(f"build_zoneinfo: {error}; nothing was written", file=sys.stderr)
        return 1
    print(f"tzdata {release['version']} (IANA {release['iana']}): {release['zones']} zones written to "
          f"{os.path.relpath(OUT, ROOT)} and {release['listed']} of zone.tab to "
          f"{os.path.relpath(build_timezones.OUT, ROOT)}, from {release['url']} (sha256 {release['sha256']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
