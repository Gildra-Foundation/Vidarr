import unittest
from dataclasses import replace
from .fury90_inputs import BUDGET, OIL, Placement, quote, static, placements


class Market(unittest.TestCase):
    def test_equipment(self):
        main = Placement(
            "MAIN_HAND",
            "a",
            "cmd",
            20,
            ((3, 1), (7, 2)),
            dict(itemId=1, uniqueEquipped=False),
            None,
        )
        off = replace(main, slot="OFF_HAND")
        self.assertEqual(
            quote([], [main, off]),
            (10, (("MAIN_HAND", "a", 1, 3), ("OFF_HAND", "a", 2, 7))),
        )
        self.assertIsNone(quote([], [main, main]))
        self.assertIsNone(quote([], [main, replace(off, lots=((3, 1),))]))
        self.assertIsNone(quote([], [main, replace(off, lots=((BUDGET, 2),))]))
        for data in [
            dict(uniqueEquipped=True),
            dict(limitCategoryId=12, limitQuantity=1),
        ]:
            special = replace(main, equip=main.equip | data)
            self.assertIsNone(quote([], [special, replace(special, slot="OFF_HAND")]))
            self.assertIsNone(
                quote([dict(special.equip, slotType="OFF_HAND")], [special])
            )

    def test_projection(self):
        stats = [0] * 46
        stats[0] = 10
        stats[27:31] = [19, 31, 9, 2]
        stats[36] = 60
        item = dict(
            gildra_no_item_effects=True,
            set_id=0,
            unknown_bonus_count=0,
            redirected_stats_known=True,
            content_tuning_known=True,
            gildra_applied_stats_v1=stats,
            item_class=2,
            id=5,
            gildra_weapon=dict(speedSeconds=2.6, minDamage=1, maxDamage=4, dps=0.96),
        )
        w = static(item, "OFF_HAND")
        self.assertEqual(w.weapon, (0.96, 2600, 2.5))
        self.assertEqual(w.ratings, (19 + OIL, 31 + OIL, 9, 2))
        self.assertEqual((w.strength, w.armor), (10, 60))
        for edit in [
            dict(gildra_weapon=None),
            dict(gildra_no_item_effects=False),
            dict(set_id=123),
            dict(gildra_item_spells_v1=[1]),
            dict(unknown_bonus_count=1),
        ]:
            self.assertIsNone(static(item | edit, "MAIN_HAND"))

    def test_slots(self):
        data = dict(
            slots=["FINGER_1", "FINGER_2"],
            change=dict(
                itemId=77, slot="finger1", contextId=0, bonusIds=[9, 2], modifiers=[]
            ),
        )
        keys = list(placements(data))
        self.assertTrue(keys[0][1].startswith("finger1="))
        self.assertIn("bonus_id=9/2", keys[1][1])
