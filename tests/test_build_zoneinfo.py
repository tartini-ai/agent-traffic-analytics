"""tools/build_zoneinfo.py: agentcake/data/zoneinfo/, the compiled time zone database AgentCake brings for a computer
that has none (Windows), and data/timezones.json, refreshed together from the newest tzdata wheel on PyPI.

    python3 -I -m unittest discover -s tests -p test_build_zoneinfo.py -v      (from the AgentCake folder)

The wheel must have the sha256 PyPI publishes for it, and its compiled zones (TZif files) must be the ones its zone list
names, each one zoneinfo reads, under names that stay apart as file names on every system. They are written unchanged,
under their names, in the folder's place, and timezones.json is written from the same wheel's zone.tab. An answer or a
wheel that fails a check writes nothing, and an error about a wheel names it; putting the two in place, when it fails
or is stopped before the list is in place, leaves both as they were. PyPI is replaced by a made-up answer and wheel
here, of zones copied from the database AgentCake brings: nothing goes online.
"""
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
import warnings
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tools import build_zoneinfo  # noqa: E402

WHEEL_URL = "https://files.example/tzdata-2099.1-py2.py3-none-any.whl"
ZONE_TAB = b"# tz zone descriptions\nUS\t+340308-1181434\tAmerica/Los_Angeles\tPacific\n"
OTHER_FILES = {"tzdata/__init__.py": b'__version__ = "2099.1"\nIANA_VERSION = "2099a"\n',
               "tzdata/zoneinfo/__init__.py": b"", "tzdata/zoneinfo/America/__init__.py": b"",
               "tzdata/zoneinfo/leapseconds": b"# leap\n", "tzdata/zoneinfo/tzdata.zi": b"# version 2099a\n",
               "tzdata-2099.1.dist-info/licenses/LICENSE": b"..."}
EARLIER = {"Mars/Olympus": b"TZif2 an earlier build"}
EARLIER_LIST = '{"zones": {}}\n'


def compiled(name):
    """A zone as zic compiles it: the copy in the database AgentCake brings."""
    with open(os.path.join(ROOT, "agentcake", "data", "zoneinfo", *name.split("/")), "rb") as f:
        return f.read()


ZONES = {name: compiled(name) for name in ("America/Los_Angeles", "Etc/GMT+5", "UTC")}


class Stop(BaseException):
    """A stop, as Ctrl+C's KeyboardInterrupt is one, but one unittest takes as a test's error, not as the run's end."""


