"""`agentcake delete` asks the cake it checked, and says what a run finishes: agentcake/delete_command.py,
api/deletion.py, delete.py (Codex's fifth review of job W1).

    python3 -I -m unittest discover -s tests -p test_delete_checked.py -v      (from the AgentCake folder)

The command sends the id of the server whose health named this data folder with the ids to delete ({"sessions": [...],
"pid": <id>}), and POST /api/delete deletes only when that id is its own process's: another server that took the port
meanwhile (this folder's ended, another folder's started on it) refuses (409) and deletes nothing. A pid that is no
whole number is refused (400). A server from before 0.6.5 names no id in its health and is asked as before; the pages
send none, as before. A deletion an earlier run began and could not finish (the rows go first) is said by the run that
finishes it, also when the id given names the visit and the run reports a tab that came since under its own id; a dry
run says that it would finish it, with exit code 0 as the run itself. The ids a kept deletion names are gathered once
per run, however many ids are given.

From Codex's sixth review: a health answer of this folder that is neither a current cake's (ok, with its id) nor an
AgentCake's from before 0.6.5 is asked nothing, and nothing is deleted here either. Only true asks for every session
(1 and 1.0 equal it in Python). A dry run does not say it would finish a deletion that a backup it cannot read keeps.

From Claude's review of job W1: an AgentCake before 0.6.5 takes no owner.lock, so a dry run while one runs on this
folder would set its database up for this release under it (store.db()): it says to stop that cake first, and looks at
nothing. An answer delete cannot check names the command that finds the program on the port, to stop it.

From Claude's check of job W1, round 8: the refusal of an AgentCake before 0.6.5 that still answers holds too. It names
no id, so its refusal never held, and "run this command again" met it again, without end.
"""
import errno
import json
import os
import sys
import unittest
from http import HTTPStatus
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from delete_fixtures import Planted, every_cell, made_up_id, run  # noqa: E402
from agentcake import daemon, delete, delete_backups, delete_command, paths, wording  # noqa: E402
from agentcake.api import answers, deletion  # noqa: E402
from agentcake.responses import Request  # noqa: E402

DELETED = {"sessions": [{"id": "a1", "found": True, "rows": {"sessions": 1}, "chunks": 3, "chunk_bytes": 99}],
           "reclaim": None, "database": {"vacuumed": True, "log_cleared": True}, "backups": [], "log_lines": 0}


