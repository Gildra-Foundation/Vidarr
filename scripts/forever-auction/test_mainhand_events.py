import unittest
from types import SimpleNamespace

from export_mainhand_events import native_check, primary_check
from native_mainhand_events import project


class MainHandEvents(unittest.TestCase):
    def test_primary_excludes_swings_or_changed_fights(self):
        row = dict(spec="hunter-marksmanship",positive=False,slot=14,clear=False,hits=200,
                   samples=750,main=0,ranged=120,full="same",stripped="same")
        primary_check(row,False)
        for change in (dict(ranged=0),dict(main=1),dict(main=False),dict(full="changed"),
                       dict(hits=0),dict(clear=True),dict(slot=15),dict(samples=749)):
            with self.assertRaises(ValueError):
                primary_check(row|change,False)
        with self.assertRaises(ValueError):
            primary_check(row|dict(positive=True),True)

    def test_native_requires_all_three_runs(self):
        row = dict(positive=False,starts=750,attempts=0,after="a",observed="a",restored="a")
        native_check(row,False)
        for change in (dict(starts=749),dict(attempts=1),dict(attempts=-1),dict(attempts=False),
                       dict(restored="bad"),dict(observed="bad")):
            with self.assertRaises(ValueError):
                native_check(row|change,False)
        with self.assertRaises(ValueError):
            native_check(row|dict(positive=True),True)

    def test_reject_unknown_effects(self):
        effect = dict(buffId=1292573,buffName="Wound",proc=dict(ppm=2))
        rate = dict(kind=1,status=1,rate=2)
        for changes in (dict(itemEffects=[]),dict(itemEffects=[effect,effect]),dict(procRate=None),
                        dict(procRate=rate|dict(rate=3)),dict(itemEffects=[effect|dict(onUse={})]),
                        dict(itemEffects=[effect|dict(buffId=1)]),dict(itemEffects=[effect|dict(proc={})])):
            item = dict(itemEffects=[effect],procRate=rate)|changes
            with self.assertRaises(ValueError):
                project(SimpleNamespace(items={9478:item}),9478,1292573,2)

    def test_exact_profiles_and_rotation_boundaries(self):
        from native_mainhand_events import ITEMS, checked_row, measurements
        rows = measurements()
        self.assertEqual(len(rows),77)
        self.assertEqual({i for _,i in rows},set(ITEMS))
        self.assertEqual(len({s for s,_ in rows}),6)
        for key in (("rogue-combat",12590),("warrior-fury",9478),("paladin-retribution",9478),
                    ("druid-balance",12583),("druid-balance",9475),("druid-balance",11809)):
            self.assertNotIn(key,rows)
        for spec,ident in rows:
            for slot in ("main_hand","off_hand"):
                with self.assertRaises(ValueError):
                    checked_row(None,spec,"spec",{slot:ident},slot,{},{})

    def test_conditional_attack_power_is_not_passive(self):
        from unittest.mock import patch
        effect = dict(buffId=15602,proc=dict(ppm=2),scalingOptions={"0":{"stats":{"14":84,"15":84}}})
        item = dict(itemEffects=[effect],procRate=dict(kind=1,status=1,rate=2))
        catalog = SimpleNamespace(items={11817:item})
        with patch("native_mainhand_events.translate",return_value=dict(equipSlots=["main_hand"])) as translate:
            project(catalog,11817,15602,2)
            self.assertEqual(translate.call_args.args[0].items[11817],{})
            self.assertIn("scalingOptions",effect)
            effect["scalingOptions"]["0"]["stats"]["14"] = 85
            with self.assertRaises(ValueError):
                project(catalog,11817,15602,2)