def wheel(zones=ZONES, listed=None, zone_tab=ZONE_TAB, others=OTHER_FILES, method=zipfile.ZIP_STORED):
    """A tzdata wheel's bytes, as python/tzdata builds it: zic's output under tzdata/zoneinfo/ beside zone.tab, the list
    of its zones (listed, else the zones' names) and files around them (others), compressed by method."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=method) as archive:
        for name, data in others.items():
            archive.writestr(name, data)
        archive.writestr("tzdata/zones", "".join(f"{name}\n" for name in (zones if listed is None else listed)))
        archive.writestr("tzdata/zoneinfo/zone.tab", zone_tab)
        for name, data in zones.items():
            archive.writestr("tzdata/zoneinfo/" + name, data)
    return out.getvalue()


def compressed_as_zipfile_cannot_read(data):
    """A zip's bytes with every member's compression method set to 99, one zipfile has no reader for, in its local and
    central headers (APPNOTE.TXT 4.3.7 and 4.3.12: the method is 8 and 10 bytes after their signatures)."""
    out = bytearray(data)
    for signature, at in ((b"PK\x03\x04", 8), (b"PK\x01\x02", 10)):
        found = out.find(signature)
        while found >= 0:
            out[found + at:found + at + 2] = (99).to_bytes(2, "little")
            found = out.find(signature, found + len(signature))
    return bytes(out)


def damaged(data):
    """A zip's bytes with each member's data overwritten past its first 9 bytes (zipfile's LZMA header, APPNOTE.TXT
    5.8.8), its headers kept: decompressing it raises the decoder's own error (bz2's OSError, lzma's LZMAError). A local
    header is 30 bytes, with the lengths of the name and extra field that follow it 26 bytes in."""
    out = bytearray(data)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for member in archive.infolist():
            data_at = member.header_offset + 30 + sum(struct.unpack("<HH", out[member.header_offset + 26:
                                                                                member.header_offset + 30]))
            out[data_at + 9:data_at + member.compress_size] = b"\xa5" * (member.compress_size - 9)
    return bytes(out)


def pypi(wheel_bytes, files=None, answer=None):
    """fetch for the tool: PyPI's JSON answer (answer, else one naming one wheel with the sha256 of wheel_bytes), and
    that wheel."""
    published = {"packagetype": "bdist_wheel", "filename": os.path.basename(WHEEL_URL), "url": WHEEL_URL,
                 "digests": {"sha256": hashlib.sha256(wheel_bytes).hexdigest()}, "yanked": False}
    sdist = {"packagetype": "sdist", "filename": "tzdata-2099.1.tar.gz", "url": "https://files.example/tzdata.tar.gz",
             "digests": {"sha256": "0" * 64}, "yanked": False}
    if answer is None:
        answer = json.dumps({"info": {"version": "2099.1"},
                             "urls": [sdist, published] if files is None else files}).encode()
    return lambda url: answer if url == build_zoneinfo.PYPI_JSON else wheel_bytes


class Refresh(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="cake-zoneinfo-")
        self.addCleanup(shutil.rmtree, self.folder)
        self.out, self.timezones = os.path.join(self.folder, "zoneinfo"), os.path.join(self.folder, "timezones.json")
        os.makedirs(os.path.join(self.out, "Mars"))
        with open(os.path.join(self.out, "Mars", "Olympus"), "wb") as f:
            f.write(EARLIER["Mars/Olympus"])
        with open(self.timezones, "w", encoding="utf-8") as f:
            f.write(EARLIER_LIST)

    def refresh(self, fetch):
        return build_zoneinfo.refresh(fetch, self.out, self.timezones)

    def written(self, out=None):
        found = {}
        for folder, _, names in os.walk(out or self.out):
            for name in names:
                with open(os.path.join(folder, name), "rb") as f:
                    found[os.path.relpath(os.path.join(folder, name), out or self.out).replace(os.sep, "/")] = f.read()
        return found

    def assert_nothing_written(self, case=None):
        self.assertEqual(self.written(), EARLIER, case)
        with open(self.timezones, encoding="utf-8") as f:
            self.assertEqual(f.read(), EARLIER_LIST, case)
        self.assertEqual(sorted(os.listdir(self.folder)), ["timezones.json", "zoneinfo"], "no scratch folder left")

    def assert_refused(self, wheel_bytes, pattern, case):
        """The wheel is refused, by an error that names it and says pattern, and nothing is written."""
        with self.assertRaisesRegex(build_zoneinfo.RefreshError, pattern) as caught:
            self.refresh(pypi(wheel_bytes))
        self.assertIn(WHEEL_URL, str(caught.exception), case)
        self.assert_nothing_written(case)

    def failing_rename(self, *errors):
        """os.rename for the tool, raising errors, one each time it would move a folder to out, while there are any."""
        errors = list(errors)

        def rename(source, target):
            if target == self.out and errors:
                raise errors.pop(0)
            os.replace(source, target)

        return mock.patch.object(build_zoneinfo.os, "rename", rename)

    def test_the_compiled_zones_replace_the_folder_unchanged_and_zone_tab_gives_the_list(self):
        release = self.refresh(pypi(wheel()))
        self.assertEqual(self.written(), ZONES)
        with open(self.timezones, encoding="utf-8") as f:
            listed = json.load(f)
        self.assertEqual((listed["tzdata"], listed["zones"]), ("2099a", {"America/Los_Angeles": ["US"]}))
        self.assertEqual([release[key] for key in ("version", "iana", "zones", "listed")], ["2099.1", "2099a", 3, 1])
        self.assertEqual(sorted(os.listdir(self.folder)), ["timezones.json", "zoneinfo"], "no scratch folder left")

    def test_a_zones_other_names_are_listed_with_its_countries(self):
        """A name is another one of a zone in zone.tab when it is compiled to the same bytes (US/Pacific here, and not
        the area-wide PST, though it is too)."""
        pacific = compiled("America/Los_Angeles")
        self.refresh(pypi(wheel(dict(ZONES, **{"US/Pacific": pacific, "PST": pacific}))))
        with open(self.timezones, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["other_names"], {"US/Pacific": ["US"]})

    def test_a_wheel_without_the_sha256_pypi_publishes_writes_nothing(self):
        fetch = pypi(wheel())
        with self.assertRaisesRegex(build_zoneinfo.RefreshError, "sha256"):
            self.refresh(lambda url: fetch(url) if url == build_zoneinfo.PYPI_JSON else wheel()[:-1])
        self.assert_nothing_written()

    def test_a_zone_named_outside_the_folder_or_as_a_system_keeps_no_file_writes_nothing(self):
        """The last five would share a file name with another zone, or its folder, on Windows or macOS."""
        for name in ("../escaped", "America/../../escaped", "/escaped", "America/Los Angeles", "NUL", "Etc/com1",
                     "Lpt9/Zone", "America/Los_angeles", "america/New_Zone", "UTC/Extra", "Etc", "etc/GMT+6"):
            self.assert_refused(wheel(dict(ZONES, **{name: compiled("UTC")})), "name", name)

    def test_a_wheel_that_holds_a_file_twice_writes_nothing(self):
        """Read by name, a file the wheel holds twice would be read as the last of them only."""
        out = io.BytesIO(wheel())
        with zipfile.ZipFile(out, "a") as archive, warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # zipfile warns of the name it is given twice
            archive.writestr("tzdata/zoneinfo/UTC", b"TZif2 another UTC")
        self.assert_refused(out.getvalue(), "twice", "UTC twice")

    def test_compiled_zones_other_than_the_ones_the_wheel_lists_write_nothing(self):
        for listed in (["America/Los_Angeles", "Etc/GMT+5"], [*ZONES, "Mars/Phobos"], []):
            self.assert_refused(wheel(listed=listed), "tzdata/zones", listed)

    def test_a_zone_zoneinfo_cannot_read_writes_nothing(self):
        """The second stops in its footer before the closing newline, which zoneinfo before 3.13.12 and 3.14.3 reads
        on forever (tools/build_zoneinfo.py ZoneBytes)."""
        for damaged in (b"TZif2 UTC", compiled("America/Los_Angeles")[:-10]):
            self.assert_refused(wheel(dict(ZONES, UTC=damaged)), "cannot read", damaged)

    def test_a_zone_tab_that_lists_other_zones_or_lines_of_none_writes_nothing(self):
        """The last line of the last three has no zone, no coordinates, or no coordinates zone.tab writes: skipped, its
        zone would leave the list without a word."""
        for zone_tab in (ZONE_TAB + b"CL\t-4534-07204\tAmerica/Coyhaique\n", b"# no zone\n",
                         ZONE_TAB + b"CL\t-4534-07204\n", ZONE_TAB + b"US\t\tAmerica/Los_Angeles\n",
                         ZONE_TAB + b"US\tunavailable\tAmerica/Los_Angeles\n"):
            self.assert_refused(wheel(zone_tab=zone_tab), "zone.tab", zone_tab)

    def test_an_answer_without_exactly_one_wheel_writes_nothing(self):
        for files in ([], [dict(packagetype="bdist_wheel", url=WHEEL_URL, yanked=True, digests={"sha256": "0"})]):
            with self.assertRaisesRegex(build_zoneinfo.RefreshError, "wheel"):
                self.refresh(pypi(wheel(), files))
        self.assert_nothing_written()

    def test_an_answer_that_is_not_pypis_writes_nothing(self):
        """The last ones list one wheel, with a version, a URL or a sha256 that PyPI does not write so: the URL not
        https, without a host, or with a port that is none."""
        listed = {"packagetype": "bdist_wheel", "url": WHEEL_URL, "digests": {"sha256": "0" * 64}, "yanked": False}
        answers = [b"<html>Service Unavailable</html>", b'{"info": {}}', b'["tzdata"]',
                   b'{"info": {"version": 1}, "urls": [{"url": 2}]}']
        answers += [json.dumps({"info": {"version": version}, "urls": [dict(listed, **fields)]}).encode()
                    for version, fields in ((1, {}), ("2099.1", {"url": None}), ("2099.1", {"url": "http://w.example"}),
                                            ("2099.1", {"url": "https:///tzdata.whl"}),
                                            ("2099.1", {"url": "https://files.example:99999/tzdata.whl"}),
                                            ("2099.1", {"url": "https://files.example:0/tzdata.whl"}),
                                            ("2099.1", {"digests": {"sha256": "0" * 63}}))]
        for answer in answers:
            with self.assertRaisesRegex(build_zoneinfo.RefreshError, "not an answer of PyPI"):
                self.refresh(pypi(wheel(), answer=answer))
            self.assert_nothing_written(answer)

    def test_a_wheel_that_is_not_one_writes_nothing(self):
        """Not a zip, one without the version file, one compressed in a way zipfile cannot read, two whose version is
        no IANA release's (the last no value at all: nothing is evaluated), two whose bzip2 or LZMA data is damaged
        (each on its own: a Python can be built without either)."""
        others = {name: data for name, data in OTHER_FILES.items() if name != "tzdata/__init__.py"}
        for data, pattern in ((b"not a zip", "cannot be read as a tzdata wheel"),
                              (wheel(others=others), "cannot be read as a tzdata wheel"),
                              (compressed_as_zipfile_cannot_read(wheel()), "cannot be read as a tzdata wheel"),
                              (wheel(others=dict(OTHER_FILES, **{"tzdata/__init__.py": b"IANA_VERSION = None\n"})),
                               "no IANA release"),
                              (wheel(others=dict(OTHER_FILES, **{"tzdata/__init__.py": b"IANA_VERSION = {[]: 1}\n"})),
                               "no IANA release")):
            self.assert_refused(data, pattern, data[:20])
        for method in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            with self.subTest(method=method):
                try:
                    data = damaged(wheel(method=method))
                except RuntimeError as error:  # a Python built without bz2 or lzma: the other cases still run
                    self.skipTest(f"this Python cannot compress so: {error}")
                self.assert_refused(data, "cannot be read as a tzdata wheel", method)

    def test_a_swap_that_fails_or_is_stopped_leaves_the_folder_as_it_was(self):
        for error in (OSError("the disk is full"), KeyboardInterrupt()):
            with self.failing_rename(error), self.assertRaises(type(error)):
                self.refresh(pypi(wheel()))
            self.assert_nothing_written(error)

    def test_a_list_that_cannot_take_its_place_leaves_the_folder_and_the_list_as_they_were(self):
        for error in (OSError("the disk is full"), KeyboardInterrupt()):
            with mock.patch.object(build_zoneinfo.os, "replace", side_effect=error), self.assertRaises(type(error)):
                self.refresh(pypi(wheel()))
            self.assert_nothing_written(error)

    def test_a_stop_raised_once_the_list_is_in_place_leaves_the_new_pair(self):
        """Python raises a Ctrl+C that comes during a call once the call returns: the list is then in place, and putting
        the earlier zones back would pair them with the new list."""
        replace = os.replace

        def replace_then_stop(source, target):
            replace(source, target)
            raise KeyboardInterrupt

        with mock.patch.object(build_zoneinfo.os, "replace", replace_then_stop), self.assertRaises(KeyboardInterrupt):
            self.refresh(pypi(wheel()))
        self.assertEqual(self.written(), ZONES)
        with open(self.timezones, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["tzdata"], "2099a")
        self.assertEqual(sorted(os.listdir(self.folder)), ["timezones.json", "zoneinfo"], "no scratch folder left")

    def test_a_folder_reached_by_a_link_is_put_back_as_the_link(self):
        """A link relative to the folder it is in points nowhere once it is moved into the run's folder."""
        os.rename(self.out, os.path.join(self.folder, "zoneinfo-2099"))
        try:
            os.symlink("zoneinfo-2099", self.out, target_is_directory=True)
        except OSError as error:  # Windows, for an account without the right to make links
            self.skipTest(f"no link can be made here: {error}")
        with mock.patch.object(build_zoneinfo.os, "replace", side_effect=OSError("the disk is full")), \
                self.assertRaises(OSError):
            self.refresh(pypi(wheel()))
        self.assertEqual(os.readlink(self.out), "zoneinfo-2099")
        self.assertEqual(self.written(), EARLIER)
        self.assertEqual(sorted(os.listdir(self.folder)), ["timezones.json", "zoneinfo", "zoneinfo-2099"])

    def assert_kept_where_the_note_says(self, error):
        kept = [name for name in os.listdir(self.folder) if name.startswith(".zoneinfo-")]
        self.assertFalse(os.path.exists(self.out))
        self.assertEqual(len(kept), 1, os.listdir(self.folder))
        old = os.path.join(self.folder, kept[0], "old")
        self.assertEqual(self.written(old), EARLIER)
        self.assertIn(f"kept as {old}", "\n".join(error.__notes__))
        with open(self.timezones, encoding="utf-8") as f:
            self.assertEqual(f.read(), EARLIER_LIST)

    def test_files_that_cannot_be_put_back_stay_beside_the_folder_where_the_error_says(self):
        with self.failing_rename(OSError("the disk is full"), OSError("the disk is still full")), \
                self.assertRaisesRegex(OSError, "disk is full") as caught:
            self.refresh(pypi(wheel()))
        self.assert_kept_where_the_note_says(caught.exception)

    def test_a_stop_while_they_are_put_back_leaves_them_where_the_error_says(self):
        with self.failing_rename(OSError("the disk is full"), Stop()), \
                self.assertRaisesRegex(OSError, "disk is full") as caught:
            self.refresh(pypi(wheel()))
        self.assert_kept_where_the_note_says(caught.exception)

    def test_a_first_refresh_that_cannot_be_undone_says_so_naming_no_earlier_files(self):
        shutil.rmtree(self.out)
        replace = os.replace

        def rename(source, target):
            if source == self.out:  # the new zones leaving the folder's place
                raise OSError("the folder is in use")
            replace(source, target)

        with mock.patch.object(build_zoneinfo.os, "rename", rename), \
                mock.patch.object(build_zoneinfo.os, "replace", side_effect=OSError("the disk is full")), \
                self.assertRaisesRegex(OSError, "disk is full") as caught:
            self.refresh(pypi(wheel()))
        note = "\n".join(caught.exception.__notes__)
        self.assertIn(f"{self.out} could not be put back as it was", note)
        self.assertNotIn("kept as", note)

    def test_a_stop_once_the_folder_is_back_leaves_it_as_it_was_and_says_nothing_failed(self):
        """Python raises a Ctrl+C that comes during the rename that puts the folder back once that rename is done."""
        rename = os.rename

        def rename_then_stop(source, target):
            rename(source, target)
            if target == self.out and os.path.basename(source) == "old":
                raise Stop

        with mock.patch.object(build_zoneinfo.os, "rename", rename_then_stop), \
                mock.patch.object(build_zoneinfo.os, "replace", side_effect=OSError("the disk is full")), \
                self.assertRaisesRegex(OSError, "disk is full") as caught:
            self.refresh(pypi(wheel()))
        self.assertEqual(getattr(caught.exception, "__notes__", []), [])
        self.assert_nothing_written()

    def test_a_run_folder_that_cannot_be_removed_is_named_on_the_error_it_came_after(self):
        rmtree = shutil.rmtree
        with mock.patch.object(build_zoneinfo.shutil, "rmtree", side_effect=OSError("the folder is in use")), \
                mock.patch.object(build_zoneinfo.os, "replace", side_effect=OSError("the disk is full")), \
                self.assertRaisesRegex(OSError, "disk is full") as caught:
            self.refresh(pypi(wheel()))
        kept = [name for name in os.listdir(self.folder) if name.startswith(".zoneinfo-")]
        self.assertEqual(len(kept), 1, os.listdir(self.folder))
        self.assertIn(f"{os.path.join(self.folder, kept[0])} could not be removed",
                      "\n".join(caught.exception.__notes__))
        rmtree(os.path.join(self.folder, kept[0]))
        self.assert_nothing_written()

    def test_a_lookup_that_fails_removes_nothing_and_says_where_the_earlier_files_are(self):
        """os.path.exists answers no for a path it cannot look up (a permission, a disk's error): the list would seem in
        place, and the earlier files would go with the run's folder."""
        def refused(look):
            def lookup(path, *args, **kwargs):
                if os.path.basename(path) == "list":
                    raise PermissionError(13, "Permission denied", path)
                return look(path, *args, **kwargs)
            return lookup

        with mock.patch.object(build_zoneinfo.os, "replace", side_effect=OSError("the disk is full")), \
                mock.patch.object(os, "lstat", refused(os.lstat)), mock.patch.object(os, "stat", refused(os.stat)), \
                self.assertRaisesRegex(OSError, "disk is full") as caught:
            self.refresh(pypi(wheel()))
        kept = [name for name in os.listdir(self.folder) if name.startswith(".zoneinfo-")]
        self.assertEqual(len(kept), 1, os.listdir(self.folder))
        old = os.path.join(self.folder, kept[0], "old")
        self.assertEqual(self.written(old), EARLIER)
        self.assertIn(f"kept as {old}", "\n".join(caught.exception.__notes__))


if __name__ == "__main__":
    unittest.main()
