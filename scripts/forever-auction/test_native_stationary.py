import unittest
from types import SimpleNamespace
from unittest.mock import patch

import native_stationary as stationary


class StationaryTests(unittest.TestCase):
    def test_domain_and_exclusions(self):
        rows = stationary.measurements()
        self.assertEqual(len(rows),27)
        self.assertEqual({i for _,i,_ in rows},set(stationary.EFFECTS))
        self.assertEqual(len({s for s,_,_ in rows}),9)
        for key in (("warlock-destruction",7720,"head"),("druid-balance",5199,"legs"),
                    ("shaman-elemental",5199,"legs")):
            self.assertNotIn(key,rows)
        for record in rows.values():
            self.assertEqual(len(record),4)
            for checksum in record:
                self.assertRegex(checksum,r"^[0-9a-f]{64}$")

    def test_reject_modified_movement_effects(self):
        effects = [dict(buffId=i,buffName="speed") for i in stationary.EFFECTS[273084]]
        for changed in ([],effects[:1],effects[::-1],effects+effects,
                        [effects[0]|dict(onUse={}),effects[1]]):
            catalog = SimpleNamespace(items={273084:dict(itemEffects=changed)})
            with self.assertRaises(ValueError):
                stationary.project(catalog,273084,"spec","mage-fire","back",{"back":273084})

    def test_exact_inputs_required(self):
        for spec,ident,slot in stationary.measurements():
            engine = "paladin" if spec=="paladin-retribution" else "spec"
            with self.assertRaises(ValueError):
                stationary.checked_row(None,spec,engine,{slot:ident},slot,{},{})

    def test_reject_changed_file(self):
        stationary.measurements.cache_clear()
        with patch.object(stationary,"TABLE") as table:
            table.read_bytes.return_value = b"{}"
            with self.assertRaises(ValueError):
                stationary.measurements()
