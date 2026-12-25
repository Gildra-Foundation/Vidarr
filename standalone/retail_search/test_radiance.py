import unittest

from .radiance import validate


class RadianceTest(unittest.TestCase):
    def test_driver_is_not_a_proc(self):
        deck = {
            "id": 219672,
            "ilevel": 80,
            "unknown_bonus_count": 0,
            "gildra_item_spells_v1": [463108, 1, 0, -1, -1],
            "gildra_item_handlers_v1": [454559, 0, 0, 0],
            "unique_equipped": True,
        }
        actor = {"gear": {"trinket2": deck}, "buffs": []}
        self.assertEqual(validate(actor, "trinket2"), 0)
        with self.assertRaises(ValueError):
            validate(actor, None)
        actor["buffs"].append({"spell": 454785, "uptime": 35})
        self.assertEqual(validate(actor, "trinket2"), 35)
        deck["unknown_bonus_count"] = 1
        with self.assertRaises(ValueError):
            validate(actor, "trinket2")
