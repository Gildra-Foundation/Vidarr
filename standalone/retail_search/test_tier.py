"""Audit threshold coverage, receipts, and independent SimC sample streams."""

from hashlib import sha256
import json
import unittest

from .final import Sample
from .mixed import ROOT, MANIFEST
from .test_mixed import metrics
from .tier import CASES, SLOTS


class TierTest(unittest.TestCase):
    def test_domain(self):
        seeds = set()
        for name, (spec, cls, tag, seed, _) in CASES.items():
            raw = (ROOT / f"tier_{name}.json").read_bytes()
            data = json.loads(raw)
            self.assertEqual(
                (spec, cls, tag), (data["spec"], data["classId"], data["profile"][5:-5])
            )
            self.assertEqual(data["revision"], MANIFEST["revision"])
            lots = {l["id"]: l for l in data["market"]["auctions"]}
            pieces = set()
            unique = set()
            for i, row in enumerate(data["rows"]):
                self.assertEqual(
                    sum(lots[a]["buyout"] for a in row["purchases"].values()),
                    row["cost"],
                )
                self.assertLessEqual(row["cost"], data["market"]["budgetCopper"])
                gear = dict(data["loadout"])
                for slot, auction in row["purchases"].items():
                    item = lots[auction]["item"]
                    gear[slot] = data["catalog"][str(item["id"])]
                    self.assertEqual(gear[slot]["unknown_bonus_count"], 0)
                self.assertEqual(
                    {SLOTS[k]: v["encoded_item"] for k, v in gear.items()}, row["gear"]
                )
                unique.add(tuple(sorted(row["gear"].items())))
                sets = [v["set_id"] for v in gear.values() if v["set_id"]]
                self.assertEqual(len(set(sets)), 1)
                pieces.add(len(sets))
                for field, n in [("screen", 100), ("reference", 1500)]:
                    self.check_sample(row[field], seed, i, n, seeds)
            self.assertEqual(pieces, {1, 2, 3, 4, 5})
            self.assertEqual(len(unique), 22)
            report = json.loads((ROOT / f"tier_{name}_confirm.json").read_bytes())
            self.assertEqual(report["sourceSha256"], sha256(raw).hexdigest())
            self.assertEqual(report["finalists"][:5], metrics(data)["top"])
            measured = {750: set(), 2000: set()}
            for sample in report["runs"]:
                i, n = sample["i"], sample["n"]
                self.assertIn(i, range(len(data["rows"])))
                self.check_sample(sample, seed, i, n, seeds)
                measured[n].add(i)
            self.assertEqual(measured[750], {0, *report["finalists"]})
            self.assertTrue(measured[2000] <= measured[750])
            self.assertTrue(
                set(report["purchases"] + report["alternatives"])
                <= (measured[2000] or measured[750]) - {0}
            )

    def check_sample(self, sample, seed, i, n, seeds):
        self.assertEqual(sample["n"], n)
        self.assertEqual(sample["seed"], seed + n * 1000 + i)
        self.assertNotIn(sample["seed"], seeds)
        seeds.add(sample["seed"])
        Sample.from_simc(n, sample["dps"], sample["se"])


if __name__ == "__main__":
    for name in CASES:
        d = json.loads((ROOT / f"tier_{name}.json").read_bytes())
        print(name, metrics(d))
