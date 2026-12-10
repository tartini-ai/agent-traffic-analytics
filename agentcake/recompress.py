"""Night work on the replay chunks: recompress old sessions, and give back the disk of dropped chunks.

run(now_ms) recompresses up to recompress_sessions_per_run sessions, oldest first: those whose newest chunk is
recompress_after_days old and that have chunks not yet archived and no open window, and, on a Python that reads zstd,
every session with a zstd chunk (an AgentCake before 0.6.5 wrote it), archived or not, after the stylesheets kept with
zstd (styles.older(), each rewritten in a transaction of its own, so that an upload waits for one at most). Once those
are rewritten, any Python reads the data folder, and a judgement that failed on such data is tried again (judging: the
session's own, a session's that uses the stylesheet, and that of the tab's later session, whose judge reads this one's
signals). A session with a chunk this Python cannot read (zstd, on a Python without compression.zstd) is passed over, so
the others go on. One the night fails to read or rewrite (a chunk cut short, the disk full), and a stylesheet likewise,
stays as it was, its error in cake.log (when that can be written: a full disk takes it too, and the night goes on all
the same), and the night goes on with the others; the caller keeps what failed and when
(maintenance.Upkeep), and the night passes over it until the next night: tried first in every run, more failures than
one run takes would keep the night from the rest for good. Nothing of a swap that failed is committed. Each stream of a
session becomes one chunk at the codec's archive level (lzma-6, zlib-9). A whole session compresses much better than its
10-second pieces (measured on a server's recorded sessions: lzma-6 is 38-43% smaller than the same events in 10-second
lzma-0 chunks). The lines are copied as stored, style references and page views included, so a read gives back exactly
the same events. The slow compression runs without store.LOCK; the lock is taken only to append the new chunk and swap
the rows, and a session that changed meanwhile, or got a window open (a late batch of its tab: its events of the same
millisecond as sealed ones would then be read in another order), is left for the next night. Changed means its chunks
rows differ in any of id, file, place, length or time written: ids alone do not tell, as SQLite gives a new row the
highest id again once that row is deleted, so a visit deleted and uploaded again by its tab meanwhile could get the
planned ids back.

reclaim(con, now_ms) gives the space of dropped or replaced chunks back: a file no chunk points into is deleted; a file
at least compact_min_dead_share dead has its live chunks copied, unchanged, into the current hour's file and is deleted;
then styles.gc_styles() drops stylesheets no chunk refers to. A chunk the file does not hold whole (the power failed
before the file had all of it) stays, and the file with it, its error in cake.log (when that can be written, as
above): failing on it, every round would copy the others again and stop before judging (maintenance.py); the file's
dead bytes are zeroed as those of any file kept are. The current hour's file is never touched. A folder that cannot be
listed counts as left, as a file Windows keeps does, and a deletion gets its error (unlisted) to raise once it
has done the rest: a file in it may hold a copy of the deleted visit's chunks. The dead bytes a file keeps (it is mostly
live, or this hour's) are zeroed afterwards by chunk_erase.erase(), which space.reclaim() runs. The caller holds
store.LOCK and has committed; reclaim commits after moving each file's chunks, before deleting it. On Windows a file
that another process has open, such as the replay page reading it, cannot be deleted; holding the lock, reclaim does not
wait for it (files.removed_now): the file is counted as left, and is not counted as compacted or deleted, nor its bytes
as freed, until a later round deletes it. A deletion's reclaim (wait=True, delete.py) waits for it instead, as
files.remove does, and raises when it stays open: a deletion does not end while a file it should remove is there.
maintenance.py runs both at night, and space.reclaim_if_due() runs reclaim() at its next round, by day too, once chunks
were dropped (space freed, a retention, a deletion); both go through space.reclaim(), which keeps a reclaim due while a
file is left. chunk_files(root) lists the chunk files and their sizes.
"""
import os
import sys
import traceback
from collections import namedtuple

from agentcake import codecs, files, judging, replay_chunks, store, streams, styles
from agentcake.storage_config import SETTINGS, ms_from_days

# The chunks row fields an archive chunk is planned from; the SELECT lists these fields in this order.
_Chunk = namedtuple("_Chunk", "id t_start t_end n_events styles file byte_offset byte_length created_ms")
_SAME = ("id", "file", "byte_offset", "byte_length", "created_ms")  # what must not change from planning to the swap


def due_sessions(con, now_ms, cfg=SETTINGS, failed=None):
    """The sessions to recompress, oldest first, up to recompress_sessions_per_run (see the module docstring), but
    those the night failed on less than a day before (failed: run()'s)."""
    cut, readable, written = now_ms - ms_from_days(cfg["recompress_after_days"]), codecs.readable(), codecs.WRITTEN
    due = [sid for (sid,) in con.execute(
        f"""SELECT session_id FROM chunks WHERE session_id NOT IN (SELECT session_id FROM open_chunks)
           GROUP BY session_id HAVING SUM(codec NOT IN ({",".join("?" * len(readable))})) = 0
           AND ((MAX(created_ms) <= ? AND MIN(archived) = 0) OR SUM(codec NOT IN ({",".join("?" * len(written))})) > 0)
           ORDER BY MAX(created_ms)""", (*readable, cut, *written))]
    return [sid for sid in due if not _passed_over(failed, ("session", sid), now_ms)][
        :cfg["recompress_sessions_per_run"]]


