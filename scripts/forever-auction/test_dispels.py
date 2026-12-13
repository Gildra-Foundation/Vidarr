from types import SimpleNamespace
import unittest

from native_dispels import checked_row, EFFECTS, measurements, project
from native_reactive import validate_request


class StationaryChecks(unittest.TestCase):
    def test_domain(self):
        rows = measurements()
        self.assertEqual(len(rows),48)
        self.assertEqual({i for spec,i,slot in rows},set(EFFECTS))
        self.assertNotIn(("shaman-elemental",273293,"wrist"),rows)
        for i,count in ((17744,18),(273089,9),(273293,3),(273839,18)):
            self.assertEqual(sum(r[1]==i for r in rows),count)

    def test_missing_or_changed_spell(self):
        for i in EFFECTS:
            item = {"id":i,"itemEffects":[]}
            with self.assertRaises(ValueError):
                project(SimpleNamespace(items={i:item}),i,"spec","mage-fire","waist",{"waist":i})
            self.assertEqual(item,{"id":i,"itemEffects":[]})

    def test_dynamic_target_and_wrong_slot(self):
        with self.assertRaises(ValueError):
            validate_request(dict(raid={"tanks":[{}]},encounter={}))
        with self.assertRaises(ValueError):
            validate_request(dict(raid={},encounter={"targets":[{"swingSpeed":2}]}))
        for i in EFFECTS:
            with self.assertRaises(ValueError):
                checked_row(None,"mage-fire","spec",{"main_hand":i},"main_hand",{},{})

    def test_no_other_retaliation(self):
        for i in (6629,273820,273293.0,True):
            with self.assertRaises(ValueError):
                project(None,i,"spec","hunter-marksmanship","wrist",{"wrist":i})

    def test_trinkets_have_exact_domains(self):
        from market_jobs import demos
        from native_dispels import TRINKETS
        expected = {(s,i,slot) for s in demos() for i in TRINKETS
                    if i==18370 or s in ("rogue-combat","warrior-fury")
                    for slot in ("trinket1","trinket2")}
        self.assertEqual(len(expected),26)
        self.assertEqual(set(measurements(True)),expected)
        for i in (11832,18371):
            for spec in set(demos())-{"rogue-combat","warrior-fury"}:
                with self.assertRaisesRegex(ValueError,"Unverified trinket effect"):
                    project(None,i,"spec",spec,"trinket2",{"trinket2":i})

    def test_rejects_changed_trinket_table(self):
        from unittest.mock import patch
        measurements.cache_clear()
        with patch("native_dispels.TRINKET_SHA","0"*64):
            with self.assertRaisesRegex(ValueError,"Changed stationary data"):
                measurements(True)
        self.assertEqual(len(measurements(True)),26)

    def test_smolderweb_exact_slots(self):
        from native_dispels import EYE
        self.assertEqual(set(measurements(eye=True)),{
            (spec,EYE,slot) for spec in ("rogue-combat","warrior-fury") for slot in ("trinket1","trinket2")})
        for spec,slot in (("mage-fire","trinket2"),("rogue-combat","finger1")):
            with self.assertRaisesRegex(ValueError,"Unverified trinket effect"):
                project(None,EYE,"spec",spec,slot,{slot:EYE})
        with self.assertRaisesRegex(ValueError,"Changed conditional effect"):
            project(SimpleNamespace(items={EYE:{"id":EYE}}),EYE,"spec","warrior-fury","trinket1",{"trinket1":EYE})
