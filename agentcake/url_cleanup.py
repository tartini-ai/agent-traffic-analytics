"""The page addresses stored with each session and each upload (sessions.url, batches.url), without the secrets that an
AgentCake before 0.6.9 kept in them: in the query string, the value of each parameter with the name of a secret becomes
`*` of the same length, and a name and a password in front of the page's host go wherever an address of it there holds
them (replay_rules.page_as_sent, as cake.js sends the address since 0.6.9). What comes in now is masked as it comes
(upload.py).

replay_cleanup.py runs it before it reads the replays, in the same rounds, once after each start for as long as it goes
on with them: what an older version kept, when someone went back to it, is masked after the next start of this one.
Masking what is masked changes nothing, so nothing is kept of how far it got: after a restart it begins anew. It counts
what it masked in the state of that cleanup, which also has cake.db written anew (replay_rewrite.py).

It reads by each table's key, mask_batch_addresses rows at a time (data/storage.json), without store.LOCK, and takes a
turn (store.in_turn) only to write. A row that changed meanwhile, or is gone, stays so. No verdict reads the values in a
query string. A session's likely intent, which goes by its pages' addresses, is worked out again (intent_tab_judged in
schema.sql). What the web analytics tables copied of an address changes with it, in the same turn (follow).

    Pass(cfg, follow=None).step(con, state, now_ms, save, deadline=None) -> whether it is done; follow(con, table,
                                       changed): the rows of table whose address it changed, [(address as kept, *key,
                                       address as it was)] (web_props.addresses_cleaned)
"""
import time

from agentcake import replay_rules, store

TABLES = (("sessions", ("id",)), ("batches", ("session_id", "pv", "seq")))  # each with its key


class Pass:
    """What one process keeps of it between the rounds."""

    def __init__(self, cfg, follow=None):
        self.cfg, self.left, self.after, self.follow = cfg, list(TABLES), None, follow

    def step(self, con, state, now_ms, save, deadline=None):
        """One round's part: at least one batch, then more until deadline (time.monotonic()). con: to read on.
        save(con, state, now_ms): keeps the state, in the transaction that masked something."""
        while self.left:
            (table, key), limit = self.left[0], self.cfg["mask_batch_addresses"]
            columns, after = ", ".join(key), self.after or ("",) * len(key)
            rows = con.execute(f"SELECT {columns}, url FROM {table} WHERE ({columns}) > ({', '.join('?' * len(key))}) "
                               f"ORDER BY {columns} LIMIT ?", (*after, limit)).fetchall()
            kept = {url: replay_rules.page_as_sent(url) for url in {row[-1] for row in rows if row[-1]}}
            changed = [(kept[row[-1]], *row) for row in rows if row[-1] and kept[row[-1]] != row[-1]]
            if changed:
                store.in_turn(lambda locked: _write(locked, table, key, changed, state, now_ms, save, self.follow))
            if len(rows) < limit:
                self.left.pop(0)
                self.after = None
                continue
            self.after = rows[-1][:-1]
            if deadline is not None and time.monotonic() >= deadline:
                return False
        return True


def _write(con, table, key, changed, state, now_ms, save, follow):
    where = " AND ".join(f"{column}=?" for column in (*key, "url"))
    masked = con.executemany(f"UPDATE {table} SET url=? WHERE {where}", changed).rowcount
    if follow:
        follow(con, table, changed)
    state.update(addresses=state["addresses"] + masked, masked_ms=now_ms)
    save(con, state, now_ms)
