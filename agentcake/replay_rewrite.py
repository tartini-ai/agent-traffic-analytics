"""cake.db written anew, after replay_cleanup.py has masked the replays an older AgentCake recorded: the parts of the
file that nothing uses any more keep what stood there. Those are the last seconds of each visit as cake.js sent them,
which wait in the database until they go to a file (open_chunks in schema.sql), and replaced stylesheets. That is once
every replay there was is read, and once more when the cleanup ends, if it masked one after that: a page that was open
before the upgrade goes on sending what the old cake.js records.

The night's work runs it (maintenance.py), so after no visit came for a while, as it holds store.LOCK: what comes
meanwhile waits, as for a deletion, which does the same at any time of the day (delete_rows.rewrite). A file of 1 GB
took 25 seconds. For that time the copy and the write-ahead log take the file's size each: without that room on the
disk, the file stays as it is until a night with the room. An error goes to the log, and a later night tries again.

    once(con, now_ms, cfg=SETTINGS)      the caller holds store.LOCK; con has nothing uncommitted
"""
import os
import sys

from agentcake import delete_rows, paths, replay_cleanup, space, store
from agentcake.config import load_cfg
from agentcake.storage_config import SETTINGS
from agentcake.wording import text

KEY = "replay_rewrite"
COPIES = 2  # protocol: VACUUM's own copy of the file, and the write-ahead log it then fills with it


def once(con, now_ms, cfg=SETTINGS):
    """Rewrite the file unless that was done since the cleanup of the replays began, or, once it has ended, since it
    masked the last one; nothing while there are replays left to read, or when none had to be masked."""
    since_ms, kept = replay_cleanup.masked_since(con), store.setting(con, KEY, {})
    if since_ms is None or kept.get("done_ms", -1) >= since_ms or now_ms < kept.get("again_ms", 0):
        return
    disk = space.disk_space(load_cfg())
    if disk["free"] - disk["min_free"] < COPIES * os.path.getsize(paths.db_file()):
        return
    done = delete_rows.rewrite(con)
    if done["error"]:
        kept = {"again_ms": now_ms + cfg["rewrite_again_ms"]}
        print(text("replay_rewrite_failed", error=done["error"]), file=sys.stderr, flush=True)
    else:
        kept = {"done_ms": now_ms}
        if not done["log_cleared"]:  # a reader still in it: the next round empties it
            store.mark_checkpoint_due(con, now_ms)
    store.set_setting(con, KEY, kept, now_ms)
    con.commit()
