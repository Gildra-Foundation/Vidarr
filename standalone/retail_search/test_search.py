from unittest import TestCase
from .search import search, Unsupported


def simulate(k, n, seed):
    return dict(dps=100 + k, se=1, n=n, seed=seed)


def run(score, keys=range(8)):
    return search(
        keys, score, simulate, seed=100, budgets=(100,), reference_n=20, workers=2
    )


class TestSearch(TestCase):
    def test_shortlist(self):
        r = run(lambda ks: [dict(dps=100 - k, se=0, n=100) for k in ks])
        self.assertEqual(r["final"]["shortlist"], list(range(5)))
        self.assertEqual(r["final"]["winner"], 4)
        self.assertFalse(r["final"]["resolved"])

    def test_fallback(self):
        def bad(keys):
            raise Unsupported()

        for score in [None, bad]:
            r = run(score)
            self.assertEqual(r["method"], "reference")
            self.assertEqual(r["final"]["winner"], 7)
            self.assertEqual(len(r["scores"]), 8)
            self.assertEqual(r["final"]["rounds"][0]["batches"][0]["seed"], 108)

    def test_incomplete_or_invalid_screen(self):
        for rows in [[], [dict(dps=float("nan"), n=10, se=0)]]:
            with self.assertRaises(ValueError):
                run(lambda _: rows, [1])
        self.assertEqual(run(None, [1, 2])["final"]["shortlist"], [2, 1])

    def test_split_final_after_screen(self):
        from .audit import audit

        r = search(
            [1, 2],
            None,
            simulate,
            seed=100,
            budgets=(1000,),
            reference_n=20,
            workers=2,
            split=True,
        )
        self.assertEqual(len(r["final"]["rounds"][0]["batches"]), 4)
        audit(r["final"], (1000,), 102, split=True)

    def test_analytic_screen_still_verifies_five(self):
        row = dict(dps=100, se=0, n=0, analytic=True)
        result = run(lambda keys: [dict(row, dps=100 + k) for k in keys])
        self.assertEqual(result["final"]["shortlist"], [7, 6, 5, 4, 3])
        self.assertEqual(len(result["final"]["rounds"][0]["batches"]), 5)
        for invalid in [
            dict(row, seed=10),
            dict(row, se=1),
            dict(row, n=20),
            dict(row, analytic=False),
            dict(dps=1, se=0, n=0),
        ]:
            with self.assertRaises(ValueError):
                run(lambda _: [invalid], [1])

    def test_baseline_never_uses_a_purchase_slot(self):
        def rank(keys):
            return [dict(dps=100 - k, se=0, n=100) for k in keys]

        for count in (1, 3, 7):
            r = search(
                range(count + 1),
                rank,
                simulate,
                seed=10,
                budgets=(50,),
                reference_n=20,
                workers=2,
                baseline=0,
            )
            purchases = list(range(1, min(5, count) + 1))
            self.assertEqual(r["final"]["shortlist"], purchases)
            self.assertEqual(list(r["final"]["scores"]), purchases + [0])
