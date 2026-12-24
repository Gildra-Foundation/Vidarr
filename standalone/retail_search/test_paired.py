import copy
import json
from unittest import TestCase

from .paired import critical, verify
from .search import search
from .audit import audit


def sample(key, n, seed):
    # Same large movement in each row, plus a small candidate-specific residual.
    return dict(
        seed=seed,
        n=n,
        dps=1000 + 100 * (seed % 3) + key * (2 + 0.05 * (seed % 2)),
        se=25.0,
    )


class Paired(TestCase):
    def test_concurrency_preserves_all_batches_and_decisions(self):
        def run(workers):
            result = verify(range(5), sample, (80, 160), 10, 10, workers=workers)
            audit(result, (80, 160), 10, paired_block=10)
            del result["seconds"]
            return result

        self.assertEqual(run(1), run(8))
        for workers in (True, 0, -1, None, 1.5):
            with self.assertRaises(ValueError):
                run(workers)

    def test_thresholds(self):
        self.assertAlmostEqual(critical(7, 1), 3.4994833, places=6)
        self.assertAlmostEqual(critical(8, 1), 3.3553873, places=6)
        self.assertGreater(critical(7, 50), critical(7, 1))

    def test_search_and_replay(self):
        r = search(
            range(10),
            lambda keys: [dict(dps=20 - k, n=10, se=1) for k in keys],
            sample,
            seed=10,
            budgets=(80, 160),
            reference_n=100,
            workers=4,
            paired_block=10,
        )
        f = r["final"]
        self.assertEqual(f["shortlist"], list(range(5)))
        self.assertEqual((f["winner"], f["resolved"], f["fights"]), (4, True, 400))
        for key in range(5):
            self.assertEqual(
                [x["seed"] for x in f["rounds"][0]["batches"] if x["key"] == key],
                list(range(20, 28)),
            )
        audit(json.loads(json.dumps(f)), (80, 160), 20, paired_block=10)
        with self.assertRaises(ValueError):
            audit(f, (80, 160), 20)
        for field in ("seed", "key", "dps", "se", "n"):
            changed = copy.deepcopy(f)
            changed["rounds"][0]["batches"][0][field] += 1
            with self.assertRaises(ValueError):
                audit(changed, (80, 160), 20, paired_block=10)

    def test_only_survivors_and_leader_change(self):
        def simulate(key, n, seed):
            row = sample(key, n, seed)
            row["dps"] = (
                100
                + (seed % 2 * 4 - 1 if seed < 18 else -10 + seed % 2) * (key == 1)
                - (60 + seed % 2) * (key == 2)
            )
            return row

        f = verify([0, 1, 2], simulate, (80, 320), 10, 10)
        self.assertEqual([r["leader"] for r in f["rounds"]], [1, 0])
        self.assertEqual(f["rounds"][0]["remaining"], [0, 1])
        self.assertEqual(f["remaining"], [0])
        self.assertEqual(f["fights"], 720)
        audit(f, (80, 320), 10, paired_block=10)

    def test_degenerate_differences_stay_open(self):
        f = verify([1, 0], lambda k, n, s: sample(0, n, s), (80, 160), 30, 10)
        self.assertFalse(f["resolved"])
        self.assertEqual(f["remaining"], [1, 0])
        self.assertEqual(f["fights"], 320)

    def test_invalid_blocks(self):
        for limits in ((), (70,), (81,), (80, 80)):
            with self.assertRaises(ValueError):
                verify([1, 2], sample, limits, 1, 10)
        with self.assertRaises(ValueError):
            verify([1, 2], lambda k, n, s: sample(k, n, s + 1), (80,), 1, 10)
