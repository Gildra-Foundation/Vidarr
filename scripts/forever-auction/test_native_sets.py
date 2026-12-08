import unittest

from native_sets import definitions, isolated
from variants import MarketCatalog


class SetEvidence(unittest.TestCase):
    def setUp(self):
        item=dict(id=42,setId=185,setName="Wildheart Raiment")
        self.catalog=MarketCatalog([item,item|dict(id=43),dict(id=44)],[])

    def test_exact_member_only(self):
        self.assertEqual(isolated(self.catalog,42,[44,0,42]),185)
        self.assertIsNone(isolated(self.catalog,44,[42,43,44]))
        for gear in (None,[],[43],[44],[42,43],[42,42],[42,999]):
            with self.subTest(gear=gear),self.assertRaises(ValueError):
                isolated(self.catalog,42,gear)

    def test_mismatched_definition_and_companion(self):
        for patch in (dict(setId=9999),dict(setName="Other"),dict(setId=None),dict(setName=None)):
            self.catalog.items[42]=dict(id=42,setId=185,setName="Wildheart Raiment")|patch
            with self.assertRaises(ValueError):
                isolated(self.catalog,42,[42])
        self.catalog.items[42]=dict(id=42,setName="Wildheart Raiment")
        with self.assertRaises(ValueError):
            isolated(self.catalog,43,[42,43])

    def test_skip_dynamic_or_one_piece_effects(self):
        source="""var Gear = core.NewItemSet(core.ItemSet{
\tID: 45,
\tName: "Example",
\tBonuses: map[int32]core.ApplySetBonus{
\t\t2: applyEffect(1123),
\t\t4: applyEffect(3456),
\t},
})"""
        self.assertEqual(definitions(source)["sets"]["45"]["modeledCounts"],[2,4])
        for key in ("1","dynamic","0"):
            self.assertFalse(definitions(source.replace("2:",key+":"))["sets"])
        with self.assertRaises(ValueError):
            definitions(source+"\n"+source)
