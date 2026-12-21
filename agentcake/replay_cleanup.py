"""The stored replays and environment records rewritten, once each, without what an AgentCake before 0.6.9 recorded in
them though PRIVACY.md says it never does (replay_mask.py says what), after the pages' addresses (url_cleanup.py).

The maintenance round runs it from the first start of this version on, by day too (maintenance.py): a session is read
once it has been quiet for mask_quiet_ms (data/storage.json), the one that ended first first, for mask_round_ms of a
round at most. A page that was open before the upgrade goes on with the old cake.js, so it goes on for mask_days days
after it began; a session that gets another upload ends later, and so it is read again. A database without a session
holds nothing an older version recorded: there it is done at once. When someone goes back to an older version and then
to this one again, that one's visits are read too, and the days begin again: the rounds note every mask_note_every_ms
that this version runs, so a visit from before its start and later than that after the last note is another's.

Of a session with something to mask, the chunks that hold it are built anew, without store.LOCK: the same events with
their times, order and page views, in a chunk of the same times. Each is read back. Then, in its turn (store.in_turn),
the new chunks are written to the end of the hour's file, synced, read back and compared, and their rows point to them,
in one transaction with what the web analytics tables copied of the records that change (web_props.cleaned) and how
far the cleanup got (KEY in the settings, and replays_read, which names the sessions read until they are deleted). So
whenever it stops, each row points to a whole chunk, the old or the new one, and the next round goes on from there. A
session that changed meanwhile is read again later, and counted once. The old chunks' bytes are zeroed in the next
round (chunk_erase.py). A stylesheet that has to change is kept as another one (styles.py), and the old one goes in
the night that finds no chunk referring to it (recompress.py). No backup changes.

A session that can't be read (a damaged chunk) stays as it is and is counted (`failed`); it is tried again once after
each start. One with a chunk in a codec this Python lacks waits for a Python that has it. A chunk whose file is gone
holds nothing, and the session's others are masked all the same. While the disk has less room than disk_min_free_mb,
nothing is done. What can't be written (a full disk, a busy database) ends the round, and the next one goes on there.

    Cleanup().step(now_ms, deadline=None) -> state    one round's part: sessions until deadline (time.monotonic())
    words()                                           what `agentcake doctor` says of it, or None
    masked_since(con)                                 None while a replay from before is unread, or if nothing was
                                                      masked; else when it began or, once ended, masked last
"""
import contextlib
import heapq
import io
import itertools
import operator
import os
import sqlite3
import sys
import time
from collections import namedtuple

from agentcake import (codecs, own_address, paths, replay_chunks, replay_mask, replay_rules, space, store, streams,
                       styles, url_cleanup, web_props)
from agentcake.config import load_cfg
from agentcake.storage_config import SETTINGS, ms_from_days, now_ms as clock_ms
from agentcake.wording import error_line, text

KEY = "replay_cleanup"
# What the settings keep of the state. No session's id: those are in replays_read, which a deletion empties of them.
KEPT = "began_ms until_ms ended_ms noted_ms codecs end_ms sessions masked places masked_ms addresses".split()
STREAM, SIGNALS = "rrweb", "env"  # the replay; the environment records, whose stack traces name the page
STREAMS = f"stream IN ('{STREAM}', '{SIGNALS}')"  # a replay freed for space leaves the environment records
# Sessions with either, not read yet as they are now.
UNREAD = f"""end_ms >= ? AND EXISTS (SELECT 1 FROM chunks WHERE session_id = sessions.id AND {STREAMS}) AND NOT EXISTS
            (SELECT 1 FROM replays_read r WHERE r.session_id = sessions.id AND r.end_ms = sessions.end_ms)"""

_Row = namedtuple("_Row", "id t_start t_end n_events file byte_offset byte_length created_ms archived codec stream")
_Fresh = namedtuple("_Fresh", "row blob raw codec level styles")  # a chunk built anew, and the row it is for


