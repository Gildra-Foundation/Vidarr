import unittest

from .ring_upgrades import check_gear, group_requests


class RingRequestTests(unittest.TestCase):
    def test_only_identical_native_edits_share_one_call(self):
        def variant(reagent, stat=49):
            return dict(
                level=165,
                change=dict(
                    itemId=240947,
                    modifiers=[dict(type=29, value=stat), dict(type=42, value=reagent)],
                ),
            )

        variants = dict(a=variant(21), b=variant(24), c=variant(21, 32))
        a = dict(variant="a", gem=0, enchant=0)
        b = dict(a, variant="b")
        cases = dict(
            control=[None, None],
            first=[a, None],
            copy=[b, None],
            other=[None, a],
            stat=[dict(a, variant="c"), None],
            gem=[dict(a, gem=115803), None],
            enchant=[dict(a, enchant=8020), None],
        )
        groups = group_requests(cases, variants, cases)
        self.assertEqual(len(groups), 6)
        self.assertIn(["first", "copy"], groups.values())
        gear = dict(
            finger1=dict(
                id=240947,
                ilevel=165,
                inventory_type=11,
                gildra_no_item_effects=True,
                encoded_item="host,id=240947",
            )
        )
        check_gear(gear, cases["first"], variants, "first")
        variants["b"]["level"] = 170
        with self.assertRaises(ValueError):
            check_gear(gear, cases["copy"], variants, "copy")
        with self.assertRaises(ValueError):
            check_gear(gear, cases["gem"], variants, "gem")
