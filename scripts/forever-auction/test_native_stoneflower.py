import unittest
from unittest.mock import patch

import native_stoneflower as staff


class StoneflowerControls(unittest.TestCase):
    def test_domain_and_equal_replays(self):
        rows = staff.measurements()
        self.assertEqual(set(rows),set(staff.DELTAS))
        for spec,row in rows.items():
            self.assertEqual((row["starts"],row["losses"]),(750,0))
            self.assertEqual(row["direct"],row["restored"])
            self.assertEqual(row["scores"],row["strippedScores"])
            self.assertAlmostEqual(row["armor"]-row["stripped"],staff.DELTAS[spec])

    def test_invalid_loadouts(self):
        for spec,gear in (("mage-fire",{"main_hand":18353}),("priest-shadow",{}),
                          ("shaman-elemental",{"main_hand":18353,"off_hand":6220})):
            with self.assertRaisesRegex(ValueError,"placement"):
                staff.project(None,spec,gear)

    def test_changed_table(self):
        staff.measurements.cache_clear()
        with patch.object(staff,"SHA256","invalid"),self.assertRaisesRegex(ValueError,"measurements"):
            staff.measurements()

    def test_changed_encounter(self):
        with self.assertRaisesRegex(ValueError,"profile"):
            staff.checked_row(None,"druid-balance","spec",{},"main_hand",{},{})

    def test_wrong_slot(self):
        with self.assertRaisesRegex(ValueError,"profile"):
            staff.checked_row(None,"priest-shadow","spec",{},"off_hand",{},None)
