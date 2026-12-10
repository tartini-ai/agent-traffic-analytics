"""How a page's document arrived, agreed over its reports (agentcake/detect/interception.py), and the lab recordings'
snapshots merged with it (env_signals._auto): every report of one document reads the same navigation entry.

    python3 -I -m unittest discover -s tests -p test_interception.py -v      (from the repository root)
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake.detect import env_signals, interception  # noqa: E402

ARRIVED = {"nextHopProtocol": "", "workerStart": 0, "transferSize": 300}
PREFETCHED = dict(ARRIVED, deliveryType="navigational-prefetch", intercepted=False)
DIRECT = dict(ARRIVED, deliveryType="", intercepted=True)


class Agreed(unittest.TestCase):
    def test_reports_that_disagree_on_a_prefetch_say_nothing_whichever_came_last(self):
        for reports in ([PREFETCHED, DIRECT], [DIRECT, PREFETCHED]):
            self.assertIsNone(interception.agreed(reports))
            self.assertEqual(interception.settled(reports), {interception.DISPUTED: True})  # the evaluation reads it

    def test_a_field_one_report_leaves_out_keeps_the_others_value(self):
        typed, protocol = {"deliveryType": ""}, {"nextHopProtocol": "h2"}
        for reports in ([typed, protocol], [protocol, typed]):
            self.assertEqual(interception.agreed(reports), {"deliveryType": "", "nextHopProtocol": "h2"})

    def test_a_field_given_two_values_is_unknown(self):
        self.assertEqual(interception.agreed([{"deliveryType": "", "transferSize": 300},
                                              {"deliveryType": "", "transferSize": 0}]), {"deliveryType": ""})

    def test_no_report_is_none(self):
        self.assertIsNone(interception.agreed([None, "x"]))


class LabSnapshots(unittest.TestCase):
    """A recording's load and summary snapshots each carry the report; the merge took the last one whole."""

    def test_the_merged_report_is_the_agreed_one_whichever_snapshot_came_last(self):
        for autos in ([{"docInterception": PREFETCHED}, {"docInterception": DIRECT}],
                      [{"docInterception": DIRECT}, {"docInterception": PREFETCHED}]):
            merged = env_signals._auto(autos, None)
            self.assertNotIn(interception.FIELD, merged)
            self.assertIs(merged[interception.DISPUTED], True)
        typed, protocol = {"docInterception": {"deliveryType": ""}}, {"docInterception": {"nextHopProtocol": "h2"}}
        for autos in ([typed, protocol], [protocol, typed]):
            self.assertEqual(env_signals._auto(autos, None)[interception.FIELD],
                             {"deliveryType": "", "nextHopProtocol": "h2"})


if __name__ == "__main__":
    unittest.main()