class Cleanup:
    """What one process keeps of it between the rounds."""

    def __init__(self, cfg=SETTINGS, started_ms=None):
        self.cfg = cfg
        self.started_ms = clock_ms() if started_ms is None else started_ms
        self.again = None  # sessions to read again: once those that failed before the start, and those changed meanwhile
        self.next_ms = 0  # when to look for more, once all that were there are done
        self.read = {}  # {session: (end_ms, whether it was masked)} of those read since the state was kept
        self.plain = set()  # (hash, host, own) of the stylesheets this round found to have nothing to change
        self.urls = url_cleanup.Pass(cfg, web_props.addresses_cleaned)

    def step(self, now_ms, deadline=None):
        """One round's part (see the module docstring); returns the state the settings keep."""
        state = store.locked(lambda con: _state(con, now_ms, self.cfg, self.started_ms if self.again is None else 0))
        if self.again is None:
            self.again = list(state["failed"])
        if ((state["ended_ms"] is not None and not self.again) or now_ms < self.next_ms
                or space.disk_space(load_cfg())["low"]):
            return state
        changed, con = [], store.db()
        self.plain.clear()
        self.read.clear()
        try:
            if not self.urls.step(con, state, now_ms, _save, deadline):
                return state
            for session_id, end_ms in self._due(con, state, now_ms):
                if not self._clean(con, session_id, end_ms, state, now_ms):
                    changed.append(session_id)
                if end_ms is None:
                    self.again.remove(session_id)
                if deadline is not None and time.monotonic() >= deadline:
                    break
            else:
                self.next_ms = now_ms + self.cfg["mask_look_again_ms"]
                if now_ms >= state["until_ms"] and state["ended_ms"] is None:
                    state["ended_ms"] = now_ms
        finally:
            con.close()
            self.again += changed
        return store.locked(lambda con: _save(con, state, now_ms, self.read))

    def _due(self, con, state, now_ms):
        """(session id, end_ms) of the sessions to read: those to read again, with None for end_ms, then the others, the
        one that ended first first."""
        yield from [(each, None) for each in self.again]
        readable = codecs.readable()
        while state["ended_ms"] is None:
            found = con.execute(
                f"""SELECT id, end_ms FROM sessions WHERE {UNREAD} AND end_ms <= ? AND NOT EXISTS
                    (SELECT 1 FROM chunks WHERE session_id = sessions.id AND {STREAMS} AND codec NOT IN
                    ({",".join("?" * len(readable))})) ORDER BY end_ms LIMIT ?""",
                (state["end_ms"], now_ms - self.cfg["mask_quiet_ms"], *readable,
                 self.cfg["mask_batch_sessions"])).fetchall()
            if not found:
                return
            yield from found
            store.locked(lambda kept: _save(kept, state, now_ms, self.read))  # so that they aren't found again

    def _clean(self, con, session_id, end_ms, state, now_ms):
        """Mask one session's replay and note it in state; False when it is to be read again later: it changed
        meanwhile, or its last window isn't sealed yet. What can't be written is raised, with state as it was."""
        before = self.read.get(session_id) or con.execute(
            "SELECT end_ms, masked FROM replays_read WHERE session_id=?", (session_id,)).fetchone()
        read_to, masked = before or (None, False)
        done = dict(state, failed=[each for each in state["failed"] if each != session_id],
                    sessions=state["sessions"] + (before is None and end_ms is not None))
        if end_ms is not None:
            read_to = done["end_ms"] = end_ms
        missed = dict(done, failed=done["failed"] + [session_id])
        self.read[session_id] = read_to, masked
        if _window_open(con, session_id):
            state.update(missed)
            return False
        rows, failure, sheets = _rows(con, session_id), None, _Sheets(con, self.plain, self.cfg)
        try:
            fresh, places, changed = _masked(con, session_id, rows, sheets, self.cfg)
        except sqlite3.OperationalError:  # the database, not this session
            raise
        except Exception as error:  # this session stays as it is; the others go on
            failure = error_line(error)
        if failure is None and fresh:
            done.update(masked=state["masked"] + (not masked), masked_ms=now_ms, places=state["places"] + places)
            read = {**self.read, session_id: (read_to, True)}
            same = store.in_turn(lambda locked: _swap(locked, session_id, rows, fresh, sheets, done, read, now_ms,
                                                      self.cfg, changed))
            if same:
                self.read.clear()  # kept with it
        else:
            same = _rows(con, session_id) == rows
        if failure is not None and same and session_id not in state["failed"]:
            with contextlib.suppress(OSError):  # the disk full: cake.log is stderr under `agentcake start`
                print(text("replay_cleanup_skipped", session=session_id, error=failure), file=sys.stderr, flush=True)
        state.update(done if same and failure is None else missed)
        return same


