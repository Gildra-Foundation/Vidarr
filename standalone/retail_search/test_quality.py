from unittest import TestCase
from .quality import Errors, measure


def sample(method, values, resolved=True):
    ids = sorted(values, key=values.get, reverse=True)
    return dict(
        method=method,
        scores={k: dict(dps=v) for k, v in values.items()},
        total_seconds=10 if method == "reference" else 1,
        final=dict(shortlist=ids[:5], winner=ids[0], resolved=resolved),
    )


class TestQuality(TestCase):
    def test_alignment_and_normalization(self):
        a = sample("model", {"base": 200, "upgrade": 220})
        b = sample("reference", {"upgrade": 110, "base": 100})
        result = measure(a, b, "base")
        self.assertEqual(result.baseline_error_pct, 100)
        self.assertEqual(result.swaps_pct.maximum, 100)
        self.assertEqual(result.gain_pp.maximum, 0)
        self.assertEqual(result.speedup, 10)
        self.assertTrue(result.retained)
        self.assertEqual(Errors.absolute(range(-20, 0)).p95, 19)

    def test_missed_winner_and_unresolved(self):
        a = sample("model", {i: 100 - i for i in range(6)})
        b = sample("reference", {i: 95 + i for i in range(6)})
        x = measure(a, b, 0)
        self.assertFalse(x.retained)
        self.assertAlmostEqual(x.top_one_loss_pct, 5)
        self.assertAlmostEqual(x.hybrid_loss_pct, 5)
        a["final"]["resolved"] = False
        self.assertIsNone(measure(a, b, 0).hybrid_loss_pct)
        b["final"]["resolved"] = False
        x = measure(a, b, 0)
        self.assertIsNone(x.retained)
        self.assertIsNone(x.top_one_loss_pct)

    def test_invalid_cohort(self):
        b = sample("reference", {1: 50, 2: 60})
        for a in [b, sample("model", {1: 10, 3: 20}), sample("model", {1: 0, 2: 1})]:
            with self.assertRaises(ValueError):
                measure(a, b, 1)


class TestIndependentFinalists(TestCase):
    def test_strict_winner_and_absolute_loss(self):
        from .final import Sample
        from .quality import finalist_losses

        rows = finalist_losses({1: Sample(10000, 100, 1), 2: Sample(10000, 110, 1)})
        self.assertEqual(rows[2].upper, 0)
        self.assertAlmostEqual(rows[1].lower, 6.35723, places=4)
        self.assertAlmostEqual(rows[1].upper, 13.64277, places=4)

    def test_tied_means_and_noisy_alternative(self):
        from .final import Sample
        from .quality import finalist_losses

        rows = finalist_losses(
            {
                1: Sample(10000, 100, 0.1),
                2: Sample(10000, 100, 0.1),
                3: Sample(10000, 90, 8),
            }
        )
        self.assertTrue(all(b.lower == 0 for b in rows.values()))
        self.assertGreater(rows[1].upper, 10)
        self.assertEqual(rows[1], rows[2])
        with self.assertRaises(ValueError):
            finalist_losses({1: Sample(10000, 100, 0.1)})


class SlotGains(TestCase):
    def test_sparse_grid(self):
        from .quality import slot_gains

        rows = {0: (1, 1), 1: (2, 1), 2: (1, 2), 3: (3, 1)}
        a = sample("model", {0: 100, 1: 200, 2: 200, 3: 300})
        b = sample("reference", {0: 50, 1: 100, 2: 50, 3: 150})
        self.assertEqual(slot_gains(a, b, rows, 0), (3, Errors(0, 0, 0)))
        self.assertEqual(slot_gains(a, b, rows, 1), (1, Errors(100, 100, 100)))
        for broken in [
            dict(rows, **{"extra": (0, 0)}),
            {**rows, 2: (1, 1)},
            {**rows, 2: (1,)},
        ]:
            with self.assertRaises(ValueError):
                slot_gains(a, b, broken, 0)
        with self.assertRaises(ValueError):
            slot_gains(a, b, rows, 2)


class RetentionTests(TestCase):
    def cohort(self, hits, misses, ties):
        from dataclasses import replace

        a = sample("model", {0: 100, 1: 110})
        b = sample("reference", {0: 100, 1: 110})
        row = measure(a, b, 0)
        return list(
            enumerate(
                [row] * hits
                + [replace(row, retained=False)] * misses
                + [replace(row, retained=None)] * ties
            )
        )

    def test_exact_conditional_interval(self):
        from .quality import retention

        data = self.cohort(2, 1, 4)
        self.assertIsNone(retention(data).interval95)
        r = retention(data, independent=True)
        self.assertEqual((r.hits, r.misses, r.ties, r.resolved), (2, 1, 4, 3))
        self.assertAlmostEqual(r.interval95[0], 0.094299324)
        self.assertAlmostEqual(r.interval95[1], 0.975 ** (1 / 3))
        self.assertIsNone(retention(self.cohort(0, 0, 3), independent=True).interval95)
        with self.assertRaises(ValueError):
            retention(data + data)
        with self.assertRaises(ValueError):
            retention([])

    def test_no_misses_does_not_establish_target_from_small_samples(self):
        from .quality import retention

        for n in (3, 367, 368):
            low, high = retention(self.cohort(n, 0, 0), independent=True).interval95
            self.assertEqual(low >= 0.99, n >= 368)
            self.assertEqual(high, 1.0)
        self.assertEqual(
            retention(self.cohort(0, 5, 0), independent=True).interval95[0], 0.0
        )
