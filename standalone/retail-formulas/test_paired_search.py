from unittest import TestCase
import paired_search as p
from paired_confirm import BLOCKS, report


class TestMatchedSearch(TestCase):
    def test_layout(self):
        seen = set()
        for b in p.BASES:
            rows = p.grid(b)
            self.assertEqual(len(set(tuple(x) for x in rows)), 20)
            self.assertEqual(set(x[2] for x in rows), {p.BASES[b][1]})
            self.assertTrue(all(sum(x[1:]) == 2400 for x in rows))
            for method in p.METHODS:
                start = p.seed(b, method)
                seeds = range(start, start + len(rows) + max(p.LOOKS) // p.BLOCK)
                self.assertTrue(seen.isdisjoint(seeds))
                seen.update(seeds)

    def test_holdout(self):
        meta = dict(keys=[1, 2, 3])
        data = dict(
            seconds=1,
            meta=meta,
            blocks=[
                [100 + i, 100 + i + (i % 2 - 0.5), 80 + 2 * i / 3]
                for i in range(BLOCKS)
            ],
        )
        result = report(meta, data)
        self.assertEqual([k for k, v in result.items() if v[1] == 0], [1, 2])
        self.assertGreater(result[3][1], 10)
        data["blocks"][0].pop()
        with self.assertRaises(ValueError):
            report(meta, data)


class TestIterations(TestCase):
    def setUp(self):
        from paired_iterations import Aligned

        self.adapter = Aligned(None, "lock", p.grid("lock"), {"295": [131, 591]})

    def collect(self, mode="ok"):
        from concurrent.futures import ThreadPoolExecutor
        from statistics import mean, pstdev
        from math import sqrt
        from unittest.mock import patch

        def fake(sim, level, ratings, seed, n, **kwargs):
            self.assertTrue(kwargs["iterations"])
            reverse = ratings[-1] != 220
            order = reversed(range(n)) if reverse else range(n)
            values = {i + 1000 * seed: 100 + i + ratings[-1] for i in order}
            if reverse and mode == "diverge":
                values[-1] = values.pop(next(iter(values)))
            if mode == "short":
                values.pop(next(iter(values)))
            row = [
                level,
                131,
                591,
                *ratings,
                seed,
                n,
                mean(values.values()),
                pstdev(values.values()) / sqrt(len(values)),
            ]
            if mode == "bad_mean":
                row[-2] += 1
            if mode == "bad_se":
                row[-1] *= 2
            return row, values

        with patch.object(p.m.marks_batch, "sample", fake), ThreadPoolExecutor(
            5
        ) as pool:
            return self.adapter.paired_batches([0, 1], 250, 100, 10, pool)

    def test_pairs_by_iteration_not_damage_order(self):
        rows = self.collect()
        self.assertEqual(len(rows), 20)
        self.assertEqual(len(self.adapter.jobs), 2)
        for seed in range(100, 110):
            self.assertAlmostEqual(rows[1, seed]["dps"] - rows[0, seed]["dps"], 40)
        with self.assertRaisesRegex(ValueError, "Repeated iteration"):
            self.collect()

    def test_reject_incomplete_or_divergent_fights(self):
        for mode in ("short", "bad_mean", "bad_se", "diverge"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.collect(mode)

    def test_different_haste(self):
        self.adapter.rows[0][2] += 10
        with self.assertRaisesRegex(ValueError, "Different haste"):
            self.collect()
