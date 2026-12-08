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
