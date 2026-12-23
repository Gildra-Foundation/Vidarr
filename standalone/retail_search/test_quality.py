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
