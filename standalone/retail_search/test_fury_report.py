import json
from pathlib import Path
import tempfile
import unittest
from .fury_report import confirmed, upgrades


class Verification(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.log = self.out / "enchanted.jsonl"
        self.base = dict(cmd=[], n=2000, seed=191009, dps=100)
        self.log.write_text(json.dumps(self.base) + "\n")

    def test_partial_confirmation_cannot_certify_purchase(self):
        (self.out / "upgrades.json").write_text(json.dumps([dict(commands=["change"])]))
        with self.assertRaises(ValueError):
            list(upgrades(self.out))

    def test_mixed_depth_or_duplicate(self):
        for row in [dict(self.base, n=750), self.base, dict(self.base, seed=123)]:
            self.log.write_text(json.dumps(self.base) + "\n" + json.dumps(row) + "\n")
            with self.assertRaises(ValueError):
                confirmed(self.log)


class Picker(unittest.TestCase):
    def test_incomplete_or_suspect(self):
        from .fury_picker import decisions

        groups = {1: [dict(commands=["host"], parts=[["HEAD", "key", 6, 10, 7]])]}
        base = dict(cmd=[], n=750, seed=1, dps=100)
        with self.assertRaises(ValueError):
            list(decisions(groups, [base]))
        row = dict(base, cmd=["host"], dps=105, levels=[545], se=1)
        result = list(decisions(groups, [base, row]))[0]
        self.assertFalse(result["complete_market"])
        self.assertEqual(result["status"], "verify_above_control_level")
        self.assertEqual(
            list(decisions(groups, [base, dict(row, dps=100)]))[0]["status"],
            "keep_in_sample",
        )
