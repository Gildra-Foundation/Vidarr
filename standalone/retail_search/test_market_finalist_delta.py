from unittest import TestCase
from .market_finalist_delta import decision


class Decisions(TestCase):
    def test_exact_tie_keeps_original_gear(self):
        self.assertEqual(
            decision("base", ["a"], [{"total": 50}], lambda _: 100), (100, 0, "base", 0)
        )

    def test_cheapest_winner_and_one_based_rank(self):
        self.assertEqual(
            decision(
                "base",
                ["a", "b"],
                [{"total": 50}, {"total": 25}],
                lambda key: 100 if key == "base" else 105,
            ),
            (105, 25, "b", 2),
        )

    def test_partial_run_raises(self):
        with self.assertRaises(ValueError):
            decision("base", ["a"], [], lambda _: 100)
