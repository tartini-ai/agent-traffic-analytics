"""Zeros over the dead bytes of the chunk files: what a dropped, replaced or moved chunk leaves in a file, and what a
write that was never committed left there.

A chunk file is only appended to (replay_chunks.py), so a chunk whose row goes keeps its bytes, and with them its
header, which names its session: the replay freeing space dropped (space.py), the 10-second chunks the night's
recompression replaced with one archive chunk (recompress.py), what a retention deleted (store.prune), the old place
of a chunk a compaction moved. recompress.reclaim() deletes a file nothing live is in and compacts a mostly dead one;
a file mostly live keeps its dead bytes, and a deletion of the visit later would not find them. So the schema's
triggers note the file of every chunks row deleted or moved (schema.sql: dead_bytes), whoever deletes it, and erase()
overwrites every byte of a noted file that no chunks row points into with zeros, then forgets the file. A database
made before those triggers notes every file a chunk is in, once, when it is set up: their dead bytes were never zeroed.

A write whose transaction is rolled back, or that cake stopped in the middle of (killed, or the machine off between the
append and the commit), leaves a chunk no row ever pointed to, and no trigger notes its file. So the files written are
noted too (note_round, note_written), from the hour of the last maintenance round that noted them (settings NOTED) on:
the first round after cake starts notes them all, this hour's included; a later round, once that hour is over, all but
the one now being written; a deletion all, this hour's included, so its erase leaves no such chunk behind. A round that
cannot list a folder leaves NOTED as it was, so the files in it are noted by the first round of a later hour that lists
them all; a deletion that cannot list one stops with that error once it has done the rest (delete.py). An upload and a
deletion read the time that names the file they append to once they hold store.LOCK, and the maintenance round appends
at its own time (sealing, the night's recompression and compaction): so no chunk is appended to the file of an hour a
round has already noted as finished.

space.reclaim() runs erase() after recompress.reclaim(): a maintenance round erases whole files, and starts no other
once it has read erase_bytes_per_round of dead bytes, so the last file it starts can take it past that by that
file's dead bytes; it leaves the rest noted for the next round (a reclaim stays due). The night's round runs
space.reclaim() once more after its recompression (maintenance.py): it may read that much twice. A deletion's round
(wait) erases every noted file and raises when one cannot be written, so the deletion is kept for a run again.
In another round a file that cannot be written stays noted and counts as left. A block that is already zeros, such as
a chunk a deletion wiped, is read and not written again; the file is still synced before it is forgotten, as the zeros
an earlier round wrote may be only in the system's cache when that round's sync failed.

A replay read takes its chunks' rows, then reads their bytes for as long as the page takes, and the rows can go
meanwhile (the night's recompression replaces them with one archive chunk; a deletion or freeing space drops them). So
the ranges such reads hold (replay_chunks.READERS) are left as they are, though no row points into them, and the file
stays noted: a later round zeroes them once the reads have ended. A held range that is already zeros (a deletion wiped
it) holds nothing back. A deletion waits for such reads as files.py waits for a file in use (data/files.json
busy_retry_s) and, when one still holds them, stops with HeldByRead (EBUSY) and is kept for a run again.

On a copy-on-write file system (APFS, Btrfs, ZFS) and on an SSD the zeros go to new blocks: the bytes are gone from
the file, and the disk's old blocks keep them until the system reuses them (PRIVACY.md).
"""
import errno
import os
from time import monotonic, sleep

from agentcake import files, replay_chunks, store
from agentcake.datafiles import load
from agentcake.recompress import chunk_files
from agentcake.storage_config import SETTINGS

NOTED = "chunks_noted_ms"  # settings: when a maintenance round last noted the files written (note_round)


class HeldByRead(OSError):
    """A deletion's erase waited for replay reads that hold dead bytes of a file, and one still holds them."""


def pending(con):
    """Whether a file has dead bytes not yet zeroed."""
    return con.execute("SELECT 1 FROM dead_bytes LIMIT 1").fetchone() is not None


def note_round(con, now_ms, first, cfg=SETTINGS):
    """A maintenance round's notes (the caller holds store.LOCK and has committed): with first, the first round since
    cake started, the files written since the last round that noted them, this hour's too; otherwise the same once the
    hour of that round is over, this hour's left out. A folder it cannot list leaves NOTED as it was: the files in it
    wait for a round that lists them all. Commits."""
    since = store.setting(con, NOTED)
    if not first and since is not None and replay_chunks.file_for(since) == replay_chunks.file_for(now_ms):
        return
    if not note_written(con, now_ms, cfg, this_hour=first):
        store.set_setting(con, NOTED, now_ms, now_ms)
    con.commit()


