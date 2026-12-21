"""The body limit and the envelope of a line's own format (agentcake/logs.py's Run._room), measured on whole envelopes:
a line of the format before goes in an envelope of its own format when that envelope, with the longest report the run
can send, fits the body limit; with that report sent, it fills the limit to the byte.

    python3 -I -m unittest discover -s tests -p test_logs_boundary.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest
from dataclasses import replace

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import log_formats, logs  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from log_samples import LINE_WRITERS, Truth  # noqa: E402
from test_logs import VISITORS, FakeSender, now_ms, page  # noqa: E402


def envelope_bytes(log_format, record):
    """The bytes of an envelope of log_format that holds only record, with the longest report it can carry (each
    always-sent field named as empty): measured whole, not worked out from the room logs.py leaves."""
    always = [name for name, spec in logs.SPEC["recommended"]["fields"].items() if spec["always_sent"]]
    fields = {"missing": log_format.missing(), "empty": always, "logged": log_format.headers_sent()}
    return len(logs.Run(log_format, FakeSender(0), None).encode([record], fields, log_format))


class Boundary(unittest.TestCase):
    def read_log(self, lines, log_format, max_body=1_000_000):
        sender = FakeSender(max_body)
        run = logs.Run(log_format, sender, None)
        for line in lines:
            run.add(line)
        run.finish()
        return run, sender

    def test_a_line_of_the_format_before_that_edge_would_refuse_leaves_the_run_in_its_format(self):
        """An old worker's page request that /edge would not read (a target longer than it takes, or a record no
        envelope within the body limit can take) is counted as unreadable before it can change the run's format: no
        envelope in the format before is sent for it. One that an envelope of its own format takes to the byte goes,
        though the run's envelope is longer."""
        truth = page(now_ms(), *VISITORS[0])
        new, old = (log_formats.named(name) for name in ("nginx-agentcake-2", "nginx-agentcake"))
        longest = load("data/logs.json")["edge"]["max_chars"]["target"]
        edge = replace(truth, target="/" + "a" * (longest * 3 // 5))
        record = logs.to_json(old.parse(LINE_WRITERS[old.name](edge)))
        exact = envelope_bytes(old, record)  # the body limit an envelope of the line's own format just takes
        self.assertGreater(envelope_bytes(new, record), exact)  # and one of the run's format does not
        for target, max_body, sent in (("/" + "a" * longest, 1_000_000, [(new.name, 1)]),
                                       ("/" + "a" * (longest * 4 // 5), longest * 4 // 5, [(new.name, 1)]),
                                       (edge.target, exact, [(new.name, 1), (old.name, 1)]),
                                       (edge.target, exact - 1, [(new.name, 1)])):
            run, sender = self.read_log([LINE_WRITERS[new.name](truth),
                                            LINE_WRITERS[old.name](replace(truth, target=target))], new, max_body)
            with self.subTest(max_body=max_body):
                self.assertEqual((run.counts["sent"], run.counts["unreadable"]), (len(sent), 2 - len(sent)))
                self.assertEqual([(envelope["format"], len(envelope["records"])) for envelope in sender.envelopes],
                                 sent)

    def test_with_the_longest_report_sent_the_envelope_fills_the_body_limit_to_the_byte(self):
        """Codex review, round 6: the room left for records allows for the longest report, which names each
        always-sent field as empty once enough page requests went without it. Here they did, with no header and no
        host, so the envelope of the format before that holds its line is the body limit to the byte; one byte under,
        that line is not sent."""
        new, old = (log_formats.named(name) for name in ("nginx-agentcake-2", "nginx-agentcake"))
        enough = load("data/logs.json")["recommended"]["empty_min_requests"]
        bare = Truth(now_ms(), VISITORS[0][0], "GET", "/", "HTTP/2.0", 200, "-", "https", {})
        lines = [LINE_WRITERS[new.name](replace(bare, t_ms=bare.t_ms + k)) for k in range(enough)]
        last = replace(bare, t_ms=bare.t_ms + enough, target="/" + "a" * 300)
        exact = envelope_bytes(old, logs.to_json(old.parse(LINE_WRITERS[old.name](last))))
        for max_body, sizes in ((exact, [exact]), (exact - 1, [])):
            _, sender = self.read_log(lines + [LINE_WRITERS[old.name](last)], new, max_body)
            with self.subTest(max_body=max_body):
                self.assertEqual([size for envelope, size in zip(sender.envelopes, sender.sizes)
                                  if envelope["format"] == old.name], sizes)


if __name__ == "__main__":
    unittest.main()
