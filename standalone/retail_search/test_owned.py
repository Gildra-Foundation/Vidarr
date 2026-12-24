"""Check replacement identity, stock and disjoint streams on both rings."""

from hashlib import sha256
import json
import unittest

from .owned import CASES, GEM, SCROLL, ENCHANT
from .mixed import ROOT, MANIFEST
from .test_mixed import metrics
from .final import Sample


class OwnedTest(unittest.TestCase):
    def test_receipts(self):
        seeds = set()

        def validate(score, n, seed):
            self.assertEqual(score["n"], n)
            self.assertEqual(score["seed"], seed)
            self.assertNotIn(seed, seeds)
            seeds.add(seed)
            Sample.from_simc(n, score["dps"], score["se"])

        for name, (spec, cls, tag, base) in CASES.items():
            raw = (ROOT / f"owned_{name}.json").read_bytes()
            data = json.loads(raw)
            self.assertEqual(
                (spec, cls, tag), (data["spec"], data["classId"], data["profile"][5:-5])
            )
            self.assertEqual(data["revision"], MANIFEST["revision"])
            self.assertEqual(len(data["rows"]), 23)
            self.assertEqual(
                len({tuple(sorted(r["gear"].items())) for r in data["rows"]}), 23
            )
            for i, row in enumerate(data["rows"]):
                gear = row["gear"]
                replacement = [f for f, v in gear.items() if "id=268252," in v]
                self.assertLessEqual(len(replacement), 1)
                self.assertEqual(
                    row["purchases"], {"FINGER_" + f[-1]: 601 for f in replacement}
                )
                keep = int("finger1" not in replacement)
                if keep:
                    self.assertEqual(
                        gear["finger1"], data["loadout"]["FINGER_1"]["encoded_item"]
                    )
                gems = sum(f"gem_id={GEM}" in v for v in gear.values()) - keep
                scrolls = (
                    sum(f"enchant_id={ENCHANT}" in v for v in gear.values()) - keep
                )
                counts = {str(GEM): gems, str(SCROLL): scrolls}
                self.assertEqual(
                    row["quantities"], {k: v for k, v in counts.items() if v}
                )
                cost = (
                    70000 * len(replacement)
                    + [0, 5000, 14000][gems]
                    + [0, 7000, 18000][scrolls]
                )
                self.assertEqual(cost, row["cost"])
                self.assertLessEqual(cost, data["market"]["budgetCopper"])
                for key, n in [("screen", 100), ("reference", 1500)]:
                    validate(row[key], n, base + n * 1000 + i)
            report = json.loads((ROOT / f"owned_{name}_confirm.json").read_bytes())
            self.assertEqual(report["sourceSha256"], sha256(raw).hexdigest())
            self.assertEqual(report["finalists"][:5], metrics(data)["top"])
            indices = {750: set(), 2000: set()}
            for score in report["runs"]:
                i, n = score["i"], score["n"]
                self.assertIn(i, range(len(data["rows"])))
                indices[n].add(i)
                validate(score, n, base + n * 1000 + i)
            self.assertTrue({0, *report["finalists"]} <= indices[750])
            self.assertTrue(indices[2000] <= indices[750])
            self.assertTrue(
                set(report["purchases"] + report["alternatives"])
                <= (indices[2000] or indices[750]) - {0}
            )


if __name__ == "__main__":
    for name in CASES:
        print(name, metrics(json.loads((ROOT / f"owned_{name}.json").read_bytes())))
