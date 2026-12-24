from math import sqrt
from statistics import mean, stdev
from unittest import TestCase
from retail_search.final import Sample, verify


def row(n, seed, dps=100, se=1):
    return dict(n=n, seed=seed, dps=dps, se=se)


class TestFinal(TestCase):
    def test_pooling(self):
        self.assertAlmostEqual(Sample.from_simc(3, 6, sqrt(2)).se, sqrt(3))
        a, b = [3, 9, 6], [1, 3, 7, 9, 11]

        def sample(x):
            return Sample(len(x), mean(x), stdev(x) / sqrt(len(x)))

        actual = sample(a).merge(sample(b))
        self.assertAlmostEqual(actual.se, sample(a + b).se)
        self.assertAlmostEqual(actual.dps, mean(a + b))

    def test_clear(self):
        run = verify(
            "abcde",
            lambda k, n, s: row(n, s, 150 if k == "b" else 100),
            (250, 750, 2500),
            10,
        )
        self.assertEqual(
            (run["winner"], run["fights"], run["resolved"]), ("b", 1250, True)
        )
        self.assertAlmostEqual(run["z"], 3.5879, places=3)
        self.assertEqual(set(run["scores"]), set("abcde"))

    def test_close_pair(self):
        run = verify(
            "abcde",
            lambda k, n, s: row(n, s, 101 if k == "c" else 100 if k == "d" else 10),
            (250, 750, 2500),
            10,
        )
        self.assertFalse(run["resolved"])
        self.assertEqual(run["remaining"], ["c", "d"])
        self.assertEqual(run["fights"], 5750)
        seeds = [x["seed"] for r in run["rounds"] for x in r["batches"]]
        self.assertEqual(len(seeds), len(set(seeds)))

    def test_reversal_and_tie(self):
        run = verify(
            "ba",
            lambda k, n, s: row(n, s, 100 if k == "b" else 99 if n == 250 else 104),
            (250, 750, 2500),
            10,
        )
        self.assertEqual(run["winner"], "a")
        self.assertEqual(
            verify("ba", lambda k, n, s: row(n, s), (50,), 1)["winner"], "b"
        )

    def test_fail_closed(self):
        for keys, budgets in [
            ("", (50,)),
            ("aa", (50,)),
            ("abcdef", (50,)),
            ("a", (1,)),
            ("a", (100, 101)),
            ("a", ()),
        ]:
            with self.assertRaises(ValueError):
                verify(keys, None, budgets, 1)
        for result in [
            row(3, 1),
            row(10, 2),
            row(10, 1, se=float("nan")),
            row(10, 1, dps=0),
        ]:
            with self.assertRaises(ValueError):
                verify("a", lambda *args: result, (10,), 1)

    def test_audit_rejects_repeated_seed_and_changed_winner(self):
        from retail_search.audit import audit

        run = verify("abc", lambda k, n, s: row(n, s), (10, 100), 1)
        audit(run, (10, 100), 1)
        run["winner"] = "c"
        with self.assertRaises(ValueError):
            audit(run, (10, 100), 1)
        run["winner"] = "a"
        run["rounds"][1]["batches"][0]["seed"] = 1
        with self.assertRaises(ValueError):
            audit(run, (10, 100), 1)

    def test_split_preserves_budgets_and_replays_odd_samples(self):
        from retail_search.audit import audit

        def sample(k, n, s):
            return row(n, s, 100 if k in "bd" else 10)

        limits = (500, 2001, 10000)
        run = verify("abcde", sample, limits, 1, split=True)
        self.assertEqual([len(r["batches"]) for r in run["rounds"]], [5, 4, 4])
        self.assertEqual(
            [b["n"] for b in run["rounds"][1]["batches"]], [751, 751, 750, 750]
        )
        self.assertEqual(run["remaining"], ["b", "d"])
        self.assertEqual(run["fights"], 21500)
        self.assertEqual(run["scores"]["b"]["n"], 10000)
        self.assertEqual(run["z"], verify("abcde", sample, limits, 1)["z"])
        audit(run, limits, 1, split=True)
        with self.assertRaises(ValueError):
            audit(run, limits, 1)
        run["rounds"][2]["batches"][3]["n"] -= 1
        with self.assertRaises(ValueError):
            audit(run, limits, 1, split=True)

    def test_split_seed_range_and_failure(self):
        for size in range(1, 6):
            run = verify(
                range(size), lambda k, n, s: row(n, s), (501, 2501), 10, split=True
            )
            seeds = [b["seed"] for r in run["rounds"] for b in r["batches"]]
            self.assertEqual(len(seeds), len(set(seeds)))
            self.assertTrue(all(10 <= s < 20 for s in seeds))
        with self.assertRaises(ValueError):
            verify(
                "ab",
                lambda k, n, s: row(n, s if s != 13 else 12),
                (2000,),
                10,
                split=True,
            )

    def test_baseline_outside_shortlist(self):
        from .audit import audit

        for split in (True, False):
            calls = []

            def simulate(key, n, seed):
                calls.append(seed)
                return row(n, seed, 100 if key != 0 or seed < 16 else 125)

            result = verify(
                [1, 2, 3, 4, 5], simulate, (100, 1100), 10, baseline=0, split=split
            )
            self.assertEqual(len(set(calls)), 12)
            self.assertEqual(result["winner"], 0)
            self.assertEqual(result["shortlist"], [1, 2, 3, 4, 5])
            audit(result, (100, 1100), 10, split=split, baseline=0)
            with self.assertRaises(ValueError):
                audit(result, (100, 1100), 10, split=split)
        result = verify([0, 1], lambda k, n, s: row(n, s), (100,), 10, baseline=0)
        self.assertEqual(result["fights"], 200)