def words():
    """What `agentcake doctor` says of it: how many replays were read and masked so far, and how many recorded before it
    began are left. None without a database, or when there was nothing to read. Raises sqlite3.Error when cake.db cannot
    be read."""
    if not os.path.exists(paths.db_file()):
        return None
    con = sqlite3.connect(paths.sqlite_uri(paths.db_file(), "mode=ro"), uri=True)
    try:
        state = store.setting(con, KEY)
        left = _left(con, state) if state else 0
        failed = con.execute("SELECT COUNT(*) FROM replays_read WHERE failed").fetchone()[0]
    except sqlite3.OperationalError as error:
        if "no such table" in str(error):  # not set up by this version yet
            return None
        raise
    finally:
        con.close()
    if not state or not (state["sessions"] or left):
        return None
    info = [text("doctor_replays_masked", sessions=state["sessions"], masked=state["masked"], places=state["places"])]
    if left:
        info.append(text("doctor_replays_mask_left", count=left))
    if failed:
        info.append(text("doctor_replays_mask_failed", count=failed))
    return " ".join(info)


def masked_since(con):
    state = store.setting(con, KEY)
    due = state and (state["masked"] or state.get("addresses")) and not _left(con, state)
    return state.get("masked_ms" if state["ended_ms"] else "began_ms") if due else None


def _left(con, state):
    """How many of the sessions that began before the cleanup did are still to be read."""
    if state["ended_ms"] is not None:
        return 0
    return con.execute(f"SELECT COUNT(*) FROM sessions WHERE {UNREAD} AND start_ms < ?",
                       (state["end_ms"], state["began_ms"])).fetchone()[0]


def _state(con, now_ms, cfg, started_ms):
    """The state to go on from, with the sessions that failed. The sessions are looked through from the first on at the
    very first round, and on a Python that reads a codec the last one lacked; and from the last note on after another
    version ran (started_ms: when this process started, in its first round, else 0)."""
    state, readable = store.setting(con, KEY), sorted(codecs.readable())
    anew = {"began_ms": now_ms, "until_ms": now_ms + ms_from_days(cfg["mask_days"]), "ended_ms": None}
    if not state:
        empty = con.execute("SELECT 1 FROM sessions LIMIT 1").fetchone() is None
        state = {**anew, "ended_ms": now_ms if empty else None, "noted_ms": now_ms, "codecs": readable, "end_ms": 0,
                 "sessions": 0, "masked": 0, "masked_ms": None, "places": 0, "addresses": 0}
        return _save(con, {**state, "failed": []}, now_ms)
    state = {"masked_ms": now_ms, "addresses": 0, **state}  # test versions of 0.6.9 didn't keep these
    state["failed"] = [each for (each,) in con.execute("SELECT session_id FROM replays_read WHERE failed")]
    noted = state.get("noted_ms", 0)
    due = noted + cfg["mask_note_every_ms"]
    if started_ms and con.execute("SELECT 1 FROM sessions WHERE end_ms > ? AND start_ms < ? LIMIT 1",
                                  (due, started_ms)).fetchone():
        since = state["end_ms"] if state["ended_ms"] is None else max(state["end_ms"], noted)
        state.update(anew, end_ms=since)
    if set(readable) - set(state["codecs"]):
        state.update(codecs=readable, end_ms=0, ended_ms=None)
    elif now_ms < due:
        return state
    return _save(con, {**state, "noted_ms": now_ms}, now_ms)


def _save(con, state, now_ms, read=None):
    """Keep the state, and the sessions read since it was kept, but those deleted meanwhile."""
    con.executemany("INSERT OR REPLACE INTO replays_read(session_id, end_ms, masked, failed) "
                    "SELECT id, ?, ?, ? FROM sessions WHERE id=?",
                    [(end_ms, masked, session_id in state["failed"], session_id)
                     for session_id, (end_ms, masked) in (read or {}).items()])
    store.set_setting(con, KEY, {name: state[name] for name in KEPT}, now_ms)
    return state


