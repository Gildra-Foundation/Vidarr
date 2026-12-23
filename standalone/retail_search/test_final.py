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
