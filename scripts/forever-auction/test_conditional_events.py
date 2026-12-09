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
