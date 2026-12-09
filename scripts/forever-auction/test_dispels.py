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
