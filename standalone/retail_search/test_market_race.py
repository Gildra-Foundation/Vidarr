from unittest import TestCase
from .market_race import choose, contenders


class RaceTests(TestCase):
    def test_baseline_outside_five_and_inclusive_margin(self):
        tokens = list("abcdef")
        values = dict(zip(tokens, [100, 101, 99, 98, 97, 96]))
        self.assertEqual(contenders(tokens, values, 1), [0, 1])
        self.assertEqual(contenders(tokens, values, 0.9), [1])
        values["f"] = 101
        self.assertEqual(
            choose(contenders(tokens, values, 0), tokens, [0, 3, 4, 5, 6, 2], values), 5
        )

    def test_ties_keep_owned_and_invalid_samples_fail(self):
        self.assertEqual(choose([0, 1], ["a", "b"], [0, 1], dict(a=20, b=20)), 0)
        for invalid in [0, float("nan"), float("inf"), -1]:
            with self.assertRaises(ValueError):
                contenders(["a"], dict(a=invalid), 1)
