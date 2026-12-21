"""Whether a folder is on a network file system: network_share(folder) gives the share (on macOS and Linux the type of
the mount it is on, such as smbfs or nfs4; on Windows the server's share, \\\\server\\share, or the network drive), or
None on a disk of this computer and wherever this computer cannot tell.

doctor warns when AgentCake's data folder is on one (doctor_machine.share_check): cake.db is in SQLite's write-ahead
log mode, which does not work over a network file system (sqlite.org/wal.html: all processes using a database must be
on the same host computer). AgentCake starts there all the same, as SQLite and Prometheus only say so in their
documents.
- Windows: a UNC path (\\\\server\\share\\..., and after the device prefix \\\\?\\UNC\\ or \\\\.\\UNC\\) is on a share,
  \\\\server\\share; a drive (C:, \\\\?\\C:) is one when GetDriveTypeW calls it a network drive (DRIVE_REMOTE: a mapped
  drive), and so is another device path's volume (\\\\?\\Volume{...}, a disk of this computer as a rule) only then. The
  folder is asked as it is and else as os.path.realpath gives it, which writes a mapped drive's path as the share's.
- Linux: of the mounts in /proc/self/mountinfo (mountinfo_mounts) whose mount point holds the folder, those with the
  folder's device (device(): os.stat's, as major:minor), where any has it: a mount on top hides the mounts under it,
  which mountinfo still lists, and btrfs gives its files a device of their own. Of these the longest mount point, the
  last of equals (the one mounted on top).
- macOS (and any system without /proc/self/mountinfo): the longest mount point that holds the folder, the last of
  equals, in the list `mount` prints (listed_mounts), where a line's mount point is the path after the first " on /": a
  volume's name, and so its mount point, can hold " on ". That list names no devices, so no device is read.
A mount counts as a share when data/doctor.json network_filesystems lists its type.
"""
import ctypes
import ntpath
import os
import re
import subprocess

from agentcake import paths
from agentcake.datafiles import load

DRIVE_REMOTE = 4  # protocol: GetDriveTypeW's answer for a network drive (winbase.h)
MOUNTINFO = "/proc/self/mountinfo"
MOUNT_COMMAND = ["/sbin/mount"]
LINE_FEED = "\n"  # protocol: what ends a line of both lists, and nothing else does: a name can hold a form feed
# mount's line: "<from> on <mount point> (<type>, <options>)"
LISTED = re.compile(r".*? on (?P<point>/.*) \((?P<kind>[^,)]+)[,)]")
ESCAPED = re.compile(r"\\([0-7]{3})")  # mountinfo writes a space in a path as \040
OCTAL = 8  # protocol: mountinfo's escapes are a backslash and a byte's three octal digits (proc(5))
DEVICE_FIELD = 2  # protocol: the third field of a mountinfo line is the device, major:minor (proc(5))
MOUNT_POINT_FIELD = 4  # protocol: the fifth field of a mountinfo line is the mount point (proc(5))
UNC = ntpath.sep * 2  # protocol: a UNC path starts with two backslashes
# a share, \\server\share, also after the device prefix \\?\UNC\ or \\.\UNC\
SHARE = re.compile(r"(?:\\\\[?.]\\unc\\|\\\\(?![?.]\\))(?P<share>[^\\]+\\[^\\]+)", re.IGNORECASE)
# a drive (C:, \\?\C:, \\.\C:), or another device path's volume, such as \\?\Volume{...}
ROOT = re.compile(r"(?:\\\\[?.]\\)?(?P<letter>[a-z]:)(?:\\|$)|(?P<device>\\\\[?.]\\[^\\]+)", re.IGNORECASE)


def network_share(folder):
    if paths.windows():
        return windows_share(folder)
    path, listed = os.path.realpath(folder), mounts()
    found = holding(path, listed, device(path) if any(mount[-1] for mount in listed) else None)  # mountinfo's only
    return found[1] if found and found[1] in load("data/doctor.json")["network_filesystems"] else None


def holding(path, listed, dev):
    """The (mount point, type, device) of listed that path is on: of the mounts whose mount point holds it, those with
    its device dev where any has it, and of these the longest mount point, the last of equals; None where none holds
    it."""
    holds = [mount for mount in listed if path == mount[0] or path.startswith(mount[0].rstrip("/") + "/")]
    found = None
    for mount in [mount for mount in holds if dev is not None and mount[-1] == dev] or holds:  # the device: last
        if not found or len(mount[0]) >= len(found[0]):
            found = mount
    return found


def device(path):
    """The device of path's file system as mountinfo writes it (major:minor), from os.stat of path, or where path is
    not there (yet) of the nearest folder it is in that is; None where it cannot be read: on a share that stopped
    answering (ESTALE, ENOTCONN) or that this account may not read, the folder above the mount point is on another
    file system, whose device would leave the share out."""
    while True:
        try:
            number = os.stat(path).st_dev
            return f"{os.major(number)}:{os.minor(number)}"
        except (FileNotFoundError, NotADirectoryError):
            if os.path.dirname(path) == path:
                return None
            path = os.path.dirname(path)
        except OSError:
            return None


def windows_share(folder):
    return path_share(folder) or path_share(os.path.realpath(folder))


def path_share(path):
    """The share or network drive the Windows path path is on; None on a disk of this computer and where Windows
    cannot tell."""
    path = path.replace(ntpath.altsep, ntpath.sep)
    share = SHARE.match(path)
    if share:
        return UNC + share.group("share")
    root = ROOT.match(path)
    named = root and (root.group("letter") or root.group("device"))
    return named if named and drive_type(named + ntpath.sep) == DRIVE_REMOTE else None


def drive_type(root):
    """GetDriveTypeW's answer for root, such as C:\\ (0 where Windows cannot be asked)."""
    try:
        return ctypes.windll.kernel32.GetDriveTypeW(root)
    except (AttributeError, OSError):
        return 0


def mounts():
    """(mount point, type, device or None) of each mount of this computer, in the order the system lists them; []
    where it cannot."""
    try:
        if os.path.exists(MOUNTINFO):
            with open(MOUNTINFO, "rb") as f:
                return mountinfo_mounts(os.fsdecode(f.read()))  # as os.path gives a path, whatever bytes it holds
        listed = subprocess.run(MOUNT_COMMAND, capture_output=True, timeout=load("data/doctor.json")["mount_timeout_s"],
                                check=False)
        return listed_mounts(os.fsdecode(listed.stdout))
    except (OSError, subprocess.SubprocessError):
        return []


def mountinfo_mounts(text):
    """The mounts of /proc/self/mountinfo's text: each line's fifth field, with its octal escapes undone, the first
    after the " - " that ends the optional fields, and the third."""
    found = []
    for line in text.split(LINE_FEED):
        before, _, after = line.partition(" - ")
        fields, kind = before.split(" "), after.split(" ")[0]
        if len(fields) > MOUNT_POINT_FIELD and kind:
            point = ESCAPED.sub(lambda escape: chr(int(escape.group(1), OCTAL)), fields[MOUNT_POINT_FIELD])
            found.append((point, kind, fields[DEVICE_FIELD]))
    return found


def listed_mounts(text):
    """The mounts of the list `mount` prints on macOS and the BSDs, which names no device."""
    return [(listed.group("point"), listed.group("kind"), None)
            for listed in map(LISTED.match, text.split(LINE_FEED)) if listed]
