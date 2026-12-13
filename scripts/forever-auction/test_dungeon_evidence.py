import json
import unittest

from auctions import Buyouts
from dungeon_evidence import EVIDENCE, creatures, item_document
from loot_catalog import MarketCatalog, verified_correction, include_drop
from loot_sources import add_drops
from variants import Variant


class CreatureEvidence(unittest.TestCase):
    def test_explicit_npc_not_event_heading_and_imported_rows_are_scoped(self):
        rows = json.loads(EVIDENCE.read_bytes())
        self.assertEqual(len(rows), len({(r["id"], r["slug"], r["npcId"]) for r in rows}))
        book = Buyouts([])
        add_drops(book, ["blackrock-depths"], 1)
        route, = book.drops[Variant(11726)]
        self.assertEqual((route["boss"], route["npcId"]), ("Gorosh the Dervish", 9027))
        self.assertEqual(route["evidence"], "https://azeroth.wiki/forever/items/savage-gladiator-chain")
        self.assertNotIn(Variant(16734), book.drops)

    def test_friendly_npcs_cannot_be_farmed_or_borrowed_from_neutral_market(self):
        for faction in (1, 2, 3, None):
            book = Buyouts([])
            add_drops(book, ["uldaman"], faction)
            for item in (9400, 9401, 9394, 9398, 9403, 9404):
                self.assertEqual(Variant(item) in book.drops, faction == 2, (item, faction))
            self.assertTrue(book.drops)

    def test_deny_wrong_npc_zone_level_and_forged_evidence(self):
        row = dict(id=11726, boss="Ring of Law", name={"en":"Savage Gladiator Chain"}, itemLevel=57, level=52, slot=5)
        proof = next(r for r in json.loads(EVIDENCE.read_bytes()) if r["id"] == row["id"])
        item = dict(id=row["id"], name=row["name"]["en"], type=5, reqLvl=52, scalingOptions={"0":{"ilvl":57}},
                    sources=[dict(drop=dict(zoneId=1584, npcId=9027))])
        catalog = MarketCatalog([item], [])
        npcs = {9027:dict(zoneId=1584, name="Gorosh the Dervish")}
        def check(data, source):
            return verified_correction(data, "blackrock-depths", source, catalog, npcs)
        self.assertEqual(check(row, proof)["npcId"], 9027)
        for diff in (dict(npcId=9028), dict(slug="scholomance"), dict(boss="Grizzle"), dict(sha256=""),
                     dict(url="https://azeroth.wiki.other.invalid/forever/items/test"), dict(friendly=["other"])):
            with self.assertRaises(ValueError):
                check(row, proof | diff)
        for diff in (dict(level=51), dict(itemLevel=58), dict(id=11727), dict(boss="Other")):
            with self.assertRaises(ValueError):
                check(row | diff, proof)

    def test_second_citation_does_not_duplicate_a_drop_or_erase_restrictions(self):
        base = dict(id=1, npcId=2, boss="Boss")
        proof = dict(base, friendly=["alliance"], evidence="https://example.invalid/item")
        for first, second in [(base, proof), (proof, base)]:
            drops = []
            self.assertTrue(include_drop(drops, first.copy()))
            self.assertFalse(include_drop(drops, second.copy()))
            self.assertEqual(drops, [proof])
            self.assertTrue(include_drop(drops, dict(base, npcId=3, boss="Other")))

    def test_wrong_item_page_and_other_types_never_used(self):
        data = {"drops":[dict(kind="Creature",method="corpse",group={"href":"/other"}),
                         dict(kind="Creature",method="pickpocket",group={"href":"/zone"})],
                "more":[], "zones":[dict(group=None,rows=[])]}
        self.assertEqual(list(creatures(data, "/zone")), [])
        with self.assertRaises(ValueError):
            item_document('<link rel="canonical" href="https://azeroth.wiki/forever/items/other">', 12)
