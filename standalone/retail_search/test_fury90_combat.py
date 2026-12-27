import unittest

from .fury90_combat import control, equipped, line, archive


class ArchiveCombat(unittest.TestCase):
    def test_oils_and_exact_gear_before_raid_consumables(self):
        for armory, ratings in (
            (False, [751, 707, 996, 309]),
            (True, [599, 976, 1009, 181]),
        ):
            _, gear = control(armory=armory)
            values = list(map(float, line(gear, {}).split()))
            self.assertEqual(len(values), 31)
            self.assertEqual(values[:4], ratings)
            self.assertEqual(values[4] + values[8] + values[12], 1766)
            self.assertEqual(values[13], 2167)
            self.assertEqual(values[22:], [0, 318, 334, 0, 0, 0, 0, 321, 7983])

    def test_retained_hosts_are_independent(self):
        _, gear = control()
        swaps = {"TRINKET_2": gear["BACK"], "OFF_HAND": gear["MAIN_HAND"]}
        self.assertEqual(
            line(gear, swaps).split()[22:], "0 0 334 0 0 0 0 321 0".split()
        )
        self.assertEqual(line(gear, {}, keeper=False).split()[-2:], ["0", "7983"])
        with self.assertRaises(ValueError):
            line(gear, {"OFF_HAND": gear["BACK"]})

    def test_unmatched_enchantment_is_rejected(self):
        _, items, _ = archive()
        items["off_hand"]["enchantments"][0]["enchantment_id"] = 8041
        with self.assertRaises(ValueError):
            equipped(items)