class AskedByItsId(Planted):
    def post(self, body):
        port = os.environ["CAKE_PORT"]
        sent = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"}  # a program on this computer
        return deletion.view(Request("/api/delete", {}, sent, json.dumps(body).encode()))

    def test_the_command_sends_the_id_of_the_server_it_checked(self):
        for health, sent in (({"ok": True, "home": self.home, "pid": 4242}, {"sessions": [self.gone], "pid": 4242}),
                             ({"ok": True, "home": self.home, "version": "0.6.4"}, {"sessions": [self.gone]})):
            with self.subTest(health=health), mock.patch("agentcake.daemon.running", return_value=health), \
                    mock.patch("agentcake.daemon.ask", return_value=DELETED) as ask:
                code, out = run("--session", self.gone)
            self.assertEqual(code, 0, out)
            self.assertEqual(ask.call_args.args[1:3], ("/api/delete", sent))
        self.assertIn(self.gone, every_cell(paths.db_file()), "the running cake deletes, not this process")

    def test_an_answer_of_this_folder_that_names_no_process_it_can_check_deletes_nothing(self):
        """Such an answer was asked without an id, as a cake from before 0.6.5 is: a cake of 0.6.5 that took the port
        since would have deleted. Nothing is asked, nor deleted in this process."""
        for health in ({"ok": True, "home": self.home, "version": "0.6.5"}, {"ok": True, "home": self.home},
                       {"ok": True, "home": self.home, "pid": str(os.getpid())},
                       {"ok": False, "home": self.home, "pid": 4242},
                       {"ok": False, "home": self.home, "version": "0.6.4"}):
            with self.subTest(health=health), mock.patch("agentcake.daemon.running", return_value=health), \
                    mock.patch("agentcake.daemon.ask", return_value=DELETED) as ask:
                code, out = run("--session", self.gone)
            ask.assert_not_called()
            self.assertEqual(code, 1, out)
            self.assertEqual(out.strip(), wording.text("delete_unchecked", port=os.environ["CAKE_PORT"],
                                                       folder=paths.tilde(self.home)))
            port = os.environ["CAKE_PORT"]
            self.assertIn(f"(Get-NetTCPConnection -LocalPort {port} -State Listen).OwningProcess" if paths.windows()
                          else f"lsof -ti tcp:{port} -sTCP:LISTEN", out)
        self.assertIn(self.gone, every_cell(paths.db_file()), "deleted in this process")

    def test_a_dry_run_while_an_agentcake_before_0_6_5_runs_here_looks_at_nothing(self):
        older = {"ok": True, "home": self.home, "version": "0.6.4"}
        with mock.patch("agentcake.daemon.running", return_value=older), \
                mock.patch.object(delete, "preview", side_effect=AssertionError("looked at here")):
            code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual((code, out.strip()), (1, wording.text("delete_dry_run_older", version="0.6.4",
                                                                 launcher=paths.launcher())))

    def test_the_refusal_of_an_agentcake_before_0_6_5_that_still_answers_holds(self):
        older, refused = {"ok": True, "home": self.home, "version": "0.6.4"}, daemon.ErrorAnswer(409, "doesn't match")
        for since, entry in ((older, "delete_refused_remote"), (None, "delete_failed_remote")):
            with self.subTest(since=since), mock.patch("agentcake.daemon.running", side_effect=[older, since]), \
                    mock.patch("agentcake.daemon.ask", side_effect=refused):
                code, out = run("--session", self.gone)
            self.assertEqual((code, out.strip()), (1, wording.text(entry, error=refused)))

    def test_only_true_asks_for_every_session(self):
        """{"all": 1} and {"all": 1.0} equal {"all": true} in Python, and deleted every session."""
        for body in ({"all": 1}, {"all": 1.0}):
            with self.subTest(body=body):
                self.assertEqual(self.post(body).status, HTTPStatus.BAD_REQUEST)
        self.assertIn(self.gone, every_cell(paths.db_file()))

    def test_another_process_that_took_the_port_deletes_nothing(self):
        answer = self.post({"sessions": [self.gone], "pid": os.getpid() + 1})
        refused = answers.error(HTTPStatus.CONFLICT, "delete_other_process", pid=os.getpid())
        self.assertEqual((answer.status, answer.body), (HTTPStatus.CONFLICT, refused.body))
        self.assertIn(self.gone, every_cell(paths.db_file()))

    def test_a_pid_that_is_no_whole_number_is_refused(self):
        for pid in (str(os.getpid()), True, float(os.getpid()), None, [os.getpid()]):
            with self.subTest(pid=pid):
                answer = self.post({"sessions": [self.gone], "pid": pid})
                self.assertEqual(answer.status, HTTPStatus.BAD_REQUEST, answer.body)
        self.assertIn(self.gone, every_cell(paths.db_file()))

    def test_its_own_id_deletes(self):
        answer = self.post({"sessions": [self.gone], "pid": os.getpid()})
        self.assertEqual(answer.status, HTTPStatus.OK, answer.body)
        self.assertEqual([(s["id"], s["found"]) for s in json.loads(answer.body)["sessions"]], [(self.gone, True)])
        self.assert_gone_everywhere()