def _masked(con, session_id, rows, sheets, cfg):
    """([_Fresh, ...], places, changed): the chunks of one session that hold something to mask, built anew, how many
    places that is, and the environment records that changed (Masker.changed)."""
    if con.execute(f"SELECT 1 FROM events WHERE session_id=? AND {streams.OLD_REPLAY_ROW} LIMIT 1",
                   (session_id,)).fetchone():
        return [], 0, []  # cake 0.3.4's rows, which session_replay.py compares with the chunks by their text
    masker = replay_mask.Masker(lambda page: _earlier(con, session_id, page, cfg), sheets.without_own,
                                own_address.told(con, session_id))
    chunks = [_Chunk(session_id, row, cfg) for row in rows]
    for group in _overlapping([chunk for chunk in chunks if chunk.row.stream == STREAM]):
        for _, chunk, line in heapq.merge(*(chunk.lines() for chunk in group), key=operator.itemgetter(0)):
            chunk.take(line, *masker.line(line.text, line.css, line.page))
    for _, chunk, line in (each for chunk in chunks if chunk.row.stream == SIGNALS for each in chunk.lines()):
        chunk.take(line, masker.signals(line.text, line.page), line.css)  # once the replay told the addresses
    return [chunk.fresh() for chunk in chunks if chunk.changed], masker.places, masker.changed


def _overlapping(chunks):
    """The chunks, in lists of those whose times overlap: their events are read together, in the order of time."""
    group, end = [], None
    for chunk in chunks:
        if group and chunk.row.t_start > end:
            yield group
            group = []
        end = max(end, chunk.row.t_end) if group else chunk.row.t_end
        group.append(chunk)
    if group:
        yield group


class _Sheets:
    """The stylesheets a session's chunks refer to (styles.py): which of them have to change."""

    def __init__(self, con, plain, cfg):
        self.con, self.plain, self.cfg = con, plain, cfg
        self.changed = {}  # {(hash, host, own): the characters of the one to keep in its place}

    def without_own(self, *key):
        """The hash to refer to: that of the stylesheet as replay_rules.without_own keeps it. key: hash, hosts, own."""
        if key in self.plain:
            return key[0]
        if key not in self.changed:
            try:
                kept = styles.Lookup(styles.fetch(self.con, key[:1]), self.cfg)(key[0])
            except (KeyError, codecs.CodecUnavailable, codecs.CorruptPayload):
                kept = ""  # no one reads it, here or in the replay
            kept, places = replay_rules.without_own(kept, *key[1:])
            if not places:
                self.plain.add(key)
                return key[0]
            self.changed[key] = kept
        return styles.hash_of(self.changed[key], self.cfg)

    def keep(self, con, now_ms):
        for kept in self.changed.values():
            styles.keep(con, kept, now_ms, self.cfg)


