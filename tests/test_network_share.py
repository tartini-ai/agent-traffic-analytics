"""agentcake/network_share.py: whether a folder is on a network file system, and doctor's line when the data folder is.

    python3 -I -m unittest discover -s tests -p test_network_share.py -v      (from the AgentCake folder)

cake.db is in SQLite's write-ahead log mode, which does not work over a network file system, so doctor warns when the
data folder is on one (an SMB share, NFS and the like) and says to keep it on a disk of this computer; on a local disk
there is no line. Linux's mounts come from /proc/self/mountinfo, macOS's from `mount`, each read here from a sample of
its own. On Linux a mount on top of a folder hides the mounts under it, which mountinfo still lists: the folder's device
(os.stat's, stood in for here) says which mount holds it; a share that stopped answering has none, and the longest
mount point decides, not the folder above it. On macOS a volume's name, and so its mount point, can hold
" on ", and `mount` names no devices, so the folder's is not read (Windows' os, where these tests run too, has no
major). On Windows a UNC path is a share, written after the device prefix \\\\?\\UNC\\ or \\\\.\\UNC\\ too, and so is
a drive that Windows calls a network drive (GetDriveTypeW, stood in for here); another device path, such as a volume
of this computer (\\\\?\\Volume{...}), only where Windows calls it one. This computer's own temporary folder is on a
local disk.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from agentcake import config, doctor_machine, network_share, paths, wording  # noqa: E402
from agentcake.doctor_lines import WARN  # noqa: E402

MOUNTINFO = """\
22 1 8:1 / / rw,relatime shared:1 - ext4 /dev/sda1 rw
30 22 0:26 / /home rw,relatime shared:9 - ext4 /dev/sda2 rw
41 22 0:40 / /mnt/share rw,relatime shared:20 - cifs //fileserver/share rw,vers=3.1.1
42 22 0:41 / /mnt/My\\040Projects rw,relatime - nfs4 fileserver:/projects rw,vers=4.2
43 30 0:42 / /home/ana/remote rw,nosuid - fuse.sshfs ana@fileserver:/ rw,user_id=1000
44 41 0:43 / /mnt/share/local rw - ext4 /dev/sdb1 rw
45 22 0:44 / /mnt/c rw,noatime - 9p drvfs rw,aname=drvfs;path=C:\\
"""
MOUNT_LIST = """\
/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)
/dev/disk3s5 on /System/Volumes/Data (apfs, local, journaled, nobrowse, protect)
//ana@fileserver/share on /Volumes/share (smbfs, nodev, nosuid, mounted by ana)
fileserver:/projects on /Volumes/My Projects (nfs, asynchronous)
/dev/disk5s1 on /Volumes/share/backup (apfs, local, nodev, nosuid, journaled)
"""


class Linux(unittest.TestCase):
    def kind(self, folder, listed=MOUNTINFO, device=None):
        """network_share(folder) with the mounts of mountinfo's text listed, the folder's device (major:minor) device:
        None where it cannot be read."""
        with mock.patch.object(paths, "windows", lambda: False), \
                mock.patch.object(network_share, "mounts", lambda: network_share.mountinfo_mounts(listed)), \
                mock.patch.object(network_share, "device", lambda path: device), \
                mock.patch.object(os.path, "realpath", lambda path: path):
            return network_share.network_share(folder)

    def test_the_mount_a_folder_is_on_decides(self):
        for folder, share in (("/home/ana/.cake", None), ("/mnt/share/cake", "cifs"), ("/mnt/My Projects/x", "nfs4"),
                              ("/home/ana/remote/.cake", "fuse.sshfs"), ("/mnt/share/local/.cake", None),
                              ("/mnt/shared/.cake", None), ("/mnt/c/Users/ana/.cake", "9p"), ("/mnt/share", "cifs")):
            with self.subTest(folder):
                self.assertEqual(self.kind(folder), share)

    def test_a_mount_on_top_hides_the_mounts_under_it(self):
        """NFS mounted over /mnt/share hides the ext4 mount at /mnt/share/local, which mountinfo still lists: the
        folder's device picks the NFS mount. A device no mount that holds the folder has (btrfs gives its files one of
        their own) leaves the longest mount point."""
        on_top = MOUNTINFO + "46 41 0:45 / /mnt/share rw,relatime - nfs4 fileserver:/share rw,vers=4.2\n"
        self.assertEqual(self.kind("/mnt/share/local/.cake", on_top, device="0:45"), "nfs4")
        self.assertIsNone(self.kind("/mnt/share/local/.cake", on_top, device="0:99"))
        self.assertIsNone(self.kind("/mnt/share/local/.cake", on_top))


class TheFoldersDevice(unittest.TestCase):
    """device(folder) reads os.stat's device of the folder, and of the nearest folder it is in where it is not there
    (yet). A folder that is there but cannot be read gives none: on a share that stopped answering, or that this
    account may not read, the folder above its mount point is on another file system, whose device would leave the
    share out. With none, the longest mount point decides, as it did before devices were read."""

    FOLDER, MOUNT_POINT = "/mnt/My Projects/cake", "/mnt/My Projects"  # MOUNTINFO's NFS share, 0:41
    BROKEN = (OSError("Stale file handle (ESTALE): the NFS server no longer has the folder"),
              OSError("Transport endpoint is not connected (ENOTCONN): the FUSE mount's process ended"),
              PermissionError("Permission denied (EACCES): an sshfs mount without allow_other, read by root"))

    def read(self, call, failing, devices=None):
        """call() on Linux with MOUNTINFO's mounts, where os.stat raises failing[path] for each path in failing and
        gives devices[path] (major * 256 + minor) else, 8:1 (MOUNTINFO's /) where devices has none."""
        def stat(path):
            if path in failing:
                raise failing[path]
            return mock.Mock(st_dev=(devices or {}).get(path, 8 * 256 + 1))
        with mock.patch.object(paths, "windows", lambda: False), \
                mock.patch.object(network_share, "mounts", lambda: network_share.mountinfo_mounts(MOUNTINFO)), \
                mock.patch.object(os.path, "realpath", lambda path: path), \
                mock.patch.object(os, "stat", stat), \
                mock.patch.object(os, "major", lambda number: number // 256, create=True), \
                mock.patch.object(os, "minor", lambda number: number % 256, create=True):
            return call()

    def test_a_share_that_cannot_be_read_is_found_by_its_mount_point(self):
        for error in self.BROKEN:
            with self.subTest(error):
                failing = dict.fromkeys((self.FOLDER, self.MOUNT_POINT), error)
                self.assertIsNone(self.read(lambda: network_share.device(self.FOLDER), failing))
                self.assertEqual(self.read(lambda: network_share.network_share(self.FOLDER), failing), "nfs4")

    def test_a_folder_not_there_yet_is_read_from_the_nearest_folder_it_is_in(self):
        on_share = {self.MOUNT_POINT: 41}
        for error in (FileNotFoundError("No such file or directory"), NotADirectoryError("Not a directory")):
            with self.subTest(error):
                failing = {self.FOLDER: error}
                self.assertEqual(self.read(lambda: network_share.device(self.FOLDER), failing, on_share), "0:41")
                self.assertEqual(self.read(lambda: network_share.network_share(self.FOLDER), failing, on_share), "nfs4")
        not_there = {"/srv/cake": FileNotFoundError("No such file or directory")}
        self.assertEqual(self.read(lambda: network_share.device("/srv/cake"), not_there), "8:1")

    @unittest.skipIf(os.name == "nt", "Windows has no mount list, and no such names")
    def test_a_mount_points_name_may_be_any_bytes_but_a_line_feed(self):
        """Linux names files in bytes: a name from an old system can be in Latin-1, and hold a form feed or a carriage
        return, which end no line. os.path gives such a folder's path as os.fsdecode does."""
        for name in (b"/mnt/Caf\xe9", b"/mnt/Caf\xc3\xa9", b"/mnt/a\x0cb", b"/mnt/a\rb", b"/mnt/a\xc2\x85b"):
            line = b"41 22 0:40 / " + name + b" rw,relatime shared:20 - cifs //fileserver/share rw\n"
            with self.subTest(name), tempfile.NamedTemporaryFile() as listed:
                listed.write(MOUNTINFO.splitlines(keepends=True)[0].encode() + line)
                listed.flush()
                with mock.patch.object(network_share, "MOUNTINFO", listed.name), \
                        mock.patch.object(network_share, "device", lambda path: None), \
                        mock.patch.object(os.path, "realpath", lambda path: path):
                    self.assertEqual(network_share.network_share(os.fsdecode(name + b"/.cake")), "cifs")


class MacOS(unittest.TestCase):
    def test_the_mount_list_decides(self):
        listed = network_share.listed_mounts(MOUNT_LIST)
        for folder, share in (("/Users/ana/.cake", None), ("/Volumes/share/.cake", "smbfs"),
                              ("/Volumes/My Projects/.cake", "nfs"), ("/Volumes/share/backup/.cake", None)):
            with self.subTest(folder), mock.patch.object(paths, "windows", lambda: False), \
                    mock.patch.object(network_share, "mounts", lambda: listed), \
                    mock.patch.object(os.path, "realpath", lambda path: path):
                self.assertEqual(network_share.network_share(folder), share)

    def test_no_device_is_read_as_the_mount_list_names_none(self):
        read = []
        with mock.patch.object(paths, "windows", lambda: False), \
                mock.patch.object(network_share, "mounts", lambda: network_share.listed_mounts(MOUNT_LIST)), \
                mock.patch.object(network_share, "device", read.append), \
                mock.patch.object(os.path, "realpath", lambda path: path):
            self.assertEqual(network_share.network_share("/Volumes/share/.cake"), "smbfs")
        self.assertEqual(read, [])

    def test_a_name_with_on_in_it(self):
        """The mount point is the path after the first " on /": a volume's name can hold " on ", and so can an NFS
        export's path before it."""
        listed = network_share.listed_mounts(
            "//ana@fileserver/Work%20on%20Site on /Volumes/Work on Site (smbfs, nodev, nosuid, mounted by ana)\n"
            "fileserver:/exports/Notes on Site on /Volumes/Notes (nfs, asynchronous)\n")
        self.assertEqual([mount[:2] for mount in listed], [("/Volumes/Work on Site", "smbfs"), ("/Volumes/Notes", "nfs")])


class Windows(unittest.TestCase):
    def share(self, folder, remote=()):
        types = {root: network_share.DRIVE_REMOTE for root in remote}
        with mock.patch.object(paths, "windows", lambda: True), \
                mock.patch.object(network_share, "drive_type", lambda root: types.get(root, 3)):
            return network_share.network_share(folder)

    def test_a_unc_path_and_a_network_drive_are_shares(self):
        self.assertEqual(self.share("\\\\fileserver\\share\\ana\\.cake"), "\\\\fileserver\\share")
        self.assertEqual(self.share("Z:\\ana\\.cake", remote=("Z:\\",)), "Z:")
        self.assertEqual(self.share("\\\\?\\Z:\\ana\\.cake", remote=("Z:\\",)), "Z:")

    def test_a_local_drive_is_none(self):
        self.assertIsNone(self.share("C:\\Users\\ana\\.cake"))
        self.assertIsNone(self.share("\\\\?\\C:\\Users\\ana\\.cake"))

    def test_a_device_path_is_a_share_through_unc_and_a_volume_where_windows_calls_it_one(self):
        for unc in ("\\\\?\\UNC\\fileserver\\share\\ana\\.cake", "\\\\.\\unc\\fileserver\\share\\ana\\.cake"):
            with self.subTest(unc):
                self.assertEqual(self.share(unc), "\\\\fileserver\\share")
        volume = "\\\\?\\Volume{0f9a2f4e-6c1b-4d2a-9b3e-5a7c8d9e0f12}"
        self.assertIsNone(self.share(volume + "\\Users\\ana\\.cake"))
        self.assertEqual(self.share(volume + "\\Users\\ana\\.cake", remote=(volume + "\\",)), volume)


class ThisComputer(unittest.TestCase):
    def test_its_temporary_folder_is_on_a_local_disk(self):
        self.assertIsNone(network_share.network_share(tempfile.gettempdir()))


class DoctorLine(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patched = mock.patch.dict(os.environ, {"CAKE_HOME": self.home})
        patched.start()
        self.addCleanup(patched.stop)

    def lines(self, share):
        with mock.patch.object(doctor_machine, "network_share", lambda folder: share):
            return {name: (ok, info) for name, ok, info in doctor_machine.machine_checks(config.load_cfg())}

    def test_on_a_network_share_it_warns_and_says_why(self):
        ok, info = self.lines("smbfs")[wording.text("doctor_share")]
        self.assertEqual(ok, WARN)
        self.assertEqual(info, wording.text("doctor_share_network", folder=paths.tilde(paths.home()), share="smbfs"))
        self.assertIn("write-ahead log", info)

    def test_on_a_local_disk_there_is_no_line(self):
        self.assertNotIn(wording.text("doctor_share"), self.lines(None))


if __name__ == "__main__":
    unittest.main()
