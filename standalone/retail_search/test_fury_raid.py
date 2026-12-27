import unittest
from .fury_raid import CONSUMABLES, RAID, scenarios


class RaidControls(unittest.TestCase):
    def test_isolated_switches_preserve_default_reference(self):
        rows = list(scenarios())
        settings = dict(rows)
        self.assertEqual(len(settings), len(rows))
        self.assertEqual(rows[0], ("native", ()))
        self.assertEqual(len(RAID), 12)
        for key in RAID:
            self.assertEqual(settings[key], (f"override.{key}=0",))
        for key in CONSUMABLES:
            self.assertEqual(settings[key], (f"{key}=disabled",))

    def test_combined_controls_keep_weapon_oils(self):
        settings = dict(scenarios())
        self.assertEqual(settings["no_raid"], ("optimal_raid=0",))
        self.assertCountEqual(
            settings["no_raid_or_consumables"],
            (
                "optimal_raid=0",
                "food=disabled",
                "flask=disabled",
                "potion=disabled",
                "augmentation=disabled",
            ),
        )
