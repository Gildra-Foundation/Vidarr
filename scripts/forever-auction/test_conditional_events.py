from types import SimpleNamespace
import unittest
from unittest.mock import patch

from native_conditional_events import ITEMS, checked_row, measurements, project


class ConditionalEvents(unittest.TestCase):
    def test_exact_domain(self):
        rows = measurements()
        self.assertEqual(len(rows),33)
        self.assertEqual({i for _,i in rows},set(ITEMS))
        self.assertTrue({11750,17780}.isdisjoint(ITEMS))
        for spec,i in rows:
            self.assertNotIn(spec,("rogue-combat","warrior-fury","paladin-retribution"))
            self.assertFalse(spec in ("mage-fire","warlock-destruction") and i==9477)
            for slot in ("main_hand","off_hand"):
                with self.assertRaises(ValueError):
                    checked_row(None,spec,"spec",{slot:i},slot,{},{})

    def test_undead_attack_power_is_not_passive_on_dragonkin(self):
        scaling = {"stats":{"14":16,"15":16},"mobTypeStats":[{"mobTypes":[8],"stats":{"14":15,"15":15}}]}
        catalog = SimpleNamespace(items={10805:dict(scalingOptions={"0":scaling})})
        with patch("native_conditional_events.translate") as translate:
            project(catalog,10805,"hunter-marksmanship")
            item = translate.call_args.args[0].items[10805]
            self.assertEqual(item["scalingOptions"]["0"],{"stats":{"14":16,"15":16}})
            scaling["mobTypeStats"][0]["mobTypes"] = [3]
            with self.assertRaises(ValueError):
                project(catalog,10805,"hunter-marksmanship")

    def test_bonus_armor_is_not_flat_for_shadow(self):
        catalog = SimpleNamespace(items={17943:dict(scalingOptions={"0":{"stats":{"28":40}}})})
        with patch("native_conditional_events.translate") as translate:
            for spec,amount in (("priest-shadow",0),("shaman-elemental",40),("druid-balance",40)):
                project(catalog,17943,spec)
                row = translate.call_args.args[0].items[17943]["scalingOptions"]["0"]
                self.assertEqual(sum(row["stats"].values()),amount)

    def test_partial_registrations_only_on_profiles_without_swings(self):
        from native_conditional_events import ADDITIONAL
        cases = measurements(True)
        self.assertEqual(len(cases),14)
        self.assertEqual({i for _,i in cases},set(ADDITIONAL))
        self.assertTrue(set(cases).isdisjoint(measurements()))
        self.assertEqual({s for s,i in cases if i==13408},{"hunter-marksmanship","shaman-elemental"})
        self.assertEqual({s for s,i in cases if i==14576},{"hunter-marksmanship","mage-fire","warlock-destruction"})
        for i in ADDITIONAL:
            for spec in ("rogue-combat","warrior-fury","paladin-retribution"):
                with self.assertRaises(ValueError):
                    checked_row(None,spec,"spec",{"main_hand":i},"main_hand",{},{})

    def test_changed_placement_table_is_rejected(self):
        from unittest.mock import patch
        measurements.cache_clear()
        with patch("native_conditional_events.EXTRA_HASH","0"*64):
            with self.assertRaisesRegex(ValueError,"Changed main-hand measurements"):
                measurements(True)
        self.assertEqual(len(measurements(True)),14)

    def test_exact_off_hand_controls(self):
        from native_conditional_events import CLAW, SHIELDS
        rows = measurements(off_hand=True)
        self.assertEqual(set(rows),{("hunter-marksmanship",CLAW)}|{("warrior-fury",i) for i in SHIELDS})
        for spec,i in rows:
            with self.assertRaises(ValueError):
                checked_row(None,spec,"spec",{"main_hand":i},"main_hand",{},{})

    def test_block_damage_and_poison_must_be_observed(self):
        from export_shield_controls import validate
        clean = dict(damage={},scores="a",blocks=5,enemyDamage=10)
        full = clean | dict(damage={"17496":1},scores="b")
        validate(dict(clean=clean,full=full,attacking=True),"17496")
        for changed in (dict(blocks=0),dict(damage={}),dict(enemyDamage=0),dict(scores="a")):
            with self.assertRaises(ValueError):
                validate(dict(clean=clean,full=full|changed,attacking=True),"17496")

    def test_resource_controls_are_limited_to_non_mana_presets(self):
        from native_conditional_events import RESOURCE
        rows = measurements(resource=True)
        self.assertEqual(set(rows),{(s,i) for s in ("rogue-combat","warrior-fury")
                                    for i in (18321,273827,273137)})
        self.assertTrue(set(RESOURCE).isdisjoint(ITEMS))
        for i in RESOURCE:
            slot = "off_hand" if i==273137 else "main_hand"
            for spec in ("priest-shadow","druid-balance","paladin-retribution","shaman-elemental"):
                with self.assertRaisesRegex(ValueError,"mana profile"):
                    checked_row(None,spec,"spec",{slot:i},slot,{},{})

    def test_resource_controls_reject_the_other_hand_and_changed_table(self):
        measurements.cache_clear()
        with patch("native_conditional_events.RESOURCE_HASH","0"*64):
            with self.assertRaisesRegex(ValueError,"Changed main-hand measurements"):
                measurements(resource=True)
        for spec,i in measurements(resource=True):
            slot = "main_hand" if i==273137 else "off_hand"
            with self.assertRaisesRegex(ValueError,"Unverified hand rotation"):
                checked_row(None,spec,"spec",{slot:i},slot,{}, {})
