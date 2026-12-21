import unittest
from unittest.mock import patch

import native_trueaim as gloves


class TrueaimTests(unittest.TestCase):
    def test_exact_domain(self):
        rows = gloves.measurements()
        self.assertEqual(set(rows),{gloves.HUNTER,gloves.SHAMAN})
        for row in rows.values():
            self.assertEqual(row["melee"],0)
            self.assertEqual(row["iterations"],750)
            self.assertEqual(row["after"],row["restored"])
            self.assertEqual(row["samples"],row["cross"])

    def test_hunter_uses_ranged_damage(self):
        row = gloves.measurements()[gloves.HUNTER]
        self.assertGreater(row["ranged"],0)
        self.assertEqual(row["stats"],dict(armor=218,rangedHit=3,rangedDamage=1))
        self.assertNotEqual(row["legacyDps"],row["dps"])

    def test_shaman_does_not_fire(self):
        row = gloves.measurements()[gloves.SHAMAN]
        self.assertEqual(row["ranged"],0)
        self.assertEqual(row["stats"],dict(armor=218,rangedHit=3))
        self.assertEqual(row["dps"],row["baseline"])

    def test_invalid_loadouts(self):
        for spec,gear in (("warrior-fury",{"hands":13255}),("paladin-retribution",{"hands":13255}),
                          (gloves.HUNTER,{}),(gloves.SHAMAN,{"hands":13253})):
            with self.assertRaisesRegex(ValueError,"placement"):
                gloves.project(None,spec,gear)

    def test_changed_profile(self):
        with self.assertRaisesRegex(ValueError,"profile"):
            gloves.checked_row(None,gloves.HUNTER,"spec",{"hands":13255},"hands",{},{})

    def test_corrupted_measurements(self):
        gloves.measurements.cache_clear()
        with patch.object(gloves,"SHA256","invalid"),self.assertRaisesRegex(ValueError,"measurements"):
            gloves.measurements()
