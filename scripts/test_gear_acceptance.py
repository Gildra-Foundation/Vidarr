import json
from pathlib import Path
import tempfile
import unittest

from gear_acceptance import confirmed, evaluate


class Acceptance(unittest.TestCase):
    def test_receipt_rejects_mismatches_and_noise(self):
        row=dict(copper=3,lots=[1],purchases=[dict(id=1,copper=3)],dps=105,gain=5,
                 gainStandardError=1,changes=[dict(slot="Neck")])
        self.assertTrue(confirmed(row,100,3))
        for diff in (dict(lots=[]),dict(lots=[2]),dict(copper=4),dict(changes=[]),
                     dict(gain=2),dict(gainStandardError=3),dict(dps=float("nan"))):
            self.assertFalse(confirmed(row|diff,100,3))
        self.assertFalse(confirmed(row,100,2))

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
