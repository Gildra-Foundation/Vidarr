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
