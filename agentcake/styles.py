"""Each stylesheet stored once: the CSS rrweb copies into its snapshots, kept once per hash.

rrweb inlines a page's stylesheets into every full snapshot (`_cssText` of a <link> or <style>, and the text of a
<style> marked isStyle), which is most of a snapshot (measured: snapshots are 56-100% of a replay), and every visit to
a site sends the same text again. Measured on recordings of public sites: 43% less disk over three visits per
site, 87% for a repeat visit of github.com.

cut_styles(con, text, now_ms) works on an event's JSON text, never re-serialising it: each stylesheet string of at
least css_min_length characters is found as it is written in the text, its inside is stored in the styles table
(compressed, keyed by a hash of those exact characters) and left out of the line, which records [position, hash];
restore() puts the same characters back at the same positions, so an event is read back byte for byte. A text that
cannot be found as written (an unusual JSON encoder) simply stays in the line, and so does every stylesheet of an
event json cannot read here (one nested deeper than this Python reads, stored by one that reads more). Cutting happens
when a 10-second chunk is sealed (streams.py), for the streams in css_dedup_streams. gc_styles() deletes stylesheets
no chunk refers to any more. older() names, and rewrite() rewrites with the codec new stylesheets get, those an
AgentCake before 0.6.5 kept with zstd, on a Python that reads it (the night's recompression, one at a time:
recompress.py). One that does not decompress (cut short, say), or whose text no longer has its hash, stays as it is:
an older AgentCake's zstd frame keeps no checksum, so one with a byte changed may still decompress, and rewritten it
would keep the wrong text under its hash for good. A visit that sends such a stylesheet again keeps it again, in the
same row, with the codec new stylesheets get: on a Python without zstd so that the visit's replay reads, and on one
with it so that the replay never needs zstd; that one gets its text back so. Once a stylesheet is in a form this
Python reads, a judgement that failed on a session that uses it may be tried again (judging.judge_again_styles).
"""
import hashlib
import json
import re

from agentcake import codecs
from agentcake.storage_config import SETTINGS

MARKERS = ('"_cssText"', '"isStyle"')


def cut_styles(con, text, now_ms, cfg=SETTINGS):
    """(text with its long stylesheets left out, [[position, hash], ...] in position order)."""
    if not any(marker in text for marker in MARKERS):
        return text, []
    try:
        event = json.loads(text)
    except (ValueError, RecursionError):  # RecursionError: nested deeper than this Python's json reads (3.11: ~1,000)
        return text, []
    pieces, refs, cursor, removed = [], [], 0, 0
    for value in _style_values(event):
        if len(value) < cfg["css_min_length"]:
            continue
        found = _find_string(text, value, cursor)
        if found is None:
            continue
        inside_from, inside_to = found
        pieces.append(text[cursor:inside_from])
        refs.append([inside_from - removed, keep(con, text[inside_from:inside_to], now_ms, cfg)])
        removed += inside_to - inside_from
        cursor = inside_to
    pieces.append(text[cursor:])
    return "".join(pieces), refs


def restore(text, refs, lookup):
    """The event text again: lookup(hash) gives each stylesheet's characters, put back at their positions."""
    if not refs:
        return text
    pieces, cursor = [], 0
    for position, digest in refs:
        pieces += [text[cursor:position], lookup(digest)]
        cursor = position
    pieces.append(text[cursor:])
    return "".join(pieces)


def marked(text, refs):
    """(text with a mark where each stylesheet was left out, the mark), to change the text in between: unmarked() then
    tells the places again."""
    mark = "cake-style"
    while mark in text:
        mark += "-"
    pieces, cursor = [], 0
    for number, (position, _) in enumerate(refs):
        pieces += [text[cursor:position], f"{mark}{number}."]
        cursor = position
    return "".join(pieces) + text[cursor:], mark


def unmarked(text, refs, mark):
    """(text without the marks, [[position, hash], ...] of the stylesheets whose mark is still in it)."""
    pieces, kept, cursor, length = [], [], 0, 0
    for found in re.finditer(re.escape(mark) + r"(\d+)\.", text):
        pieces.append(text[cursor:found.start()])
        length += found.start() - cursor
        kept.append([length, refs[int(found.group(1))][1]])
        cursor = found.end()
    return "".join(pieces) + text[cursor:], kept


class Lookup:
    """Stylesheet characters by hash, decompressed once per read. rows: {hash: (body, codec)}, what fetch() gave
    inside the read's snapshot."""

    def __init__(self, rows, cfg=SETTINGS):
        self.rows, self.block, self.cache = rows, cfg["read_block_bytes"], {}

    def __call__(self, digest):
        if digest not in self.cache:
            row = self.rows.get(digest)
            if row is None:
                raise KeyError(f"stylesheet {digest} is missing from the styles table")
            body, codec = row
            self.cache[digest] = b"".join(codecs.iter_decompress(codec, body, self.block)).decode("utf-8")
        return self.cache[digest]


def fetch(con, hashes):
    """{hash: (body, codec)} of the given stylesheets, for a Lookup taken inside a read snapshot."""
    rows = {}
    for digest in hashes:
        row = con.execute("SELECT body, codec FROM styles WHERE hash=?", (digest,)).fetchone()
        if row is not None:
            rows[digest] = row
    return rows


