import json
import unittest

from inventory import OUTPUT, proto_enum


class CoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.coverage = json.loads(OUTPUT.read_text())

    def test_every_class_has_a_damage_profile(self):
        classes = self.coverage["classes"]
        self.assertEqual(set(classes), {
            "Druid", "Hunter", "Mage", "Paladin", "Priest", "Rogue", "Shaman", "Warlock", "Warrior"
        })
        for name, row in classes.items():
            with self.subTest(name=name):
                self.assertTrue(any(spec["role"] == "dps" for spec in row["specs"].values()))
                self.assertTrue(row["races"] and row["armor"] and row["weapons"])

    def test_paladin_routes_and_variants(self):
        specs = self.coverage["classes"]["Paladin"]["specs"]
        self.assertEqual(specs["paladin-retribution"]["engine"], "paladin")
        self.assertIn("shockadin", specs["paladin-retribution"]["variants"])
        self.assertEqual(specs["paladin-holy"]["engine"], "spec")

    def test_distinct_hands_and_class_equipment_rules(self):
        slots = self.coverage["slots"]
        self.assertEqual(len(slots), 17)
        self.assertNotEqual(slots["Main Hand"], slots["Off Hand"])
        self.assertIn("Finger 1", slots)
        self.assertIn("Finger 2", slots)
        classes = self.coverage["classes"]
        self.assertEqual(classes["Mage"]["armor"], ["Cloth"])
        self.assertFalse(classes["Mage"]["dualWield"])
        self.assertTrue(classes["Rogue"]["dualWield"])

    def test_market_units_do_not_collapse_to_engine_percentages(self):
        stats = self.coverage["marketStatIndices"]
        self.assertEqual(set(stats.values()), set(range(39)))
        self.assertIn("StatHitRating", stats)
        self.assertIn("meleeHit", self.coverage["engineInputStatKeys"])
        self.assertIn("PseudoStatOffHandHitPercent", self.coverage["marketPseudoStatIndices"])
        for bad in ["", "enum Stat {\nStatF = 1;\nStatG = 1;\n}"]:
            with self.assertRaises(ValueError):
                proto_enum(bad, "Stat")
