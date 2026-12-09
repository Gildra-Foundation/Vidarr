import unittest

from review_december_catalog import raid_rows


class RaidReview(unittest.TestCase):
    def test_loose_hits_and_journal_ids_do_not_verify_drops(self):
        roster = {"raid":dict(name="Raid",rosterSource="https://foreverdb.net/raids/raid",
                              encounters=["Boss","Group"],
                              identifiers={"Boss":{"creatureId":7},"Group":{"encounterId":8}})}
        data = dict(zones=[dict(name="Raid",id=4)],
                    npcs=[dict(name="Boss",id=7,zoneId=4),dict(name="Group",id=8,zoneId=4)],
                    items=[dict(id=i,sources=[dict(drop=dict(npcId=n,zoneId=z))])
                           for i,n,z in [(1,7,4),(2,7,5),(3,8,4)]])
        boss,group = raid_rows(data,roster)
        self.assertEqual(boss["items"],[1])
        self.assertEqual(group["items"],[])
        data["zones"] = []
        boss,group = raid_rows(data,roster)
        self.assertEqual(boss["items"],[])
        self.assertEqual(boss["rawNpcHits"],[(1,4),(2,5)])
        data["zones"] = [dict(name="Raid",id=i) for i in [4,5]]
        with self.assertRaises(ValueError):
            list(raid_rows(data,roster))

    def test_terrace_routes_are_alternatives_and_require_both_sources(self):
        import json
        from loot_catalog import VERIFIED, terrace_sources
        from loot_sources import locations
        proof = json.loads(VERIFIED.with_name("terrace-sources.json").read_bytes())
        drops = locations()["shapers-terrace"]["drops"]
        for item,expected in [(280026,{261993,262297,272561}),(280027,{261993,262297,272561}),
                              (280031,{262081,272561}),(280032,{262081,272561})]:
            self.assertCountEqual([d["npcId"] for d in drops if d["id"]==item],expected)
        for row in proof["additions"]:
            route, = [d for d in drops if (d["id"],d["npcId"])==(row["id"],row["npcId"])]
            self.assertEqual(route["evidence"],proof["page"]+"#boss-"+str(row["sample"][2]))
        data = {"sources":{"shapers-terrace":{"drops":[]}}}
        report = {"locations":{"shapers-terrace":{}}}
        with self.assertRaises(ValueError):
            terrace_sources(data,report,{261993:proof["newNpc"]},proof)
        proof["additions"][0]["id"] = 280031
        with self.assertRaises(ValueError):
            terrace_sources(data,report,{},proof)