def codecs_of(con, hashes):
    """{hash: codec} of the given stylesheets, without their text, which may be most of a replay's bytes: whether a
    replay can be read (streams.unreadable)."""
    found = {}
    for digest in hashes:
        row = con.execute("SELECT codec FROM styles WHERE hash=?", (digest,)).fetchone()
        if row is not None:
            found[digest] = row[0]
    return found


def gc_styles(con):
    """Delete the stylesheets no chunk refers to; returns how many. Caller holds store.LOCK."""
    used = set()
    for (names,) in con.execute("SELECT styles FROM chunks WHERE styles IS NOT NULL"):
        used.update(names.split())
    dead = [(digest,) for (digest,) in con.execute("SELECT hash FROM styles") if digest not in used]
    con.executemany("DELETE FROM styles WHERE hash=?", dead)
    return len(dead)


def _style_values(node):
    """Stylesheet strings in an rrweb event, in the order they are written in its JSON text. The event is walked with a
    stack of its own, not by recursion: an upload holds any JSON, nested deeper than Python's recursion goes."""
    if not isinstance(node, (dict, list)):
        return
    stack = [_members(node)]
    while stack:
        for parent, key, value in stack[-1]:
            if isinstance(value, str) and parent is not None and (
                    key == "_cssText" or (key == "textContent" and parent.get("isStyle"))):
                yield value
            elif isinstance(value, (dict, list)):
                stack.append(_members(value))  # its members first, then the rest of this one's
                break
        else:
            stack.pop()


def _members(node):
    """(the object, or None for a list; the key, or None; the value) of each member of an object or item of a list,
    in order."""
    if isinstance(node, dict):
        return ((node, key, value) for key, value in node.items())
    return ((None, None, value) for value in node)


def _find_string(text, value, cursor):
    """(start, end) of the inside of the JSON string `value` as written in text at or after cursor, or None."""
    best = None
    for written in {json.dumps(value), json.dumps(value, ensure_ascii=False)}:
        at = text.find(written, cursor)
        if at >= 0 and (best is None or at < best[0]):
            best = (at, written)
    if best is None:
        return None
    at, written = best
    return at + len('"'), at + len(written) - len('"')


def older(con):
    """The hashes of the stylesheets kept in a codec AgentCake no longer writes (zstd, before 0.6.5) that this Python
    reads, for rewrite()."""
    kept = [codec for codec in codecs.readable() if codec not in codecs.WRITTEN]
    if not kept:
        return []
    return [digest for (digest,) in con.execute(
        f"SELECT hash FROM styles WHERE codec IN ({','.join('?' * len(kept))}) ORDER BY hash", kept)]


def rewrite(con, digest, cfg=SETTINGS):
    """Rewrite one stylesheet older() named with the codec new stylesheets get; returns whether it did (not when a visit
    kept it again meanwhile, or it is gone). Raises codecs.CorruptPayload for one that does not decompress or whose text
    no longer has its hash (see the module docstring). The caller holds store.LOCK and commits."""
    row = con.execute("SELECT body, codec FROM styles WHERE hash=?", (digest,)).fetchone()
    if row is None or row[1] in codecs.WRITTEN:
        return False
    data = b"".join(codecs.iter_decompress(row[1], row[0], cfg["read_block_bytes"]))
    if _hash(data, cfg) != digest:
        raise codecs.CorruptPayload(f"stylesheet {digest}: its text no longer has its hash")
    con.execute("UPDATE styles SET body=?, codec=? WHERE hash=?", (*_compressed(data, cfg), digest))
    return True


def keep(con, inside, now_ms, cfg=SETTINGS):
    """Keep a stylesheet's characters, as an event's text has them; returns their hash. The caller holds store.LOCK."""
    data = inside.encode("utf-8")
    digest = hash_of(inside, cfg)
    row = con.execute("SELECT codec FROM styles WHERE hash=?", (digest,)).fetchone()
    if row is None:
        body, codec = _compressed(data, cfg)
        con.execute("INSERT INTO styles(hash, body, codec, raw_bytes, created_ms) VALUES(?,?,?,?,?)",
                    (digest, body, codec, len(data), now_ms))
    elif row[0] not in codecs.WRITTEN or row[0] not in codecs.readable():  # see the module docstring
        con.execute("UPDATE styles SET body=?, codec=? WHERE hash=?", (*_compressed(data, cfg), digest))
        from agentcake import judging  # here: judging imports streams.py (evidence.py does), which imports this module
        judging.judge_again_styles(con, [digest])
    return digest


def hash_of(inside, cfg=SETTINGS):
    """What a stylesheet is kept under."""
    return _hash(inside.encode("utf-8"), cfg)


def _hash(data, cfg):
    return hashlib.sha256(data).hexdigest()[:cfg["css_hash_chars"]]


def _compressed(data, cfg):
    """(data compressed with the codec new stylesheets get, at its live level; that codec)."""
    codec = codecs.writer_codec(cfg)
    comp = codecs.compressor(codec, codecs.level_for(codec, "live", cfg))
    return comp.compress(data) + comp.flush(), codec
