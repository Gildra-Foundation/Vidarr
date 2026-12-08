import unittest

from native_piercing import STAT, RESISTS, projected, total, validate_target, measurements
from variants import MarketCatalog


class SpellPiercing(unittest.TestCase):
    def setUp(self):
        def piece(i,kind,amount):
            return dict(id=i,type=kind,name="Control",scalingOptions={"0":dict(ilvl=40,
                        stats={"2":10,str(STAT):amount})})
        self.catalog = MarketCatalog([piece(1,11,3),piece(2,3,3),piece(3,5,2),piece(4,3,4)],[])
        self.gear = dict(shoulders=2,finger1=1)

    def test_retained_stats(self):
        self.assertEqual(total(self.catalog,self.gear),6)
        row = projected(self.catalog,"mage-fire",self.gear,"finger1")
        self.assertEqual(row["gildraSpellPiercing"],6)
        self.assertEqual(row["stats"],{"stamina":10})
        gear = dict(shoulders=2,chest=3)
        self.assertEqual(projected(self.catalog,"mage-fire",gear,"chest")["gildraSpellPiercing"],5)
        self.assertEqual(projected(self.catalog,"mage-fire",dict(shoulders=4),"shoulders")["gildraSpellPiercing"],4)
        self.assertEqual(total(self.catalog,self.gear),6)

    def test_reject_unsupported_context(self):
        for spec in ("paladin-retribution","rogue-combat","priest-shadow"):
            with self.assertRaises(ValueError):
                projected(self.catalog,spec,self.gear,"finger1")
        with self.assertRaises(ValueError):
            projected(self.catalog,"mage-fire",dict(finger1=1,finger2=1,shoulders=2),"finger1")
        with self.assertRaises(ValueError):
            projected(self.catalog,"mage-fire",dict(head=1),"head")
        self.catalog.items[1]["areaTypes"] = [10]
        with self.assertRaises(ValueError):
            projected(self.catalog,"mage-fire",self.gear,"finger1")

    def test_reject_bad_stat(self):
        for value in (True,2.1,-1,"3"):
            self.catalog.items[1]["scalingOptions"]["0"]["stats"][str(STAT)] = value
            with self.assertRaises(ValueError):
                total(self.catalog,self.gear)

    def test_resistance(self):
        self.assertEqual(set(RESISTS),set(range(32,37)))
        zero = {"stats":[0]*40}
        validate_target({"targets":[zero]})
        for targets in ([],[zero,zero],[{}],[{"stats":[0]*36}],None):
            with self.assertRaises(ValueError):
                validate_target({"targets":targets})
        for index in RESISTS:
            for value in (1,False,None,-1):
                stats = [0]*40
                stats[index] = value
                with self.assertRaises(ValueError):
                    validate_target({"targets":[{"stats":stats}]})

    def test_pinned_measurements(self):
        rows = measurements()
        self.assertEqual(len(rows),149)
        self.assertEqual(len({s for s,i,k in rows}),9)
        self.assertEqual(len({i for s,i,k in rows}),19)
        self.assertNotIn(("paladin-retribution",18695,"off_hand"),rows)
        self.assertNotIn(("mage-fire",273040,"main_hand"),rows)
        self.assertIn(("mage-fire",274295,"finger2"),rows)
        self.assertIn(("paladin-retribution",273051,"shoulders"),rows)
