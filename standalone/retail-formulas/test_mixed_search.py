from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch
import mixed_search as x


class Mixed(TestCase):
    def setUp(self):
        self.keys = [0, 1, 2, 3, 4]
        self.adapter = x.ByHaste(None, "lock", x.grid("lock"), {}, self.keys, 160)

    def test_seed_layout(self):
        seen = set()
        for build in x.BASES:
            rows = x.grid(build)
            self.assertEqual(len(set(map(tuple, rows))), 96)
            self.assertTrue(all(sum(row[1:]) == 2400 for row in rows))
            for method in ("reference", "model"):
                start = x.seed(build, method)
                seeds = range(start, start + len(rows) + 160 * 10)
                self.assertTrue(seen.isdisjoint(seeds))
                seen.update(seeds)
        jobs = list(self.adapter.plan(self.keys, 250, 10, 12))
        self.assertEqual([j["keys"] for j in jobs[:3]], [[0, 1], [2, 3], [4]])
        self.assertEqual([j["blocks"] for j in jobs], [8, 8, 8, 4, 4, 4])
        self.assertEqual(next(self.adapter.plan([1], 250, 22, 12))["seed"], 22)

    def test_divergence_discards_whole_group_only(self):
        calls = []

        def fake(job):
            s, n, k, b = job
            calls.append((s, k))
            base = s * 10000 + (k == 1 and s == 10)
            return {base + i: s + i for i in range(n * b)}

        with patch.object(self.adapter, "_run", fake), ThreadPoolExecutor(5) as pool:
            result = self.adapter.paired_batches(self.keys, 250, 10, 8, pool)
        self.assertEqual(len(result), 40)
        self.assertEqual(len(calls), 7)
        self.assertEqual(self.adapter.jobs[0]["retry"], [810, 970])
        self.assertNotIn("retry", self.adapter.jobs[1])
        for k, seed in enumerate([810, 970, 330, 330, 650]):
            self.assertAlmostEqual(
                sum(result[k, 10 + i]["dps"] for i in range(8)) / 8, seed + 999.5
            )
            self.assertIn((seed, k), calls)

    def test_bad_reports_do_not_fall_back(self):
        with patch.object(
            self.adapter, "_run", side_effect=ValueError("Invalid report")
        ), ThreadPoolExecutor(5) as pool:
            with self.assertRaisesRegex(ValueError, "Invalid report"):
                self.adapter.paired_batches(self.keys, 250, 10, 8, pool)
