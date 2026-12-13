from types import SimpleNamespace
import unittest
from unittest.mock import patch

from market_jobs import demos
import native_reactive as reactive


class DefensiveControls(unittest.TestCase):
    def test_domain(self):
        keys = set(reactive.measurements(True))
        expected = {(spec,ident,slot) for spec in demos()
                    for ident,slots in ((11669,("finger1","finger2")),(11810,("trinket1","trinket2")))
                    for slot in slots}
        expected.update({(spec,13955,"shoulders") for spec in ("paladin-retribution","warrior-fury")})
        expected.add(("warrior-fury",18351,"wrist"))
        self.assertEqual(keys,expected)
        self.assertFalse(keys.intersection(reactive.measurements()))

    def test_incoming_damage_and_spell_mitigation(self):
        for spec in demos():
            q = demos()[spec]
            with self.assertRaises(ValueError):
                reactive.validate_request(q | {"raid":q["raid"] | {"tanks":[dict(type="Player",index=0)]}})
        with self.assertRaises(ValueError):
            reactive.checked_row(None,"paladin-retribution","paladin",{"wrist":18351},"wrist",{},
                                 demos()["paladin-retribution"]["encounter"])

    def test_changed_gear_or_trial(self):
        for spec,i,slot in reactive.measurements(True):
            catalog = SimpleNamespace(items={i:{"itemEffects":[]}})
            with self.assertRaises(ValueError):
                reactive.project(catalog,i,"spec",spec,slot,{slot:i})
            with self.assertRaises(ValueError):
                reactive.checked_row(None,spec,"spec",{slot:i},slot,{},demos()[spec]["encounter"])

    def test_table_isolation(self):
        reactive.measurements.cache_clear()
        with patch.object(reactive,"DEFENSE_SHA","bad"):
            with self.assertRaises(ValueError):
                reactive.measurements(True)
            self.assertEqual(len(reactive.measurements()),5)
