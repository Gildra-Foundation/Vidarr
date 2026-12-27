from types import SimpleNamespace
from unittest import TestCase

from .fury90_basket_repeat import report
from .fury90_refine_check import compare

S = ("EU", 1925)


class BasketHoldout(TestCase):
    def setUp(self):
        self.plans = {k: SimpleNamespace(cost=k) for k in range(1, 8)}
        self.scores = {(): {"dps": 100}, **{k: {"dps": 100 + k} for k in self.plans}}
        self.prior = {S: {k: k for k in range(1, 6)}}
        self.shortlists = {S: {k: self.plans[k] for k in range(1, 6)}}
        self.ranks = {
            (S, k): {
                name + "_rank": k if k <= 5 else ""
                for name in ("hybrid", "native", "new")
            }
            for k in self.plans
        }

    def test_compare_on_expanding_final_pool(self):
        search = SimpleNamespace(groups={S: self.plans}, finalists=self.shortlists)
        new = {S: {k: self.plans[k] for k in range(3, 8)}}
        (result,) = compare(search, self.prior, new, self.scores)
        self.assertEqual(result["changed"], 2)
        self.assertEqual(result["prior_in_200"], 1)
        self.assertEqual(result["best_in_200"], 0)
        self.assertEqual(result["best_in_1000"], 1)
        self.assertAlmostEqual(result["loss_200_pp"], 2)

    def test_new_ranking_against_same_subset_and_fixed_decision(self):
        second = {**self.scores, 1: {"dps": 110}}
        initial, repeat, combined, *_ = list(
            report({S: self.plans}, self.ranks, self.scores, second)
        )
        self.assertFalse(initial["hit"])
        self.assertTrue(repeat["hit"])
        self.assertFalse(repeat["unchanged"])
        self.assertAlmostEqual(repeat["first_choice_loss_pp"], 5)
        self.assertFalse(combined["hit"])
        self.assertAlmostEqual(combined["loss_pp"], 1.5)

    def test_retain_equipped_on_tie(self):
        tied = {**self.scores, (): {"dps": 107}}
        for r in report({S: self.plans}, self.ranks, tied, tied):
            self.assertTrue(r["hit"])
            self.assertEqual(r["leader_copper"], 0)
