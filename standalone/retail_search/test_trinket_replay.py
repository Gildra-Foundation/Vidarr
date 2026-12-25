import unittest

from .trinket_replay import group_loadouts


class TrinketGrouping(unittest.TestCase):
    def test_native_arguments_keep_slots_bonus_tuning_and_crafted_stats(self):
        def variant(**extra):
            return dict(change=dict(itemId=245752, **extra))

        variants = dict(
            a=variant(),
            b=variant(modifiers=[dict(type=42, value=310)]),
            c=variant(bonusIds=[13760]),
            d=variant(modifiers=[dict(type=28, value=3615)]),
            e=variant(modifiers=[dict(type=29, value=32)]),
        )
        keys = ["+", "a+", "b+", "+a", "a+c", "b+c", "c+a", "d+", "e+"]
        groups = group_loadouts(keys, variants)
        self.assertEqual(len(groups), 7)
        self.assertIn(["a+", "b+"], groups.values())
        self.assertIn(["a+c", "b+c"], groups.values())
        self.assertEqual(groups[()], ["+"])
        self.assertCountEqual([k for group in groups.values() for k in group], keys)

    def test_unknown_modifiers_cannot_disappear_in_a_cache_hit(self):
        with self.assertRaisesRegex(ValueError, "unverified modifier"):
            group_loadouts(
                ["a+", "b+"],
                {
                    "a": dict(change=dict(itemId=1)),
                    "b": dict(change=dict(itemId=1, modifiers=[dict(type=60, value=2)])),
                },
            )