def run(now_ms, cfg=SETTINGS, failed=None):
    """Rewrite the stylesheets an older AgentCake kept with zstd (styles.older), then recompress the sessions that are
    due; returns how many sessions were rewritten. failed: {("session" or "style", id): when the night failed on it},
    which the caller keeps from run to run (see the module docstring). Do not hold store.LOCK."""
    con = store.db()
    try:
        for digest in styles.older(con):
            if not _passed_over(failed, ("style", digest), now_ms):
                _logged(failed, ("style", digest), now_ms, _rewrite_style, con, digest, cfg)
        return sum(_logged(failed, ("session", sid), now_ms, recompress_session, con, sid, now_ms, cfg)
                   for sid in due_sessions(con, now_ms, cfg, failed))
    finally:
        con.close()


def _logged(failed, key, now_ms, work, *args):
    """work(*args), its failure written to cake.log and noted in failed (see the module docstring); its result, or 0
    when it failed."""
    try:
        done = work(*args)
    except Exception:  # what the night cannot rewrite must not stop it before the rest, every night
        if failed is not None:
            failed[key] = now_ms
        _log(traceback.print_exc)
        return 0
    if failed is not None:
        failed.pop(key, None)
    return done


def _log(write, *args, **kwargs):
    """write(*args, **kwargs) to cake.log (stderr under `agentcake start`); one that fails (the disk full) is passed
    over, so the night and reclaim go on with the rest (see the module docstring)."""
    try:
        write(*args, **kwargs)
    except OSError:
        pass


def _passed_over(failed, key, now_ms):
    """Whether the night failed on it less than a day before: it waits for the next night (see the module docstring)."""
    return failed is not None and key in failed and now_ms - failed[key] < ms_from_days(1)


def _rewrite_style(con, digest, cfg):
    """styles.rewrite() of one stylesheet, in a transaction of its own under store.LOCK, then
    judging.judge_again_styles() for the sessions that use it; 1 when it was rewritten, else 0."""
    with store.LOCK:
        try:
            done = styles.rewrite(con, digest, cfg)
            if done:
                judging.judge_again_styles(con, [digest])
            con.commit()
        except BaseException:
            con.rollback()  # nothing of it may be committed with the next stylesheet's
            raise
    return int(done)


def recompress_session(con, session_id, now_ms, cfg=SETTINGS):
    """Rewrite each stream of one session as a single archive chunk; returns 1 when done, 0 when it changed or got a
    window open meanwhile. A session that had a chunk in a codec AgentCake no longer writes may be judged again, and so
    may the tab's later sessions, whose judge reads its signals (judging.judge_again): a judge on a Python without
    compression.zstd could not read it."""
    codec = codecs.writer_codec(cfg)
    level = codecs.level_for(codec, "archive", cfg)
    written = codecs.WRITTEN
    older = con.execute(f"SELECT 1 FROM chunks WHERE session_id=? AND codec NOT IN ({','.join('?' * len(written))}) "
                        "LIMIT 1", (session_id, *written)).fetchone() is not None
    plans = [_plan(con, session_id, stream, codec, level, cfg) for (stream,) in con.execute(
        "SELECT DISTINCT stream FROM chunks WHERE session_id=? ORDER BY stream", (session_id,)).fetchall()]
    with store.LOCK:
        try:
            if _window_open(con, session_id) or any(_chunk_rows(con, session_id, plan["meta"]["stream"]) != plan["rows"]
                                                    for plan in plans):
                return 0
            for plan in plans:
                ref = replay_chunks.append_chunk(plan["blob"], plan["raw"], now_ms, cfg)
                con.executemany("DELETE FROM chunks WHERE id=?", [(i,) for i in plan["ids"]])
                streams.record_chunk(con, plan["meta"], ref, codec, level, plan["styles"], 1, now_ms)
            if older:
                judging.judge_again(con, session_id)
            con.commit()
        except BaseException:
            con.rollback()  # a swap half done must not be committed with the next session's (run() goes on)
            raise
    return 1


