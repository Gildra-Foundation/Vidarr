import unittest

from .fury90_combat import control, equipped, archive


class ArchiveCombat(unittest.TestCase):
    def test_oils_and_exact_gear_before_raid_consumables(self):
        for armory, ratings in (
            (False, [751, 707, 996, 309]),
            (True, [599, 976, 1009, 181]),
        ):
            _, gear = control(armory=armory)
            self.assertEqual(
                list(
                    map(
                        sum, zip(*(item.ratings for item in gear.values()), strict=True)
                    )
                ),
                ratings,
            )
            self.assertEqual(sum(item.strength for item in gear.values()), 1766)
            self.assertEqual(sum(item.armor for item in gear.values()), 2167)

    def test_unmatched_enchantment_is_rejected(self):
        _, items, _ = archive()
        items["off_hand"]["enchantments"][0]["enchantment_id"] = 8041
        with self.assertRaises(ValueError):
            equipped(items)
