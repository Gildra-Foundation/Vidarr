import json
import unittest

from loot_catalog import VERIFIED, ZONES, reconcile, MarketCatalog, CATALOG_SHA256


class LootAudit(unittest.TestCase):
    def test_locations(self):
        data = json.loads(VERIFIED.read_bytes())
        self.assertEqual(data["catalog"], CATALOG_SHA256)
        self.assertEqual(data["edition"], "forever")
        for slug,zone in ZONES.items():
            source = data["sources"][slug]
            self.assertEqual(source["zoneId"],zone)
            self.assertTrue(source["drops"])
            self.assertEqual(len(source["drops"]),len({(r["id"],r["npcId"]) for r in source["drops"]}))

    def test_deny_unconfirmed(self):
        row = dict(id=17744,boss="Noxxion",name={"en":"Heart of Noxxion"},itemLevel=51,level=46,slot=12)
        item = dict(id=17744,name=row["name"]["en"],type=12,reqLvl=46,scalingOptions={"0":{"ilvl":51}},
                    sources=[dict(drop=dict(zoneId=2100,npcId=13282))])
        catalog = MarketCatalog([item],[])
        npcs = {13282:dict(name="Noxxion",zoneId=2100)}
        self.assertEqual(reconcile(row,2100,catalog,npcs)["npcId"],13282)
        for change in (dict(id=1),dict(boss=""),dict(boss="Onyxia"),dict(itemLevel=52),dict(slot=1)):
            self.assertIsInstance(reconcile({**row,**change},2100,catalog,npcs),str)
        self.assertEqual(reconcile(row,2159,catalog,npcs),"bossOrZone")
        item["randomSuffixOptions"]=[1]
        self.assertEqual(reconcile(row,2100,catalog,npcs),"unresolvedSuffix")


class Sources(unittest.TestCase):
    def test_selection(self):
        from loot_sources import selection
        for ids in [[], ["onyxias-lair"],["unknown"], ["maraudon"]*2, [1]]:
            with self.assertRaises(ValueError):
                selection(dict(source="loot",locations=ids))
        self.assertEqual(selection(dict(source="combined",locations=["maraudon"])),("combined",["maraudon"]))

    def test_mixed_receipt(self):
        from test_market_search import Picker, Fights
        from variants import Variant
        from market_search import run
        case = Picker()
        case.setUp()
        case.book.drops[Variant(3)] = [dict(boss="fixture")]
        for budget,expected in [(10000,10000),(9999,0)]:
            row = run(Fights(),case.p,case.catalog,case.book,1,budget,slots=[10,11],mode="full",iterations=4)["bestDps"]
            self.assertEqual(row["copper"],expected)
            self.assertEqual(sum(r["copper"] for r in row["purchases"]),expected)
            self.assertEqual(row["lots"],(11,) if expected else ())
            self.assertEqual([r["sources"][0]["boss"] for r in row["changes"] if r["acquisition"]=="loot"],["fixture"])


class Owned(unittest.TestCase):
    def test_matched_profile_exact_copies(self):
        from test_market_search import Picker, Fights
        from market_search import run
        from player_gear import PlayerGear
        from owned_items import inventory
        case=Picker()
        case.setUp()
        case.p["raid"]["parties"][0]["players"][0]["name"]="Example"
        player=PlayerGear(case.p,case.catalog)
        data=dict(name="Example",level=60,edition="forever",equipped={"FINGER_1":1},
                  bags=[dict(id=3,slot="FINGER_1",enchantId=22),dict(id=3,slot="FINGER_1",invalid=1)])
        case.book.inventory,skipped=inventory(data,player)
        self.assertEqual(skipped,1)
        self.assertEqual(case.book.inventory,[dict(id=3,enchant=22)])
        result=run(Fights(),case.p,case.catalog,case.book,1,0,slots=[11],mode="full",iterations=4)
        self.assertEqual(result["bestDps"]["copper"],0)
        self.assertEqual(result["bestDps"]["changes"][0]["acquisition"],"owned")
        for diff in (dict(edition="retail"),dict(name="Wrong"),dict(equipped={})):
            with self.assertRaises(ValueError):
                inventory({**data,**diff},player)
