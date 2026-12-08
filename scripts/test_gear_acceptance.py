import json
from pathlib import Path
import tempfile
import unittest

from gear_acceptance import confirmed, evaluate, verified_load, raid_coverage, route_coverage


class Acceptance(unittest.TestCase):
    def test_receipt_rejects_mismatches_and_noise(self):
        row=dict(copper=3,lots=[1],purchases=[dict(id=1,copper=3)],dps=105,gain=5,
                 gainStandardError=1,changes=[dict(slot="Neck")])
        self.assertTrue(confirmed(row,100,3))
        for diff in (dict(lots=[]),dict(lots=[2]),dict(copper=4),dict(changes=[]),
                     dict(gain=2),dict(gainStandardError=3),dict(dps=float("nan"))):
            self.assertFalse(confirmed(row|diff,100,3))
        self.assertFalse(confirmed(row,100,2))

    def test_load_requires_unique_clients_actual_work_and_safe_retries(self):
        row=dict(index=0,starts=1,posts=2,refused=1,status="completed",waitMs=1,endMs=2,
                 coverage=dict(instancesChecked=2,executions=3))
        report=dict(users=2,peak=2,elapsedMs=4,rows=[row,row|dict(index=1)])
        self.assertTrue(verified_load(report,2,True))
        for change in (dict(index=0),dict(posts=1),dict(endMs=6),dict(starts=2),dict(error="failure")):
            self.assertFalse(verified_load(report|dict(rows=[row,report["rows"][1]|change]),2,True))
        row["coverage"]["executions"]=0
        self.assertFalse(verified_load(report,2,True))
        self.assertTrue(verified_load(report,2,False))

    def test_raid_requires_confirmed_swaps_and_matching_boss_loot_for_all_encounters(self):
        url="https://example.invalid/fixture"
        source=dict(zoneId=1,kind="raid",source=url,drops=[dict(id=12,npcId=8,boss="One")])
        location=dict(encounters=["One"],status="verifiedDrops",source=url,counts=dict(verified=1),total=1,
                      matchingNpcs=[dict(id=8,name="One",zoneId=1)])
        link=dict(kind="raid",location="fixture",evidence=url,zoneId=1,npcId=8,boss="One")
        change=dict(acquisition="loot",sources=[link],item=dict(id=12))
        winner=dict(changes=[change],copper=0,lots=[],purchases=[],dps=105,gain=5,gainStandardError=1)
        run=dict(source="loot",engine="WoWSims Forever",locations=["fixture"],baselineDps=100,
                 bestDps=winner,domainExhausted=True)
        self.assertTrue(raid_coverage(location,source,run))
        self.assertFalse(raid_coverage(location|dict(encounters=["One","Two"]),source,run))
        self.assertFalse(raid_coverage(location,source,run|dict(domainExhausted=False)))
        self.assertFalse(raid_coverage(location,source,run|dict(locations=["elsewhere"])))
        change["item"]["id"]=99
        self.assertFalse(raid_coverage(location,source,run))

    def test_equipment_requires_all_sources_and_a_hostile_recipient(self):
        table={"sources":{"a":{"drops":[dict(id=12,npcId=8,friendly=["alliance"])]},
                          "b":{"drops":[dict(id=12,npcId=9)]}}}
        row=dict(id=12,faction=2,routes=[["a",8],["b",9]],sampleHash="a"*64)
        self.assertTrue(route_coverage(table,dict(rows=[row],missing=[])))
        for diff in (dict(faction=1),dict(routes=[["a",8]]),dict(routes=[["a",8],["a",8]]),dict(id=13)):
            self.assertFalse(route_coverage(table,dict(rows=[row|diff],missing=[])))

    def test_missing_and_corrupt_evidence_never_pass(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"forever-nine-dev.json").write_text(json.dumps([]))
            (root/"forever-ui.json").write_text("...")
            result=evaluate(root)
            self.assertNotIn("pass",result["checks"].values())
            self.assertIn("forever-ui",result["sha256"])


if __name__=="__main__":
    unittest.main()
