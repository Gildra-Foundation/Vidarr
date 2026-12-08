import json
from pathlib import Path
import tempfile
import unittest

from gear_acceptance import confirmed, evaluate, verified_load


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
