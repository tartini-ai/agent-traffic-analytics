"""A line read in a site's own log format, and what it must say (test_log_own_formats.py, test_log_pasted_formats.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentcake import log_formats  # noqa: E402

AT = "20/Dec/2026:04:16:42 +0000"
AT_MS = 1797740202000
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0"
nginx, apache = log_formats.from_nginx, log_formats.from_apache


class Reads(unittest.TestCase):
    def reads(self, log_format, line, **expected):
        record = log_format.parse(line)
        self.assertIsNotNone(record, line)
        for field, value in {"ip": "192.0.2.1", "t_ms": AT_MS, **expected}.items():
            found = record.headers.get("user-agent") if field == "agent" else getattr(record, field)
            self.assertEqual(found, value, f"{field} of {line}")
        return record
