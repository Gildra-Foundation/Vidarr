"""Reproduce the Midnight squish mismatch without changing market item tuples."""

import json
from pathlib import Path
import unittest

ROOT = (
    Path(__file__).resolve().parents[2] / "apps/web/tests/auction/completion/fixtures"
)
SNAPSHOTS = ("eu-20261225-0022", "us-20261225-0018")


def load(snapshot, name):
    return json.loads((ROOT / snapshot / "trinkets" / (name + ".json")).read_bytes())


class TrinketScaling(unittest.TestCase):
    def test_exact_unmodified_control_vs_live_bonus_variant(self):
        for snapshot in SNAPSHOTS:
            (control,) = (
                r
                for r in load(snapshot, "trinket.references")
                if r["offer"]["itemId"] == 245855
            )
            offer = control["offer"]
            self.assertEqual(
                (offer["contextId"], offer["bonusIds"], offer["modifiers"]), (0, [], [])
            )
            self.assertEqual(
                (control["itemLevel"], control["requiredLevel"]), (220, 90)
            )
            self.assertEqual(
                {s["type"]: s["value"] for s in control["stats"]},
                dict(INTELLECT=62, STRENGTH=62, AGILITY=62),
            )
            for prefix in ("", "frost-"):
                (base,) = (
                    v
                    for v in load(snapshot, prefix + "trinketrefs.scores")["variants"]
                    if v["itemId"] == 245855
                )
                actual = [
                    v
                    for v in load(snapshot, prefix + "trinket.scores")["variants"]
                    if v["itemId"] == 245855
                ]
                self.assertIn(base, actual)
                self.assertEqual(
                    (base["itemLevel"], base["stats"]), (48, dict(stragiint=9))
                )
                if snapshot.startswith("us"):
                    (other,) = (v for v in actual if v["key"] != base["key"])
                    self.assertEqual(
                        (other["itemLevel"], other["stats"]), (220, dict(stragiint=62))
                    )
