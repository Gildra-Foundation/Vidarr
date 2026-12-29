"""Regression test on the three formerly overconfident jobs."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

from verify import BASE, both

sys.path.insert(0, str(BASE / "focus-queue"))
from audit import F, N, SEED, load


class Decisions(unittest.TestCase):
    def test_rss_overrun_remains_a_failed_limit(self):
        path = Path(__file__).parent / "holdout/67122903/focus"
        with self.assertRaises(ValueError):
            load(path)
        # Read the decisions even when the process crossed the RSS target.
        _, _, metrics = load(path, enforce_rss=False)
        self.assertEqual(metrics["peak_mib"], 204.6328)

    def test_pilot(self):
        src = Path(__file__).parent
        a, b = [load(src / "queue" / m)[0] for m in ("full", "focus")]
        old = load(BASE / "focus-queue/runs/focus")[0]
        for i in [3, 35, 67]:
            with self.subTest(job=i):
                self.assertEqual(a[i]["checked"]["ranking"][0]["index"], 2)
                self.assertEqual(old[i]["focus"]["excluded"], [2])
                self.assertEqual(b[i]["focus"]["excluded"], [])
                result = both(a[i], b[i], N, F, SEED)
                self.assertEqual(result["protected"], 1)
                self.assertEqual(result["unresolved"], 1)
                with self.assertRaises(ValueError):
                    both(a[i], old[i], N, F, SEED)
                for key in ["unresolved", "retained_count", "leader"]:
                    bad = deepcopy(b[i])
                    bad["summary"][key] = 0
                    with self.assertRaises(ValueError):
                        both(a[i], bad, N, F, SEED)


if __name__ == "__main__":
    unittest.main()
