from unittest import TestCase
from .market_repeat_report import summarize


class Repeats(TestCase):
    def test_baseline_and_pair_validation(self):
        row = dict(
            profile="a",
            realm="1",
            first_delta_pp="2",
            repeat_base="100",
            original_choice="90",
            revised_choice="103",
            repeat_delta_pp="3",
        )
        expected = {("a", 1): 2.0}
        self.assertEqual(summarize([row], expected), {("a", 1): 3.0})
        for rows in [
            [],
            [row, row],
            [dict(row, first_delta_pp="1")],
            [dict(row, repeat_base="nan")],
            [dict(row, repeat_delta_pp="13")],
        ]:
            with self.assertRaises(ValueError):
                summarize(rows, expected)
