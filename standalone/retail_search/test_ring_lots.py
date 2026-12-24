import hashlib
import json
from math import hypot
import unittest

from .audit import audit
from .final import Sample
from .ring_lots import ROOT, encode
from .ring_oracle import check_screen, check_upgrades, enumerate_pairs


class Rings(unittest.TestCase):
    def setUp(self):
        self.market = json.loads((ROOT / "ring_lots.json").read_bytes())

    def test_domain(self):
        pairs, counts = enumerate_pairs(self.market, [1, 2])
        self.assertEqual(len(pairs), 15)
        self.assertEqual(counts, dict(bid_only=1, over_budget=1, affordable=5))
        self.assertEqual(pairs[101, 103], 120000)
        self.assertNotIn((101, 102), pairs)
        self.assertNotIn((103, 104), pairs)
        self.assertFalse(any(105 in pair for pair in pairs))
        self.market["auctions"][0]["buyout"] = 80000
        refreshed, _ = enumerate_pairs(self.market, [1, 2])
        self.assertIn((105, 0), refreshed)
        self.assertNotIn((101, 0), refreshed)

    def test_reject_unsupported(self):
        offer = dict(itemId=268252, contextId=0, modifiers=[], bonusIds=[])
        for change in (
            dict(contextId=1),
            dict(modifiers=[dict(type=9, value=90)]),
            dict(itemId=1),
        ):
            with self.assertRaises(ValueError):
                encode({**offer, **change})

    def verify_run(self, market, row, n, seed):
        self.assertEqual(
            row["market_sha256"],
            hashlib.sha256(json.dumps(market, sort_keys=True).encode()).hexdigest(),
        )
        screen = row["screen"]
        bare = [s for s in screen if "enhancement" not in s["receipt"]["result"]]
        check_screen(market, row["catalog"], bare, row["assembly"])
        if "regional" in row:
            check_upgrades(row["regional"], row["catalog"], screen)
        # The worker transmits mean_std_dev directly. Rust applies 1.96 once.
        comparison = row["assembly"]["comparison"]
        base = bare[0]["sample"]
        leader = next(
            r["sample"]
            for r in bare
            if r["sample"]["dps"] == comparison["candidateDps"]
        )
        margin = 1.96 * hypot(base["se"], leader["se"])
        self.assertAlmostEqual(
            comparison["uncertainty"]["marginPercent"], 100 * margin / base["dps"]
        )
        self.assertEqual(
            comparison["uncertainty"]["significant"],
            abs(comparison["deltaDps"]) > margin,
        )
        for i, entry in enumerate(screen):
            score = entry["sample"]
            self.assertEqual((score["n"], score["seed"]), (n, seed + i))
            Sample.from_simc(n, score["dps"], score["se"])
            self.assertEqual(entry["receipt"]["budgetCopper"], market["budgetCopper"])
        order = sorted(range(len(screen)), key=lambda i: -screen[i]["sample"]["dps"])
        final = row["final"]
        self.assertEqual(order[:5], final["shortlist"])
        if "limits" in row:
            audit(final, row["limits"], seed + len(screen), baseline=0)
        else:
            audit(final, (n,), seed + len(screen))
        self.assertEqual(screen[0]["receipt"]["result"]["purchases"], [])
        if "0" in final["scores"]:
            baseline = Sample(**final["scores"]["0"])
            self.assertIsNone(row["baseline_sample"])
        else:
            extra = row["baseline_sample"]
            self.assertEqual((extra["seed"], extra["n"]), (seed + len(screen) + 5, n))
            baseline = Sample.from_simc(n, extra["dps"], extra["se"])
        leader = Sample(**final["scores"][str(final["winner"])])
        gain = leader.dps - baseline.dps
        self.assertEqual(row["baseline_dps"], baseline.dps)
        self.assertAlmostEqual(row["delta_pct"], 100 * gain / baseline.dps)
        confirmed = final["resolved"] and gain > final["z"] * hypot(
            leader.se, baseline.se
        )
        self.assertEqual(row["chosen"], final["winner"] if confirmed else 0)

    def test_weak_ring_upgrade(self):
        data = json.loads((ROOT / "ring_control.json").read_bytes())
        row = data["report"]
        self.verify_run(data["market"], row, 500, 420000000)
        self.assertEqual(
            row["screen"][0]["gear"]["finger1"], data["control"].split("=", 1)[1]
        )
        selected = row["screen"][row["chosen"]]["receipt"]["result"]
        self.assertEqual(selected["purchases"], row["assembly"]["purchases"])
        self.assertEqual(selected["totalCopper"], 50000)
        self.assertEqual(selected["purchases"][0]["auctionId"], 103)
        self.assertGreater(row["delta_pct"], 0)
        selected["purchases"][0]["bonusIds"] = []
        with self.assertRaisesRegex(ValueError, "Physical lot mismatch"):
            self.verify_run(data["market"], row, 500, 420000000)

    def test_stock_roster(self):
        sources = {}
        for tier in ("MID1", "MID2"):
            rows = json.loads((ROOT / f"market_{tier}.json").read_bytes())["results"]
            sources.update(
                {int(k): r for k, r in rows.items() if r["status"] == "measured"}
            )
        reports = sorted((ROOT / "ring_runs").glob("*.json"))
        self.assertEqual({int(p.stem) for p in reports}, set(sources))
        for path in reports:
            spec = int(path.stem)
            with self.subTest(spec=spec):
                row = json.loads(path.read_bytes())
                self.assertEqual(row["spec"], spec)
                self.assertEqual(row["sha256"], sources[spec]["sha256"])
                self.verify_run(self.market, row, 100, 410000000 + spec * 1000)
                best = max(row["screen"], key=lambda r: r["sample"]["dps"])
                self.assertEqual(
                    best["receipt"]["result"]["purchases"], row["assembly"]["purchases"]
                )
                self.assertEqual(
                    best["receipt"]["result"]["totalCopper"],
                    row["assembly"]["spentCopper"],
                )
                self.assertEqual(
                    best["sample"]["dps"], row["assembly"]["comparison"]["candidateDps"]
                )

    def test_refined_frost_purchase(self):
        first = json.loads((ROOT / "ring_runs/251.json").read_bytes())
        row = json.loads((ROOT / "ring_frost_refine.json").read_bytes())
        self.verify_run(self.market, row, 1500, 430000000)
        self.assertEqual(row["sha256"], first["sha256"])
        self.assertEqual(
            [x["gear"] for x in first["screen"]], [x["gear"] for x in row["screen"]]
        )
        self.assertFalse(first["final"]["resolved"])
        self.assertEqual(first["chosen"], 0)
        self.assertTrue(row["final"]["resolved"])
        result = row["screen"][row["chosen"]]["receipt"]["result"]
        self.assertEqual(result["purchases"], row["assembly"]["purchases"])
        (lot,) = result["purchases"]
        self.assertEqual(
            (lot["auctionId"], lot["slotType"], result["totalCopper"]),
            (101, "FINGER_1", 70000),
        )

    def test_adaptive_frost(self):
        adaptive = json.loads((ROOT / "ring_frost_adaptive.json").read_bytes())
        fixed = json.loads((ROOT / "ring_frost_refine.json").read_bytes())
        self.verify_run(self.market, adaptive, 100, 440000000)
        self.assertEqual(adaptive["sha256"], fixed["sha256"])
        self.assertEqual(
            adaptive["screen"][adaptive["chosen"]]["receipt"],
            fixed["screen"][fixed["chosen"]]["receipt"],
        )
        self.assertLess(adaptive["final"]["fights"], fixed["final"]["fights"])

    def test_joint_market(self):
        row = json.loads((ROOT / "ring_frost_joint.json").read_bytes())
        self.verify_run(self.market, row, 100, 450000000)
        self.assertEqual(len(row["screen"]), 39)
        self.assertEqual(
            row["regional"], json.loads((ROOT / "ring_consumables.json").read_bytes())
        )
        self.assertFalse(row["final"]["resolved"])
        self.assertEqual(row["chosen"], 0)
        row["screen"].pop(18)
        with self.assertRaisesRegex(ValueError, "Different upgrade selections"):
            check_upgrades(row["regional"], row["catalog"], row["screen"])

    def test_joint_fury(self):
        row = json.loads((ROOT / "ring_fury_joint.json").read_bytes())
        self.verify_run(self.market, row, 100, 470000000)
        self.assertEqual(len(row["screen"]), 43)
        self.assertEqual(row["chosen"], 0)
