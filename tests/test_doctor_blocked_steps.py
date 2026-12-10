"""What `agentcake doctor`, `stop` and setup's steps tell to do where a connection is refused here (EPERM, EACCES):
usually an AI tool's sandbox, also a firewall or security software. doctor run in the user's own terminal tells them
apart by what it shows there. Something else (AgentCake running, even with other lines failing, or not running) means
the tool's sandbox, which needs network access. Only the same refusal means a firewall or security software, which is
to allow 127.0.0.1 (or the website): the website down there is no firewall. Each outcome has a step, and none keeps
the user from starting AgentCake where it is not running; once they started it, the tool asks for network access only
if its own doctor still can't reach it. No route to the website (ENETUNREACH) is said to be found from here, as a
router on the way or a proxy gives it too, not this computer alone. doctor's note after its lines keeps to 5 sentences
and 54 words with each form of the command, and stop's with an error of 8 words too.

    python3 -I -m unittest discover -s tests -p test_doctor_blocked_steps.py -v      (from the AgentCake folder)
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agentcake.wording import product, text  # noqa: E402

BASE = "http://127.0.0.1:7878"
# The command as paths.launcher() prints it: on PATH, a Python run of the package, and on Windows this Python and the
# .pyz by their full paths after PowerShell's call operator.
LAUNCHERS = ("agentcake", "python3 -m agentcake",
             "& 'C:\\Users\\ana\\AppData\\Local\\Programs\\Python\\Python314\\python.exe'"
             " 'C:\\Users\\ana\\agentcake.pyz'")
SENTENCE_END = re.compile(r"\.(?:\s|$)")
ERROR = " ".join(["word"] * 8)  # an error of 8 words, as the steps' lengths are measured with
FIREWALL = "allow 127.0.0.1 in your firewall or security software"


def sentence_with(said, step):
    """The sentence of said that gives step."""
    return next((sentence for sentence in SENTENCE_END.split(said) if step in sentence), "")


class Steps(unittest.TestCase):
    def test_doctors_note_tells_the_sandbox_from_a_firewall_by_what_doctor_shows_in_the_users_terminal(self):
        for launcher in LAUNCHERS:
            with self.subTest(launcher):
                note = text("doctor_blocked_next", launcher=launcher)
                self.assertNotIn("fails there too", note)  # AgentCake not running fails there too: no firewall
                self.assertIn("the same", note)
                self.assertIn("127.0.0.1", note)
                self.assertLessEqual(len(SENTENCE_END.findall(note)), 5, note)
                self.assertLessEqual(len(note.split()), 54, note)

    def test_setups_steps_for_an_ai_tool_give_a_step_for_each_outcome_in_the_users_terminal(self):
        """AgentCake shown running there, whatever else fails, means the sandbox: not "passes". Where the user starts
        it, the tool runs doctor again, as a sandbox that only kept it from starting needs no network access."""
        launcher, name = LAUNCHERS[0], product()["name"]
        steps = " ".join(text("setup_local", version="0", home="~", base=BASE, launcher=launcher).split())
        self.assertNotIn("do not tell them to start", steps)
        self.assertNotIn("If it passes", steps)
        for outcome in (f"If it shows {name} running", "isn't", f" {launcher} start ", "doctor again", "only if",
                        "blocked", "127.0.0.1"):
            with self.subTest(outcome):
                self.assertIn(outcome, steps)

    def test_stop_and_starts_note_give_a_step_where_a_firewall_refuses_the_users_terminal_too(self):
        """Allowing 127.0.0.1 is a step for the same refusal in the user's own terminal only, and names where: their
        firewall or security software (not "there", which named that terminal)."""
        note = text("doctor_sandbox_note")
        self.assertIn("own terminal", note)
        for launcher in LAUNCHERS:
            with self.subTest(launcher):
                stop = text("stop_blocked", pid=1, base=BASE, error=ERROR, launcher=launcher)
                self.assertLessEqual(len(stop.split()), 54, stop)
                for said in (stop, note):
                    self.assertIn("the same", sentence_with(said, FIREWALL))

    def test_the_websites_page_lines_say_what_to_do_and_where_the_route_is_missing(self):
        blocked = text("doctor_live_blocked", error=ERROR)
        self.assertIn("the same", sentence_with(blocked, "allow the site"))  # the website down there: no firewall
        no_route = text("doctor_live_no_route", error="x")
        self.assertNotIn("This computer has no", no_route)  # a router on the way, or a proxy, gives it too
        self.assertIn("from here", no_route)
        self.assertIn("proxy", no_route)


if __name__ == "__main__":
    unittest.main()