def reclaim(con, now_ms, cfg=SETTINGS, wait=False, unlisted=None):
    """Delete or rewrite chunk files with dead space (at least compact_min_dead_share of the file); returns {deleted,
    compacted, freed_bytes, left, styles}: left counts the files Windows would not delete now, whose bytes are not
    freed yet (with wait, such a file raises instead, once files.remove has tried it again), and the folders that
    could not be listed, whose files may have dead bytes. unlisted: a list the errors of those folders are added to,
    for a deletion to raise once it has done the rest."""
    if con.in_transaction:
        raise RuntimeError("commit the dropped chunks before reclaim(): their files are deleted from committed state")
    live = {f: size for f, size in con.execute("SELECT file, SUM(byte_length) FROM chunks GROUP BY file")}
    current, root = replay_chunks.file_for(now_ms), replay_chunks.replay_dir(cfg)
    share = cfg["compact_min_dead_share"]
    result, missed = {"deleted": 0, "compacted": 0, "freed_bytes": 0, "left": 0}, []
    for rel, size in list(chunk_files(root, missed.append)):  # listed first: moving chunks adds to this hour's file
        if rel == current:
            continue
        dead = size - live.get(rel, 0)
        if rel in live:
            if not (dead > 0 and dead >= share * size):
                continue
            if not _move_chunks(con, rel, now_ms, cfg):
                continue  # one of its chunks could not be moved: the file stays for it (see the module docstring)
        if not _removed(os.path.join(root, rel), wait):
            result["left"] += 1  # no chunk points into it any more: the next round deletes it
            continue
        result["compacted" if rel in live else "deleted"] += 1
        result["freed_bytes"] += dead
    _remove_empty_folders(root)
    result["styles"] = styles.gc_styles(con)
    con.commit()
    result["left"] += len(missed)
    if unlisted is not None:
        unlisted += missed
    return result


def _plan(con, session_id, stream, codec, level, cfg):
    """The archive chunk of one stream, built without the lock: its bytes, the rows it replaces, its styles."""
    chunks = [_Chunk._make(row) for row in con.execute(
        f"SELECT {', '.join(_Chunk._fields)} FROM chunks WHERE session_id=? AND stream=?", (session_id, stream))]
    meta = {"session": session_id, "stream": stream, "t0": min(chunk.t_start for chunk in chunks),
            "t1": max(chunk.t_end for chunk in chunks), "n": sum(chunk.n_events for chunk in chunks)}
    read = [0]

    def lines():
        for ts, text, refs, page in streams.stored_lines(con, session_id, stream, cfg, with_page=True):
            read[0] += 1
            yield replay_chunks.encode_line(ts, text, refs, page)

    blob, raw = replay_chunks.build_chunk(meta, lines(), codec, level)
    if read[0] != meta["n"]:
        raise replay_chunks.ChunkError(f"{session_id}/{stream}: read {read[0]} events, its chunks say {meta['n']}")
    used = {digest for chunk in chunks if chunk.styles for digest in chunk.styles.split()}
    rows = sorted(tuple(getattr(chunk, field) for field in _SAME) for chunk in chunks)
    return {"meta": meta, "ids": [row[0] for row in rows], "rows": rows, "styles": used, "blob": blob, "raw": raw}


def _chunk_rows(con, session_id, stream):
    return con.execute(f"SELECT {', '.join(_SAME)} FROM chunks WHERE session_id=? AND stream=? ORDER BY id",
                       (session_id, stream)).fetchall()


def _window_open(con, session_id):
    return con.execute("SELECT 1 FROM open_chunks WHERE session_id=? LIMIT 1", (session_id,)).fetchone() is not None


def _move_chunks(con, rel, now_ms, cfg):
    """Copy a file's live chunks into the current hour's file and point their rows there (committed); returns whether
    every one moved. One the file does not hold whole stays where it is, its error in cake.log (see the docstring)."""
    moved = True
    for chunk_id, offset, length in con.execute("SELECT id, byte_offset, byte_length FROM chunks WHERE file=? "
                                                "ORDER BY byte_offset", (rel,)).fetchall():
        try:
            new_rel, new_offset = replay_chunks.copy_chunk(rel, offset, length, now_ms, cfg)
        except replay_chunks.ChunkError as error:  # read and checked before anything is appended: the others go on
            _log(print, f"replay chunk {chunk_id} stays in {rel}: {error}", file=sys.stderr)
            moved = False
            continue
        con.execute("UPDATE chunks SET file=?, byte_offset=? WHERE id=?", (new_rel, new_offset, chunk_id))
    con.commit()
    return moved


def chunk_files(root, unlisted=None):
    """(path relative to root with / separators, size) of every chunk file. unlisted(error) is called for a folder
    that cannot be listed (its files are left out); one that is not there has nothing in it."""
    def onerror(error):
        if unlisted is not None and not isinstance(error, FileNotFoundError):
            unlisted(error)

    for folder, _, names in os.walk(root, onerror=onerror):
        for name in sorted(names):
            if name.endswith(".bin"):
                path = os.path.join(folder, name)
                yield os.path.relpath(path, root).replace(os.sep, "/"), os.path.getsize(path)


def _removed(path, wait):
    """Whether the file is gone: files.remove (raising when Windows keeps it open) with wait, else files.removed_now."""
    if not wait:
        return files.removed_now(path)
    files.remove(path)
    return True


def _remove_empty_folders(root):
    for folder, dirs, names in os.walk(root, topdown=False):
        if folder != root and not dirs and not names:
            files.removed_now(folder, os.rmdir)  # one Windows keeps for now stays empty until a later round
