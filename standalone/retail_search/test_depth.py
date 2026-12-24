"""Audit physical ring receipts and report misses without relaxing top-five recall."""

from collections import Counter
from hashlib import sha256
import json
import unittest
from .depth import SEEDS, SCROLLS, GEMS, owned
from .mixed import ROOT, MANIFEST
from .test_mixed import metrics
from .final import Sample


def read(suffix="", name="hunter"):
    return (ROOT / f"depth_{name}{suffix}.json").read_bytes()


def compare(data, scores):
    rows = [
        dict(row, screen=score) for row, score in zip(data["rows"], scores, strict=True)
    ]
    stats = metrics({"rows": rows})
    ranked = sorted(range(1, len(rows)), key=lambda i: -scores[i]["dps"])

    def reference(i):
        return rows[i]["reference"]["dps"]

    winner = scores[stats["best"]]["dps"]
    rank_low = 1 + sum(scores[i]["dps"] > winner for i in ranked)
    rank_high = sum(scores[i]["dps"] >= winner for i in ranked)
    if rank_low <= 5 < rank_high:
        # Receipt key ordering is resolved by the web test. Row ordinals
        # are not a valid tie breaker for equal simulated scores.
        for key in ["top", "hit"]:
            del stats[key]
        return dict(**stats, rank_range=(rank_low, rank_high))
    best = reference(stats["best"])
    return dict(
        **stats,
        rank=ranked.index(stats["best"]) + 1,
        regret_pct=100 * (1 - max(map(reference, stats["top"])) / best),
    )


class DepthTest(unittest.TestCase):
    def test_domain_and_streams(self):
        for name in SEEDS:
            with self.subTest(name=name):
                self.check_domain(name)

    def check_domain(self, name):
        raw = read(name=name)
        data = json.loads(raw)
        self.assertEqual(data["revision"], MANIFEST["revision"])
        self.assertEqual(data["spec"], owned.CASES[name][0])
        rows = data["rows"]
        self.assertEqual(
            Counter(next(iter(r["purchases"]), None) for r in rows),
            {None: 66, "FINGER_1": 134, "FINGER_2": 66},
        )
        self.assertEqual(len(set(tuple(sorted(r["gear"].items())) for r in rows)), 266)
        seeds = set()

        def check(sample, i, n):
            self.assertEqual(sample["n"], n)
            self.assertEqual(sample["seed"], SEEDS[name] + n * 1000 + i)
            self.assertNotIn(sample["seed"], seeds)
            seeds.add(sample["seed"])
            Sample.from_simc(n, sample["dps"], sample["se"])

        for i, row in enumerate(rows):
            check(row["screen"], i, 100)
            check(row["reference"], i, 1500)
            items = Counter()
            for key, gear in row["gear"].items():
                params = dict(part.split("=") for part in gear.split(",")[1:])
                gem = int(params.get("gem_id", 0))
                enchant = int(params.get("enchant_id", 0))
                self.assertIn(gem, (0, *GEMS))
                self.assertIn(enchant, (0, *SCROLLS))
                keep = key == "finger1" and "FINGER_1" not in row["purchases"]
                if keep:
                    self.assertTrue(gem and enchant)
                if gem and not (keep and gem == 240900):
                    items[str(gem)] += 1
                if enchant and not (keep and enchant == 7967):
                    items[str(SCROLLS[enchant])] += 1
            self.assertEqual(items, row["quantities"])
            total = 70000 * len(row["purchases"])
            for item, count in items.items():
                prices = sorted(
                    lot["unit_price"]
                    for lot in data["market"]["regional"]["auctions"]
                    if lot["item"]["id"] == int(item)
                    for _ in range(lot["quantity"])
                )
                self.assertGreaterEqual(len(prices), count)
                total += sum(prices[:count])
            self.assertEqual(total, row["cost"])
            self.assertLessEqual(total, data["market"]["budgetCopper"])
        report = json.loads(read("_confirm", name))
        self.assertEqual(report["sourceSha256"], sha256(raw).hexdigest())
        self.assertEqual(report["finalists"][:5], metrics(data)["top"])
        runs = {750: set(), 2000: set()}
        for score in report["runs"]:
            i, n = score["i"], score["n"]
            check(score, i, n)
            runs[n].add(i)
        self.assertTrue({0, *report["finalists"]} <= runs[750])
        self.assertTrue(runs[2000] <= runs[750])
        self.assertTrue(
            set(report["purchases"] + report["alternatives"])
            <= (runs[2000] or runs[750]) - {0}
        )
        if name != "hunter":
            return
        paired = json.loads(read("_paired"))
        self.assertEqual(paired["sourceSha256"], sha256(raw).hexdigest())
        self.assertEqual(len(paired["scores"]), len(rows))
        for score in paired["scores"]:
            self.assertEqual(score["n"], 100)
            self.assertEqual(score["seed"], SEEDS["hunter"] + 3000000)
            self.assertNotIn(score["seed"], seeds)
            Sample.from_simc(100, score["dps"], score["se"])


if __name__ == "__main__":
    data = json.loads(read())
    print("independent", compare(data, [r["screen"] for r in data["rows"]]))
    print("paired", compare(data, json.loads(read("_paired"))["scores"]))
