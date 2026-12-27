import unittest

from .fury81_confirm import finalists, validate
from .fury81_probe import command, profile
from .fury81_screen import commands


class Thane(unittest.TestCase):
    def test_exact_profile_and_unsorted_bonuses(self):
        self.assertIn("level=81\nrace=blood_elf\nspec=fury", profile())
        self.assertEqual(
            command(
                dict(itemId=1, bonusIds=[3, 2, 3], modifiers=[dict(type=9, value=81)]),
                "trinket2",
            ),
            "trinket2=,id=1,source=local,drop_level=81,bonus_id=3/2/3",
        )

    def test_confirmations_preserve_other_slots(self):
        base = dict(gear={"head": dict(id=1)}, consumes=dict(food="x"))
        validate(dict(parts=[]), base, base, {})
        with self.assertRaisesRegex(ValueError, "consumables"):
            validate(dict(parts=[]), dict(base, consumes={}), base, {})
        with self.assertRaisesRegex(ValueError, "unintended"):
            validate(dict(parts=[]), dict(base, gear={"head": dict(id=2)}), base, {})
        with self.assertRaisesRegex(ValueError, "missing slot"):
            validate(dict(parts=[dict(slot="wrist")]), base, base, {})

    def test_coverage_and_cheapest_equivalent(self):
        rows = [
            dict(parts=[dict(slot="head", change=dict(itemId=i))], cost=20)
            for i in range(1, 7)
        ]
        scores = [
            dict(commands=commands(row), n=20, seed=208451, base=100, dps=i + 1)
            for i, row in enumerate(rows)
        ]
        cheaper = dict(rows[-1], cost=10)
        markets = [dict(rows=rows + [cheaper])]
        [(market, picks)] = list(finalists(markets, scores))
        self.assertEqual(len(picks), 5)
        self.assertEqual(picks[0], cheaper)
        self.assertEqual(len(market["rows"]), 7)
        for broken in (
            scores[:-1],
            scores + scores[:1],
            scores[:-1] + [dict(scores[-1], n=10)],
        ):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                list(finalists(markets, broken))
