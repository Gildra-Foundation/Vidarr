from types import SimpleNamespace
from unittest import TestCase

from .fury90_basket_guard import winner
from .fury90_basket_guard_report import results


class Guard(TestCase):
    def test_decide_on_live_measurements_only(self):
        plans = {k: SimpleNamespace(cost=k) for k in range(1, 9)}
        previous = {k: plans[k] for k in range(1, 6)}
        subset = {k: plans[k] for k in range(1, 8)}

        def sample(k, boost):
            values = {(): {"dps": 100}, **{i: {"dps": 100 + i} for i in plans}}
            values[k] = {"dps": 100 + boost}
            return values

        live = sample(6, 12)
        a, b, combined = results(
            plans, subset, previous, live, sample(1, 10), sample(8, 15)
        )
        self.assertTrue(a["hit"])
        self.assertFalse(b["hit"])
        self.assertEqual(a["price"], 6)
        self.assertAlmostEqual(a["chosen_loss_pp"], 4)
        self.assertAlmostEqual(b["chosen_loss_pp"], 9)
        self.assertEqual(combined["price"], 6)
        self.assertEqual(combined["original_price"], 5)
        self.assertAlmostEqual(combined["shortlist_loss_pp"], 4.5)
        self.assertEqual(winner(plans, sample((), 8)), ())
