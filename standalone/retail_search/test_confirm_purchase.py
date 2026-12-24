from hashlib import sha256
import json
import unittest
from .audit import audit
from .confirm_purchase import decision
from .ring_lots import ROOT


class Confirmation(unittest.TestCase):
    def test_receipts(self):
        for screen_name, confirmation in [
            ("ring_frost_joint", "ring_joint_confirm"),
            ("ring_frost_adaptive", "ring_frost_confirm"),
        ]:
            with self.subTest(screen=screen_name):
                source = (ROOT / f"{screen_name}.json").read_bytes()
                data = json.loads(source)
                row = json.loads((ROOT / f"{confirmation}.json").read_bytes())
                self.assertEqual(row["source_sha256"], sha256(source).hexdigest())
                final = row["final"]
                self.assertEqual(
                    final["shortlist"],
                    [k for k in data["final"]["remaining"] if k != 0],
                )
                audit(final, (row["n"],), row["seed"], baseline=0)
                final["scores"] = {int(k): v for k, v in final["scores"].items()}
                for key, value in decision(final).items():
                    self.assertEqual(row[key], value)
                self.assertNotEqual(row["chosen"], 0)
                self.assertEqual(
                    row["receipt"], data["screen"][row["chosen"]]["receipt"]
                )
                self.assertLess(row["margin_pp"], row["delta_pct"])

    def test_unresolved_keeps_baseline(self):
        final = dict(
            baseline=0,
            winner=1,
            resolved=False,
            scores={0: dict(dps=100, se=1), 1: dict(dps=120, se=1)},
            z=3,
        )
        self.assertEqual(decision(final)["chosen"], 0)

    def test_fury_unresolved(self):
        source = (ROOT / "ring_fury_joint.json").read_bytes()
        row = json.loads((ROOT / "ring_fury_confirm.json").read_bytes())
        self.assertEqual(row["source_sha256"], sha256(source).hexdigest())
        final = row["final"]
        audit(final, (5000,), 480000000, baseline=0)
        self.assertEqual(
            final["shortlist"],
            [i for i in json.loads(source)["final"]["remaining"] if i],
        )
        self.assertFalse(final["resolved"])
        self.assertEqual(row["chosen"], 0)
        self.assertEqual(row["receipt"]["result"]["totalCopper"], 0)
