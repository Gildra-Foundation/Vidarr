import unittest

from market_jobs import validate
from owned_items import inventory
from player_gear import PlayerGear
import test_market_search


class ExporterBags(unittest.TestCase):
    def setUp(self):
        case=test_market_search.Picker()
        case.setUp()
        case.p["raid"]["parties"][0]["players"][0]["name"]="Example"
        self.catalog=case.catalog
        self.catalog.items[2]["randomSuffixOptions"]=[77]
        self.catalog.suffixes[77]={"id":77}
        self.player=PlayerGear(case.p,self.catalog)
        self.data=dict(edition="forever",format="wowsims-bags",confirmed=True,name="Example",
                       export={"items":[{"id":2,"random_suffix":77},{"id":3,"enchant":22},
                                        {"id":3,"random_suffix":0,"enchant":0},{"id":3}]})

    def test_exact_copies(self):
        self.assertEqual(inventory(self.data,self.player),
                         ([dict(id=2,randomSuffix=77),dict(id=3,enchant=22),dict(id=3),dict(id=3)],0))

    def test_unsupported_rows_never_downgrade(self):
        rows=[{"id":2},{"id":2,"random_suffix":76},{"id":3,"random_suffix":77},
              {"id":3,"enchant":9999},{"id":98765},{"id":1}]
        self.catalog.items[1]["classAllowlist"]=[-1]
        self.assertEqual(inventory({**self.data,"export":{"items":rows}},self.player),([],6))

    def test_foreign_or_unconfirmed_input_rejected(self):
        for diff in (dict(edition="retail"),dict(format="unknown"),dict(confirmed=1),
                     dict(confirmed=False),dict(name="Wrong"),dict(name=""),dict(equipped={}),
                     dict(export={"items":[],"character":{}}),dict(export={"items":[]}),
                     dict(export={"items":[{"id":3}]*513})):
            with self.subTest(diff=diff), self.assertRaises(ValueError):
                inventory({**self.data,**diff},self.player)
        for row in ({"id":True},{"id":3,"gems":[]},{"id":2,"random_suffix":-77},
                    {"id":3,"enchant":False},{"id":2,"randomSuffix":77},{"id":0},None):
            with self.subTest(row=row), self.assertRaises(ValueError):
                inventory({**self.data,"export":{"items":[row]}},self.player)

    def test_only_custom_profile_keeps_manual_origin(self):
        body=dict(source="loot",locations=["uldaman"],mode="full",slots=[10],inventory=self.data)
        result=validate(dict(**body,profile=self.player.request),self.catalog,{})
        self.assertTrue(result["manualBags"])
        self.assertNotIn("inventory",result)
        self.assertEqual(len(result["owned"]),4)
        with self.assertRaisesRegex(ValueError,"Import your own"):
            validate(dict(**body,demo="mage-fire"),self.catalog,{})