def note_written(con, now_ms, cfg=SETTINGS, this_hour=True):
    """Note every chunk file named after the hour of the last round that noted them or a later one (every file before
    any round has), this hour's only with this_hour; returns the errors of the folders it could not list, whose files
    are not noted. The caller commits."""
    since, current, unlisted = store.setting(con, NOTED), replay_chunks.file_for(now_ms), []
    oldest = "" if since is None else replay_chunks.file_for(since)
    for rel, _ in chunk_files(replay_chunks.replay_dir(cfg), unlisted.append):
        if rel >= oldest and (this_hour or rel != current):
            con.execute("INSERT OR IGNORE INTO dead_bytes(file) VALUES (?)", (rel,))
    return unlisted


def erase(con, cfg=SETTINGS, wait=False):
    """Zeros over the dead bytes of the noted files, in name order; returns {files, zeroed_bytes, left}: files counts
    those done and forgotten. Without wait, it starts no file once erase_bytes_per_round bytes were read (the last one
    it started may have taken it past that), and a file it cannot write or whose dead bytes a read holds stays noted
    (all count in left); with wait, every file, and a file it cannot write raises, as does one whose dead bytes a read
    still holds after the wait (HeldByRead). The caller holds store.LOCK (no chunk is appended meanwhile) and has
    committed."""
    root, limit, read = replay_chunks.replay_dir(cfg), cfg["erase_bytes_per_round"], 0
    result = {"files": 0, "zeroed_bytes": 0, "left": 0}
    for (rel,) in con.execute("SELECT file FROM dead_bytes ORDER BY file").fetchall():
        if not wait and read >= limit:
            result["left"] += 1
            continue
        try:
            looked, zeroed, held = _erase_file(con, rel, os.path.join(root, rel), cfg["read_block_bytes"], wait)
        except OSError:
            if wait:
                raise  # a deletion does not end while a file may still hold a copy of its chunks
            result["left"] += 1  # stays noted: the next round tries again
            continue
        read += looked
        result["zeroed_bytes"] += zeroed
        if held:  # stays noted: a round after the reads zeroes the rest
            result["left"] += 1
            continue
        result["files"] += 1
        con.execute("DELETE FROM dead_bytes WHERE file=?", (rel,))
        con.commit()
    return result


def _erase_file(con, rel, path, block, wait):
    """(bytes read, bytes zeroed, whether reads still hold dead bytes that are not zeros): _zero_dead() with the file's
    live rows and the ranges reads hold beyond them (replay_chunks.READERS), both read at once. With wait it tries
    again every busy_retry_s "every" seconds while reads hold such bytes, and raises HeldByRead once "for" seconds have
    passed, as files.py waits for a file in use."""
    looked = zeroed = 0
    retry = give_up_at = None
    while True:
        with replay_chunks.READERS.lock:  # a read takes its rows and holds their bytes under it too (streams.py)
            live = con.execute("SELECT byte_offset, byte_length FROM chunks WHERE file=? ORDER BY byte_offset",
                               (rel,)).fetchall()
            held = sorted(replay_chunks.READERS.held(path).difference(live))
        read, written, busy = _zero_dead(path, live, held, block)
        looked, zeroed = looked + read, zeroed + written
        if not (busy and wait):
            return looked, zeroed, busy
        if retry is None:
            retry = load("data/files.json")["busy_retry_s"]
            give_up_at = monotonic() + retry["for"]
        left = give_up_at - monotonic()
        if left <= 0:
            raise HeldByRead(errno.EBUSY, "a replay being read holds bytes of this file that are to be zeroed; delete "
                            "again once it is read", path)
        sleep(min(retry["every"], left))


def _zero_dead(path, live, held, block):
    """(bytes read, bytes zeroed, whether a held range has a byte that is not zero): every byte of the file outside the
    live and held (offset, length) ranges, each sorted by offset, becomes zero; a block already zero is not written.
    The file is synced to disk either way: zeros an earlier call wrote may be only in the system's cache (its sync
    failed). A file that is gone has nothing left."""
    try:
        f = open(path, "r+b")
    except FileNotFoundError:
        return 0, 0, False
    with files.naming(path), f:
        size = os.fstat(f.fileno()).st_size
        looked = zeroed = at = 0
        for offset, length in [*sorted([*live, *held]), (size, 0)]:
            end = min(offset, size)
            while at < end:
                f.seek(at)
                data = f.read(min(block, end - at))
                if not data:
                    break
                if data.count(0) != len(data):
                    f.seek(at)
                    f.write(bytes(len(data)))
                    zeroed += len(data)
                looked += len(data)
                at += len(data)
            at = max(at, min(offset + length, size))
        busy = any(_not_zeros(f, offset, length, block) for offset, length in held)
        f.flush()
        os.fsync(f.fileno())
    return looked, zeroed, busy


def _not_zeros(f, offset, length, block):
    """Whether the file's bytes in (offset, length) hold one that is not zero."""
    f.seek(offset)
    while length > 0:
        data = f.read(min(block, length))
        if not data:
            return False
        if data.count(0) != len(data):
            return True
        length -= len(data)
    return False
