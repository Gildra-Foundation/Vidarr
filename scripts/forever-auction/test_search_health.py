from contextlib import redirect_stderr
import io
import json
import unittest
from unittest.mock import patch

from market_jobs import Jobs, report_search


class SearchHealth(unittest.TestCase):
    @patch("market_jobs.time.monotonic", return_value=110)
    def test_wait(self, clock):
        jobs = Jobs(".")
        jobs.started = 100
        self.assertIsNone(jobs.wait_seconds(1))
        jobs.recent_seconds = (20, 35, 40, 35, 900)
        self.assertIsNone(jobs.wait_seconds(0))
        self.assertEqual(jobs.wait_seconds(2), 60)
        clock.return_value = 136
        self.assertIsNone(jobs.wait_seconds(1))

    def test_event(self):
        target = io.StringIO()
        with redirect_stderr(target):
            report_search("error", 1.25, 3.5)
        self.assertEqual(json.loads(target.getvalue()), dict(event="gear_search", game="forever",
                         state="error", activeMs=1250, totalMs=3500))
