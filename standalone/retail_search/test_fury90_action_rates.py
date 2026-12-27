from unittest import TestCase

from .fury90_action_rates import components


class SpellRates(TestCase):
    def test_irregular_children_and_separate_ticks(self):
        def event(count, dmg):
            return dict(count=dict(mean=count), fight_actual_amount=dict(mean=dmg))

        rates = dict(hit=event(2, 20), crit=event(1, 21), miss=event(1, 0))
        action = dict(
            id=4,
            name="test",
            direct_results=rates,
            tick_results=rates,
            actual_amount=dict(mean=82),
        )
        rows = list(components([dict(children=[action])]))
        self.assertEqual([r[2] for r in rows], ["direct", "tick"])
        for *_, r, p, h, c in rows:
            self.assertAlmostEqual(r * ((1 - p) * h + p * c), 41 / 120)
        action["actual_amount"]["mean"] += 1
        with self.assertRaises(ValueError):
            list(components([action]))
