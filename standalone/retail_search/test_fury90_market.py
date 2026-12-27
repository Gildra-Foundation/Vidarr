import unittest

from .fury90_market_join import compatible, owned


class SlayerMarket(unittest.TestCase):
    def test_exact_owned_slots(self):
        items = owned(False)
        self.assertEqual(len(items), 16)
        self.assertEqual(items["NECK"], [273781, 295])
        self.assertEqual(items["OFF_HAND"], [268214, 321])

    def test_m69_join_requires_conversion_and_all_stats(self):
        item = dict(
            ilevel=123,
            required_level=90,
            quality=3,
            item_class=4,
            item_subclass=0,
            inventory_type=11,
            socket_bonus_id=1,
            gildra_applied_stats_v1=[0] * 46,
            unique_equipped=True,
            set_id=0,
            required_profession_id=0,
            required_profession_rank=0,
            socket_colors=[7, 0, 0],
        )
        row = (
            ["72", "snapshot", "key", "stats", 123, 90, 3, 4, 0, 11, 1]
            + [0] * 46
            + ["gear", 1, 0, 0, 0, 14, 0, 0, 1]
        )
        self.assertTrue(compatible(row, item))
        for i in [4, 27, 56, 58, 62, 65]:
            alternate = row.copy()
            alternate[i] += 1
            self.assertFalse(compatible(alternate, item))

    def test_no_inferred_dps_for_hidden_weapon(self):
        item = dict(
            ilevel=1,
            required_level=1,
            quality=2,
            item_class=2,
            item_subclass=1,
            inventory_type=17,
            socket_bonus_id=0,
            gildra_applied_stats_v1=[0] * 46,
            unique_equipped=False,
            set_id=0,
            required_profession_id=0,
            required_profession_rank=0,
            socket_colors=[0, 0, 0],
        )
        row = (
            ["72", "snapshot", "key", "stats", 1, 1, 2, 2, 1, 17, 0]
            + [0] * 46
            + [0, 0, 3.6, 0, 0.12, "gear", 0, 0, 0, 0, 0, 0, 0, 0]
        )
        self.assertFalse(compatible(row, item))
        item["gildra_weapon"] = dict(
            minDamage=0, maxDamage=0, speedSeconds=3.6, dps=0.12
        )
        self.assertTrue(compatible(row, item))
        row[61] = 0
        self.assertFalse(compatible(row, item))
