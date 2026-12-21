import json
import unittest

from gear_search_health import summary


class Health(unittest.TestCase):
    def test_slow_jobs_and_alerts(self):
        rows = [dict(event="gear_search", game="retail", state="completed", activeMs=n, totalMs=n+7)
                for n in range(1,21)]
        rows += [dict(event="gear_search", game="forever", state=s, totalMs=None)
                 for s in ("stalled", "error", "cancelled")]
        report = summary(["not JSON", "null", "[]", "{}", *map(json.dumps, rows)])
        self.assertEqual(report["retail"]["activeMs"], dict(p50=10, p95=19, p100=20))
        self.assertEqual(report["retail"]["totalMs"]["p95"], 26)
        self.assertEqual(report["retail"]["alerts"], 0)
        self.assertEqual(report["forever"]["alerts"], 2)
        self.assertIsNone(report["forever"]["totalMs"])
