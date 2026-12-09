from types import SimpleNamespace
import unittest

from native_shots import checked_row, measurements, project, SABER


class ShotRotations(unittest.TestCase):
    def test_allowed_slots_and_profiles(self):
        rows = measurements()
        self.assertEqual(len(rows),12)
        for (spec,i),(slot,*_) in rows.items():
            self.assertEqual(slot,"main_hand" if i==SABER else "ranged")
            if i==274425:
                self.assertIn(spec,("mage-fire","priest-shadow","warlock-destruction"))
            elif i==SABER:
                self.assertIn(spec,("mage-fire","hunter-marksmanship","warlock-destruction"))
            else:
                self.assertIn(spec,("rogue-combat","warrior-fury"))
            for key in ("ranged","main_hand","off_hand"):
                with self.assertRaises(ValueError):
                    checked_row(None,spec,"spec",{key:i},key,{},{})

    def test_active_profiles_are_rejected(self):
        for i in (3078,9412,18388):
            with self.assertRaises(ValueError):
                checked_row(None,"hunter-marksmanship","spec",{"ranged":i},"ranged",{},{})

    def test_unmeasured_hit_bonus_rejected(self):
        for index,value in ((24,2),(12,1)):
            stats = [0]*40
            stats[index] = value
            item = dict(procRate={},itemEffects=[],creatureFamilies=[4],pseudoStats=stats)
            with self.assertRaises(ValueError):
                project(SimpleNamespace(items={18388:item}),18388)
            self.assertIn("itemEffects",item)
