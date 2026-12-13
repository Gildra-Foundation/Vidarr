import json
import unittest

from loot_catalog import VERIFIED, ZONES, reconcile, MarketCatalog, CATALOG_SHA256


class LootAudit(unittest.TestCase):
    def test_raid_names_and_encounters_alone_cannot_authorize_creature_drops(self):
        from loot_catalog import raid_npcs, raid_roster
        data = json.loads(VERIFIED.with_name("raid-evidence.json").read_bytes())
        names = {slug:raid_roster(slug,row) for slug,row in data.items()}
        self.assertEqual(sum(map(len,names.values())),22)
        self.assertEqual(names["barrow-deeps"]["chillhowl"],259867)
        self.assertIsNone(names["hyjal-summit"]["timelostbattalion"])
        npcs = {i:dict(id=i,zoneId=4,name=n) for i,n in
                [(3339,"Time-Lost Battalion"),(3491,"Chillhowl"),(259867,"Chillhowl")]}
        self.assertEqual(raid_npcs(names["hyjal-summit"],4,npcs),[])
        self.assertEqual(raid_npcs(names["barrow-deeps"],4,npcs),[npcs[259867]])
        self.assertEqual(raid_npcs(names["barrow-deeps"],9,npcs),[])
        npcs[259867]["name"] = "Deepscar Matriarch"
        self.assertEqual(raid_npcs(names["barrow-deeps"],4,npcs),[])

    def test_raid_identifiers_require_unique_typed_ids_and_the_correct_source(self):
        from loot_catalog import raid_roster
        slug = "barrow-deeps"
        row = json.loads(VERIFIED.with_name("raid-evidence.json").read_bytes())[slug]
        with self.assertRaises(ValueError):
            raid_roster("hyjal-summit",row)
        for invalid in ({}, {"creatureId":259904}, {"creatureId":True}, {"id":3491}, {"encounterId":0}):
            row["identifiers"]["Chillhowl"] = invalid
            with self.assertRaises(ValueError):
                raid_roster(slug,row)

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
        for ids in [[], ["onyxias-lair","unknown"],["unknown"], ["maraudon"]*2, [1]]:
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


class RaidSources(unittest.TestCase):
    def test_reviewed_raid_routes(self):
        from auctions import Buyouts
        from loot_sources import add_drops, choices, locations, selection
        from variants import raid_items
        expected = {"hyjal-summit":191, "barrow-deeps":50, "onyxias-lair":17}
        self.assertEqual({s["id"]:s["count"] for s in choices() if s["kind"]=="raid"}, expected)
        roster = json.loads(VERIFIED.with_name("raid-evidence.json").read_bytes())
        items = {i["id"] for i in raid_items()}
        self.assertIn(278487, items)
        self.assertNotIn(291869, items)
        for mode in ("loot", "combined"):
            book = Buyouts([])
            for slug, count in expected.items():
                _, ids = selection(dict(source=mode,locations=[slug]))
                add_drops(book, ids)
                self.assertEqual(len(book.drops), count)
                bosses = set()
                for variant, routes in book.drops.items():
                    route, = routes
                    bosses.add(route["boss"])
                    self.assertIn(variant.base, items)
                    self.assertEqual(route["location"], slug)
                    self.assertEqual(route["kind"], "raid")
                    self.assertEqual(book.quote(variant, 1)[0], 0)
                    self.assertTrue(route["evidence"].startswith("https://"))
                    identity = roster[slug]["identifiers"][route["boss"]]
                    self.assertEqual(route["npcId"], identity.get("creatureId"))
                    self.assertEqual(route.get("encounterId"), identity.get("encounterId"))
                missing = set(roster[slug]["encounters"]) - bosses
                self.assertEqual(missing, {"Del’lynar Songwood", "Ravus and Darlissa", "Sonya Darkhallow"}
                                 if slug=="barrow-deeps" else set())
        self.assertEqual({r["id"] for slug in expected for r in locations()[slug]["drops"]}, items)
