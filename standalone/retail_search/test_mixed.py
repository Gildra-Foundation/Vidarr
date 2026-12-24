"""Audit the measured mixed-slot domain without running the native worker."""

from hashlib import sha256
import json
from statistics import mean
import unittest

from .final import Sample
from .mixed import CASES, ITEMS, MANIFEST, ROOT, plans


def metrics(data):
    rows = data["rows"]

    def dps(i, stage):
        return rows[i][stage]["dps"]

    def top(stage):
        return sorted(range(1, len(rows)), key=lambda i: -dps(i, stage))[:5]

    best = max(range(len(rows)), key=lambda i: dps(i, "reference"))

    def relative(i, stage):
        return dps(i, stage) / dps(0, stage)

    return dict(
        count=len(rows),
        top=top("screen"),
        best=best,
        hit=best in [0, *top("screen")],
        gain_pct=100 * (relative(best, "reference") - 1),
        dps_mae_pct=100
        * mean(
            abs(dps(i, "screen") / dps(i, "reference") - 1) for i in range(1, len(rows))
        ),
        gain_mae_pp=100
        * mean(
            abs(relative(i, "screen") - relative(i, "reference"))
            for i in range(1, len(rows))
        ),
    )


class MixedTest(unittest.TestCase):
    def test_domain_and_streams(self):
        raw = (ROOT / "mixed_lots.json").read_bytes()
        market = json.loads(raw)
        seeds = set()
        for name, (spec, tag, base) in CASES.items():
            with self.subTest(name=name):
                data = json.loads((ROOT / f"mixed_{name}.json").read_bytes())
                self.assertEqual(data["market_sha256"], sha256(raw).hexdigest())
                self.assertEqual(data["spec"], spec)
                self.assertEqual(data["profile"], f"MID2_{tag}.simc")
                for k in ("revision", "build"):
                    self.assertEqual(data[k], MANIFEST[k])
                self.assertEqual(set(map(int, data["catalog"])), set(ITEMS))
                for item in data["catalog"].values():
                    self.assertEqual(item["unknown_bonus_count"], 0)
                    self.assertEqual(item["required_profession_id"], 0)
                    if item["inventory_type"] in (12, 17):
                        self.assertTrue(item["unique_equipped"])
                expected = plans(spec, market)
                self.assertEqual(len(expected), 66 if spec == 72 else 52)
                self.assertEqual(len(data["rows"]), len(expected))
                for i, (plan, row) in enumerate(zip(expected, data["rows"])):
                    self.assertEqual({k: row[k] for k in plan}, plan)
                    for stage, n in (("screen", 100), ("reference", 1500)):
                        measurement = row[stage]
                        self.assertEqual(measurement["n"], n)
                        self.assertEqual(measurement["seed"], base + n * 1000 + i)
                        self.assertNotIn(measurement["seed"], seeds)
                        seeds.add(measurement["seed"])
                        Sample.from_simc(n, measurement["dps"], measurement["se"])

    def test_confirmation(self):
        for name, (_, _, base) in CASES.items():
            with self.subTest(name=name):
                raw = (ROOT / f"mixed_{name}.json").read_bytes()
                data = json.loads(raw)
                report = json.loads((ROOT / f"mixed_{name}_confirm.json").read_bytes())
                self.assertEqual(report["sourceSha256"], sha256(raw).hexdigest())
                stats = metrics(data)
                self.assertEqual(report["finalists"][:5], stats["top"])
                self.assertEqual(report["pages"][-1]["seen"], stats["count"])
                stages = {750: set(), 2000: set()}
                for row in report["runs"]:
                    n, i = row["n"], row["i"]
                    self.assertIn(i, range(len(data["rows"])))
                    self.assertNotIn(i, stages[n])
                    stages[n].add(i)
                    self.assertEqual(row["seed"], base + n * 1000 + i)
                    Sample.from_simc(n, row["dps"], row["se"])
                self.assertTrue({0, *report["finalists"]} <= stages[750])
                self.assertTrue(stages[2000] <= stages[750])
                if stages[2000]:
                    self.assertIn(0, stages[2000])
                    self.assertLessEqual(len(stages[2000]), 6)
                self.assertTrue(
                    set(report["purchases"]) <= (stages[2000] or stages[750]) - {0}
                )


if __name__ == "__main__":
    for name in CASES:
        data = json.loads((ROOT / f"mixed_{name}.json").read_bytes())
        print(name, metrics(data))
