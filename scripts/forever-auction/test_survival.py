from types import SimpleNamespace
import unittest
from unittest.mock import patch

from market_jobs import demos
from native_survival import BONES, RING, TUFT, checked_row, measurements, project
from native_reactive import validate_request


LOSS_FREE = {"mage-fire","rogue-combat"}


class DefensiveControls(unittest.TestCase):
    def test_domain(self):
        rows = measurements()
        for spec in demos():
            for slot in ("trinket1","trinket2"):
                self.assertIn((spec,TUFT,slot),rows)
        for spec,i,slot in rows:
            self.assertIn(i,(RING,TUFT,BONES))
            self.assertIn(slot,("finger1","finger2") if i==RING else ("trinket1","trinket2"))
            if i!=TUFT:
                self.assertIn(spec,LOSS_FREE)

    def test_health_loss_and_wrong_slot_are_rejected(self):
        for spec in set(demos())-LOSS_FREE:
            for i,slot in ((RING,"finger1"),(BONES,"trinket2")):
                with self.assertRaisesRegex(ValueError,"Unverified defensive profile"):
                    checked_row(None,spec,"spec",{slot:i},slot,{},None)
        for i,slot in ((RING,"trinket2"),(TUFT,"finger1"),(BONES,"head"),(1447.0,"finger1")):
            with self.assertRaisesRegex(ValueError,"Unverified defensive slot"):
                project(None,i,"spec","mage-fire",slot,{slot:i})

    def test_changed_item_and_target(self):
        for i,slot in ((RING,"finger1"),(TUFT,"trinket2"),(BONES,"trinket1")):
            catalog = SimpleNamespace(items={i:{"id":i,"itemEffects":[]}})
            with self.assertRaisesRegex(ValueError,"Changed defensive effect"):
                project(catalog,i,"spec","mage-fire",slot,{slot:i})
            with self.assertRaisesRegex(ValueError,"Unverified defensive profile"):
                checked_row(None,"mage-fire","spec",{slot:i},slot,{},{"duration":10})
        with self.assertRaises(ValueError):
            validate_request(dict(raid={"tanks":[{}]},encounter={}))

    def test_invalid_table(self):
        measurements.cache_clear()
        with patch("native_survival.SHA256","0"*64):
            with self.assertRaisesRegex(ValueError,"Changed defensive measurements"):
                measurements()
        self.assertEqual(len(measurements()),18+4*len(LOSS_FREE))
