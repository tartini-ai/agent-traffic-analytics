"""Windows' refusals, for the tests of agentcake/files.py and of the code that replaces, renames or deletes files.

Windows refuses to replace, rename or delete a file, or a folder with a file in it, while another process has the file
open: serve or the replay page reading it, a virus scanner reading what was just written. Python raises PermissionError
then (EACCES, from the sharing violation). in_use() is that error, and refused(times, then) stands in for os.replace,
os.rename, os.remove, os.rmdir or shutil.rmtree: it refuses its first `times` calls, then makes the real call.

tests/test_files.py, test_lists_build.py, test_recompress.py, test_space.py and test_release_pyz.py use it, on any
system, with the code's Windows branch switched on.
"""
import errno
import os


def in_use(path=None):
    """The PermissionError Windows raises for a file that another process has open."""
    return PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)


def refused(times, then):
    """then, but its first `times` calls raise in_use(); call.calls counts every call."""
    def call(*args, **kwargs):
        call.calls += 1
        if call.calls <= times:
            raise in_use(args[0] if args else None)
        return then(*args, **kwargs)

    call.calls = 0
    return call
