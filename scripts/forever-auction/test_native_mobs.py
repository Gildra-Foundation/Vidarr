from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from market_jobs import demos, import_request, native_profile
from mob_placements import checksum, creature_type, matches_encounter, reviewed
from native_loot import passive_row
from native_mobs import targeted
from player_gear import RULES
from variants import MarketCatalog


class CreatureTests(unittest.TestCase):
    def setUp(self):
        self.item=dict(id=6314,name="Wolfmaster Cape",type=4,mobTypes=[1],scalingOptions={"0":dict(ilvl=27,
            stats={"14":10,"15":10,"2":3,"27":22},mobTypeStats=[dict(mobTypes=[1],stats={"14":9,"15":9})])})
        self.catalog=MarketCatalog([self.item],[])
        self.table=dict(items={"6314":checksum(self.item)},placements=[
            ["paladin-retribution",6314,"back",1],["paladin-retribution",6314,"back",3],
            ["hunter-marksmanship",6314,"back",3]])

    def row(self,target,engine="paladin",spec="paladin-retribution",slot="back"):
        with patch("mob_placements.reviewed",return_value=self.table):
            return passive_row(self.catalog,6314,engine,spec=spec,slot=slot,target=target)

    def test_apply_only_to_the_observed_target(self):
        a,b=self.row(1),self.row(3)
        self.assertEqual(a["stats"],dict(attackPower=19,rangedAttackPower=19,armor=22,stamina=3))
        self.assertEqual(b["stats"],dict(attackPower=10,rangedAttackPower=10,armor=22,stamina=3))
        self.assertEqual(self.row(1),a)
        self.assertEqual(self.row(3,"spec","hunter-marksmanship")["stats"],dict(attackPower=10,armor=22,stamina=3))

    def test_reject_repurposed_items_or_incomplete_contexts(self):
        for args in [(None,),(True,),(8,),(1,"spec","hunter-marksmanship"),(3,"spec"),
                     (3,"paladin","paladin-retribution","head")]:
            with self.assertRaises(ValueError):
                self.row(*args)
        for key,value in (("mobTypes",[2]),("itemEffects",[1]),("areaTypes",[1]),("name","Other")):
            with patch.dict(self.item,{key:value}),self.assertRaises(ValueError):
                self.row(3)
        self.item["scalingOptions"]["0"]["mobTypeStats"][0]["stats"]["14"]=10
        with self.assertRaises(ValueError):
            self.row(1)

    def test_missing_and_modified_table_fail_closed(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"table.json"
            with patch("mob_placements.FILE",p):
                with self.assertRaises(ValueError):
                    reviewed()
                p.write_text(json.dumps(self.table))
                with self.assertRaises(ValueError):
                    reviewed()

    def test_verified_table_contains_positive_and_negative_controls(self):
        rows=reviewed()["placements"]
        self.assertIn(["paladin-retribution",6314,"back",1],rows)
        self.assertIn(["hunter-marksmanship",7756,"hands",3],rows)
        self.assertNotIn(["hunter-marksmanship",7756,"hands",1],rows)
        self.assertNotIn(["paladin-retribution",13954,"feet",8],rows)

    def test_only_the_target_type_may_change(self):
        from types import SimpleNamespace
        p=import_request(demos()["rogue-combat"])
        old=deepcopy(p["encounter"])
        target=p["encounter"]["targets"][0]
        target["mobType"]="MobTypeBeast"
        actor=p["raid"]["parties"][0]["players"][0]
        spec,=set(actor)&RULES["specs"].keys()
        player=SimpleNamespace(spec=spec,request=p,player=actor)
        self.assertIsNone(native_profile(player))
        self.assertEqual(native_profile(player,allow_creature=True),"rogue-combat")
        self.assertTrue(matches_encounter(p["encounter"],old))
        for bad in (None,True,0,"beast","MobTypeUnknown","MobTypeMechanical"):
            with patch.dict(target,mobType=bad):
                self.assertIsNone(creature_type(p["encounter"]))
                self.assertFalse(matches_encounter(p["encounter"],old))
        target["level"]+=1
        self.assertIsNone(native_profile(player,allow_creature=True))
        target["level"]-=1
        p["encounter"]["targets"].append(deepcopy(target))
        self.assertIsNone(native_profile(player,allow_creature=True))

    def test_profile_target_and_encounter_isolation(self):
        p={"spec":"retribution"}
        self.assertEqual(targeted(p,"paladin",8)["encounter"]["boss_type"],"undead")
        self.assertNotIn("encounter",p)
        self.assertEqual(targeted({"targets":1},"spec",4)["boss_type"],"elemental")
        for profile,engine,mob in [({"targets":2},"spec",1),(p,"spec",1),(p,"paladin",False),
                                   ({"spec":"holy"},"paladin",1)]:
            with self.assertRaises(ValueError):
                targeted(profile,engine,mob)
