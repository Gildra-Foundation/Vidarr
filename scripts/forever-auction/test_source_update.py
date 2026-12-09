import unittest

from review_source_update import catalog_diff, counts, index


class SourceChanges(unittest.TestCase):
    def setUp(self):
        self.manifest = {"one":dict(kind="dungeon",drops=[dict(id=10,npcId=5),dict(id=10,npcId=6)]),
                         "two":dict(kind="dungeon",drops=[dict(id=10,npcId=5)])}
        self.roster = {"test":dict(name="Test",rosterSource="https://foreverdb.net/raids/test",
                          identifiers={"Boss":{"creatureId":7},"Group":{"encounterId":8}},
                          encounters=["Boss","Group"])}

    def test_exact_dungeon_and_overlap(self):
        result = counts({"one":{"samples":{"5/10":{}}}}, {"one":{"5/10":{},"6/10":{}}}, self.manifest)
        self.assertEqual((result["covered"],result["overlap"],result["missing"]),(2,1,[("two","5/10")]))
        with self.assertRaises(ValueError):
            counts({},{"two":{"6/10":{}}},self.manifest)

    def test_quest_and_unmatched_npc_are_not_raid_drops(self):
        old = {"items":[dict(id=1,sources=[])]}
        new = dict(zones=[dict(id=40,name="Test")], npcs=[dict(id=7,zoneId=40,name="Boss")],
                   items=[dict(id=1,sources=[dict(drop=dict(zoneId=41,npcId=7))]),
                          dict(id=2,sources=[dict(quest=dict(zoneId=40,id=7))]),
                          dict(id=3,sources=[dict(drop=dict(zoneId=40,npcId=8))])])
        change = catalog_diff(old,new,self.roster)
        self.assertEqual(change["changedSources"],[1])
        self.assertEqual([r["items"] for r in change["raids"]],[[],[]])
        self.assertEqual(change["raids"][0]["rawNpcHits"],[(1,41)])
        self.assertEqual(change["zoneDrops"],[(3,dict(zoneId=40,npcId=8))])
        new["items"][0]["sources"][0]["drop"]["zoneId"]=40
        self.assertEqual(catalog_diff(old,new,self.roster)["raids"][0]["items"],[1])

    def test_repeated_item_is_rejected(self):
        with self.assertRaises(ValueError):
            index([{"id":7},{"id":7}])
