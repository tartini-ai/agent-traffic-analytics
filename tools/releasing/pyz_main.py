"""AgentCake as one file: python3 agentcake.pyz <command>. This is the zip's __main__.py.

AgentCake reads its own files (data, local pages) from the folder its package is in, and a zip is not a
folder. So the first run unpacks the package once into <CAKE_HOME>/pyz/<version>-<hash>/ (CAKE_HOME as
agentcake.paths.home() says, imported from the zip), and every run imports the package from there and runs it in
this process, as `python3 -m agentcake` does: agentcake/__main__.py checks the Python version, then runs the command.
sys.argv[0] stays this file's full path, by which agentcake.paths.launcher() tells people how to run AgentCake
again. A newer release unpacks next to an older one; a folder no release uses any more can be deleted.

Runs that start at the same moment may all unpack: each into a scratch folder of its own, renamed to the build's
folder at the end, so a run sees the whole package or none of it. The first rename wins, and the other runs use its
copy and remove their own. On Windows a folder holding a file that another process has open cannot be renamed, and a
virus scanner reads what was just unpacked: there a refused rename is tried again every BUSY_RETRY "every" seconds, the
last time when "for" seconds have passed, as agentcake/files.py does for AgentCake's own files, and a scratch copy that
cannot be removed yet is left behind rather than failing the run.

The commands in FROM_ZIP (--version, help) read only the package's own JSON files, which the package can read from
the zip (agentcake.datafiles.read): they run straight from the zip, unpack nothing and make no CAKE_HOME, so they also
work where CAKE_HOME cannot be written, such as a coding agent's sandbox.

tools/releasing/pyz.py copies this file into the zip with BUILD, UNPACK_FOLDER, FROM_ZIP and BUSY_RETRY filled in.
Any Python 3 must be able to read it, so that one too old for AgentCake reaches the sentence saying which Python it
needs.
"""
import os
import runpy
import shutil
import sys
import tempfile
import zipfile
from time import monotonic, sleep

BUILD = "@build@"  # <version>-<hash of the packaged files>: one folder per build
UNPACK_FOLDER = "@unpack_folder@"  # release.json "pyz" -> "unpack_folder", the folder under CAKE_HOME
FROM_ZIP = "@from_zip@"  # release.json "pyz" -> "from_zip", the commands run without unpacking
BUSY_RETRY = "@busy_retry@"  # release.json "pyz" -> "busy_retry_s": how long a rename Windows refuses is tried again
PACKAGE = "agentcake"
WINDOWS = os.name == "nt"


def unpacked(archive):
    """The folder holding this build's package, unpacked from archive by the first run that needed it."""
    from agentcake import paths  # from the zip: only home() and make_home() are used, which read no file of the package

    parent = os.path.join(paths.home(), UNPACK_FOLDER)
    target = os.path.join(parent, BUILD)
    if os.path.isdir(target):
        return target
    paths.make_home()  # the first run makes the data folder here, as AgentCake itself does (for its owner only)
    os.makedirs(parent, exist_ok=True)  # another first run may make it at the same moment
    scratch = tempfile.mkdtemp(prefix=BUILD + ".", dir=parent)
    try:
        with zipfile.ZipFile(archive) as zipped:
            zipped.extractall(scratch, [name for name in zipped.namelist() if name.startswith(PACKAGE + "/")])
        move_in(scratch, target)
    finally:
        if os.path.isdir(scratch):  # another run's copy came first, or unpacking failed
            shutil.rmtree(scratch, ignore_errors=WINDOWS)  # Windows: a virus scanner may still be reading it
    return target


def move_in(scratch, target):
    """Rename scratch to target; when another run's copy of the same build got there first, that copy stays."""
    give_up_at = monotonic() + BUSY_RETRY["for"]
    while True:
        try:
            os.rename(scratch, target)
            return
        except OSError as error:
            if os.path.isdir(target):  # a run that unpacked the same build at the same moment
                return
            left = give_up_at - monotonic()
            if not (WINDOWS and isinstance(error, PermissionError)) or left <= 0:
                raise
        sleep(min(BUSY_RETRY["every"], left))


def run():
    archive = os.path.abspath(sys.argv[0])
    sys.argv[0] = archive
    if len(sys.argv) == 2 and sys.argv[1] in FROM_ZIP:
        runpy.run_module(PACKAGE, run_name="__main__", alter_sys=False)  # imported from the zip, as Python ran it
        return
    folder = unpacked(archive)
    # From here on everything is imported from the unpacked copy, which has real files, not from the zip.
    sys.path[:] = [entry for entry in sys.path if os.path.abspath(entry) != archive]
    sys.path.insert(0, folder)
    for name in [name for name in sys.modules if name == PACKAGE or name.startswith(PACKAGE + ".")]:
        del sys.modules[name]
    runpy.run_module(PACKAGE, run_name="__main__", alter_sys=False)


if __name__ == "__main__":
    run()
