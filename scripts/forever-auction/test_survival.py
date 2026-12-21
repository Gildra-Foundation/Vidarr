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

    def test_active_only_exact_slots(self):
        from native_survival import ACTIVE
        expected = {("rogue-combat",i,slot+str(n)) for i in ACTIVE
                    for slot in ("finger" if i==13143 else "trinket",) for n in (1,2)}
        self.assertEqual(set(measurements(True)),expected)
        for _,i,slot in expected:
            for spec in set(demos())-{"rogue-combat"}:
                with self.assertRaisesRegex(ValueError,"Unverified active profile"):
                    project(None,i,"spec",spec,slot,{slot:i})
            with self.assertRaisesRegex(ValueError,"Changed defensive effect"):
                project(SimpleNamespace(items={i:{"id":i}}),i,"spec","rogue-combat",slot,{slot:i})

    def test_statless_effects_cannot_reuse_other_slots(self):
        for i,slot in ((13143,"trinket1"),(13164,"finger2"),(280074,"finger1")):
            with self.assertRaisesRegex(ValueError,"Unverified defensive slot"):
                project(None,i,"spec","rogue-combat",slot,{slot:i})
        measurements.cache_clear()
        with patch("native_survival.ACTIVE_SHA","0"*64):
            with self.assertRaisesRegex(ValueError,"Changed defensive measurements"):
                measurements(True)
        self.assertEqual(len(measurements()),26)

    def test_control_effects_cover_only_measured_placements(self):
        from native_survival import CONTROL, NIGHTSKULKER
        self.assertEqual(set(CONTROL),{273820,273643,274152,274641})
        expected = {(spec,i,slot+str(n)) for spec in demos() for i in CONTROL
                    for slot in ("finger" if i==NIGHTSKULKER else "trinket",) for n in (1,2)}
        self.assertEqual(set(measurements(control=True)),expected)
        self.assertFalse(expected.intersection(measurements()))
        for i in CONTROL:
            slot,wrong = ("finger1","trinket2") if i==NIGHTSKULKER else ("trinket2","finger1")
            with self.assertRaisesRegex(ValueError,"Unverified defensive slot"):
                project(None,i,"spec","mage-fire",wrong,{wrong:i})
            with self.assertRaisesRegex(ValueError,"Changed defensive effect"):
                project(SimpleNamespace(items={i:{"id":i}}),i,"spec","mage-fire",slot,{slot:i})
            with self.assertRaisesRegex(ValueError,"Unverified defensive profile"):
                checked_row(None,"mage-fire","spec",{slot:i},slot,{},{"duration":10})

    def test_control_table_is_pinned(self):
        measurements.cache_clear()
        with patch("native_survival.CONTROL_SHA","0"*64):
            with self.assertRaisesRegex(ValueError,"Changed defensive measurements"):
                measurements(control=True)
        self.assertEqual(len(measurements(control=True)),72)