class Finishing(Planted):
    def keep_the_deletion(self):
        """Deletes self.gone while a reader keeps the database's write-ahead log: everything goes but that log, and
        the database keeps the deletion alone, for a run again to finish."""
        really_rewrite = delete.rows.rewrite

        def a_reader_keeps_the_log(con):  # the database's, not a backup's
            outcome = really_rewrite(con)
            database = os.path.samefile(con.execute("PRAGMA database_list").fetchone()[2], paths.db_file())
            return {**outcome, "log_cleared": False} if database else outcome
        with mock.patch.object(delete.rows, "rewrite", side_effect=a_reader_keeps_the_log):
            code, out = run("--session", self.gone)
        self.assertEqual((code, out.splitlines()[-1]), (1, self.log_kept()))

    def log_kept(self):
        return wording.text("delete_wal_busy", file=paths.tilde(paths.db_file()))

    def test_a_dry_run_says_that_it_would_finish_an_earlier_runs_deletion(self):
        """Without it the dry run said nothing was recorded, and ended with 1."""
        self.keep_the_deletion()
        code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn(wording.text("delete_finish_would", id=self.gone), out.splitlines())
        self.assertNotIn(wording.text("delete_nothing", id=self.gone), out.splitlines())
        code, out = run("--session", self.gone)
        self.assertEqual(code, 0, out)
        self.assertIn(wording.text("delete_finished", id=self.gone), out.splitlines())
        self.assert_gone_everywhere()
        self.assert_kept_as_before()

    def test_a_dry_run_does_not_say_it_would_finish_what_a_backup_it_cannot_read_keeps(self):
        """A backup folder it cannot list may hold the rows: the run itself keeps the deletion then. The dry run said it
        would finish it beside the backup's error."""
        self.keep_the_deletion()
        denied = PermissionError(errno.EACCES, os.strerror(errno.EACCES), os.path.dirname(self.backup))
        with mock.patch.object(delete_backups, "files", side_effect=denied):
            code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual(code, 1, out)
        self.assertNotIn(wording.text("delete_finish_would", id=self.gone), out.splitlines())

    def test_a_finish_whose_last_checkpoint_a_reader_stops_says_it_finished_then_that_the_log_is_not_emptied(self):
        """The kept deletion is forgotten all the same; its old pages stay in the log until a maintenance round. As
        after any deletion that a reader's log follows, the run says what it did, then the log, and ends with 1:
        without finished it said nothing was recorded under the id whose deletion it had just finished."""
        self.keep_the_deletion()
        really_forget = delete._forget
        with mock.patch.object(delete, "_forget", side_effect=lambda *args: really_forget(*args) and False):
            code, out = run("--session", self.gone)
        lines = out.splitlines()
        self.assertEqual((code, lines[-1]), (1, self.log_kept()))
        self.assertIn(wording.text("delete_finished", id=self.gone), lines)
        self.assertNotIn(wording.text("delete_nothing", id=self.gone), lines)
        self.assert_gone_everywhere()

    def test_the_visit_finished_is_said_beside_a_tab_that_came_since(self):
        """The id given names the visit; a tab session that came since is found and reported under its own id."""
        tab = {"id": "tab3", "found": True, "rows": {"sessions": 1}, "chunks": 0, "chunk_bytes": 0}
        result = {**DELETED, "sessions": [tab], "log_error": None, "finished": ["visitA"]}
        with mock.patch("builtins.print") as said:
            code = delete_command.report(result)
        self.assertEqual((code, [call.args[0] for call in said.call_args_list]),
                         (0, [wording.text("delete_done", id="tab3", rows=1, chunks=0, bytes=0),
                              wording.text("delete_finished", id="visitA")]))

    def test_the_ids_a_kept_deletion_names_are_gathered_once_however_many_are_given(self):
        """Once per id, a retry of many ids against many kept deletions did work that grew as their product."""
        ids = [made_up_id() for _ in range(20)] + [self.gone]
        with mock.patch.object(delete, "_naming", wraps=delete._naming) as gathered:
            delete.delete_sessions(ids)
        self.assertLessEqual(gathered.call_count, 2)
        self.assert_gone_everywhere()


if __name__ == "__main__":
    unittest.main()