class _Chunk:
    """One chunk of the session while it is read: built anew from its first line on, once a line of it changes, and done
    with its last, so that few are held open at a time."""

    def __init__(self, session_id, row, cfg):
        self.row, self.cfg, self.changed, self.seen, self.styles = row, cfg, False, 0, set()
        self.meta = {"session": session_id, "stream": row.stream, "t0": row.t_start, "t1": row.t_end, "n": row.n_events}
        self.codec = codecs.writer_codec(cfg)
        # The night's own level would take more memory than the night does: here the events are read besides.
        self.level = codecs.level_for(self.codec, "masked" if row.archived else "live", cfg)
        self._builder = self._fresh = None

    def lines(self):
        """(time, this chunk, replay_chunks.Line) of its events as stored; none when its file is gone."""
        try:
            lines = self._read()
        except FileNotFoundError:
            return
        for line in map(replay_chunks.decode_line, lines):
            yield line.t, self, line

    def _read(self):
        row = self.row
        header, lines = replay_chunks.read_chunk(row.file, row.byte_offset, row.byte_length, self.cfg)
        if header.get("session") != self.meta["session"] or header.get("stream") != row.stream:
            raise replay_chunks.ChunkError(f"{row.file}@{row.byte_offset} holds another session's chunk")
        return lines

    def take(self, line, kept, refs):
        """The next line of the chunk as it is, and its event and style references as they are to be kept."""
        if not self.changed:
            if kept == line.text and refs == line.css:
                self.seen += 1
                return
            self.changed, self._builder = True, replay_chunks.Builder(self.codec, self.level)
            for earlier in itertools.islice(self._read(), self.seen):
                self._add(earlier, replay_chunks.decode_line(earlier).css)
        self.seen += 1
        if self._builder is None:
            raise replay_chunks.ChunkError(f"more events than the {self.row.n_events} its row says")
        self._add(replay_chunks.encode_line(line.t, kept, refs, line.page), refs)
        if self.seen == self.row.n_events:
            self._finish()

    def _add(self, line, refs):
        self._builder.add(line)
        self.styles.update(digest for _, digest in refs)

    def _finish(self):
        """Read the new chunk back: its size, its checksum and its number of events."""
        blob, raw = self._builder.finish(self.meta)
        self._builder = None
        _, lines = replay_chunks.read_chunk(self.row.file, 0, len(blob), self.cfg, fileobj=io.BytesIO(blob))
        events = sum(1 for _ in lines)
        if events != self.row.n_events:
            raise replay_chunks.ChunkError(f"{events} events written of {self.row.n_events}")
        self._fresh = _Fresh(self.row, blob, raw, self.codec, self.level, " ".join(sorted(self.styles)) or None)

    def fresh(self):
        if self._fresh is None:
            raise replay_chunks.ChunkError(f"{self.seen} events, but its row says {self.row.n_events}")
        return self._fresh


def _swap(con, session_id, rows, fresh, sheets, state, read, now_ms, cfg, changed):
    """Write the new chunks and point their rows to them, if the session is as it was read. The caller commits."""
    if _rows(con, session_id) != rows or _window_open(con, session_id):
        return False
    written = b"".join(chunk.blob for chunk in fresh)
    ref = replay_chunks.append_chunk(written, None, now_ms, cfg)
    with open(os.path.join(replay_chunks.replay_dir(cfg), ref.file), "rb") as f:
        f.seek(ref.offset)
        if f.read(len(written)) != written:
            raise replay_chunks.ChunkError(f"{ref.file}@{ref.offset} reads back differently")
    sheets.keep(con, now_ms)
    web_props.cleaned(con, session_id, changed)
    offset = ref.offset
    for chunk in fresh:
        con.execute("UPDATE chunks SET file=?, byte_offset=?, byte_length=?, raw_bytes=?, codec=?, level=?, styles=? "
                    "WHERE id=?", (ref.file, offset, len(chunk.blob), chunk.raw, chunk.codec, chunk.level, chunk.styles,
                                   chunk.row.id))
        offset += len(chunk.blob)
    _save(con, state, now_ms, read)
    return True


def _rows(con, session_id):
    return [_Row._make(row) for row in con.execute(
        f"SELECT {', '.join(_Row._fields)} FROM chunks WHERE session_id=? AND {STREAMS} ORDER BY t_start, id",
        (session_id,))]


def _window_open(con, session_id):
    return con.execute(f"SELECT 1 FROM open_chunks WHERE session_id=? AND {STREAMS} LIMIT 1",
                       (session_id,)).fetchone() is not None


def _earlier(con, session_id, page, cfg):
    """The events of a page view in the tab's sessions before this one, oldest first: the collector cuts a session
    while its page goes on (session_split.py), and the page then takes no new snapshot."""
    for (before,) in con.execute(
            "SELECT w.session_id FROM session_web s JOIN session_web w ON w.tab_id = s.tab_id AND w.active_from < "
            "s.active_from WHERE s.session_id = ? AND EXISTS (SELECT 1 FROM batches b WHERE b.session_id = "
            "w.session_id AND b.pv = ?) ORDER BY w.active_from", (session_id, page)).fetchall():
        for _, _, event, seen in streams.read_events(con, before, [STREAM], cfg=cfg, with_page=True):
            if seen == page:
                yield event
