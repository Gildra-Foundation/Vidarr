import unittest

from market_jobs import demos
from native_ironweave import ITEMS, TABLE, checked_row, decode, measurements, project
from variants import MarketCatalog


class IronweaveTests(unittest.TestCase):
    def test_domain(self):
        rows = measurements()
        self.assertEqual(set(rows),{(spec,ident,slot) for spec in
                         ("mage-fire","priest-shadow","warlock-destruction") for ident,(slot,_) in ITEMS.items()})
        for row in rows.values():
            self.assertEqual(row["direct"],row["restored"])
            self.assertEqual(row["scores"],row["convertedScores"])
            self.assertEqual(row["starts"],750)
            self.assertEqual(row["converted"]-row["armor"],ITEMS[row["id"]][1])

    def test_corruption(self):
        raw = TABLE.read_bytes()
        for key in (b"native",b"reference",b"starts",b"armor",b"trial",b"patch"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                decode(raw.replace(key,b"changed"))

    def test_wrong_amount_or_set(self):
        for ident,(slot,amount) in ITEMS.items():
            for value,key in ((amount+1,520),(amount,521),(None,520)):
                item = dict(id=ident,setId=key,scalingOptions={"0":dict(stats={"28":value})})
                with self.subTest(ident=ident,value=value),self.assertRaisesRegex(ValueError,"armor"):
                    project(MarketCatalog([item],[]),ident,"mage-fire",slot,{slot:ident})

    def test_different_profiles(self):
        target = demos()["mage-fire"]["encounter"]
        catalog = MarketCatalog([dict(id=22302)],[])
        for name,encounter in (("mage-fire",target | dict(duration=121)),("paladin-retribution",target),
                               ("mage-fire",target)):
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"profile"):
                checked_row(catalog,name,"spec",{"head":22302},"head",{},encounter)
