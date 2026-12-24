"""Recompute the live roster screen, final decisions and shopping quotes."""

from pathlib import Path
import hashlib
import json
from math import hypot
import unittest

from .audit import audit
from .final import Sample
from .market_probe import MANIFEST, quote

ROOT = Path(__file__).parents[1] / "retail-formulas/tests"


class RosterReport(unittest.TestCase):
    def test_external_screen(self):
        raw = (ROOT / "ring_market.json").read_bytes()
        market = json.loads(raw)
        covered = set()
        for tier, seed_base in [("MID1", 402000000), ("MID2", 404000000)]:
            data = json.loads((ROOT / f"market_{tier}.json").read_bytes())
            self.assertEqual(data["market_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(data["tier"], tier)
            self.assertEqual(data["seed"], seed_base)
            for key in ["revision", "build"]:
                self.assertEqual(data[key], MANIFEST[key])
            rows = data["results"]
            self.assertEqual(set(rows), set(MANIFEST["specs"]))
            installed = [row["pairs"][0] for row in rows.values() if "pairs" in row]
            plans = iter(quote(dict(market, installed=installed)))
            for spec, row in rows.items():
                with self.subTest(tier=tier, spec=spec):
                    if row["status"] == "missing_profile":
                        self.assertNotIn("search", row)
                        continue
                    self.assertEqual(
                        Path(row["profile"]).stem.split("_", 1)[1].upper(),
                        MANIFEST["specs"][spec][1],
                    )
                    plan = next(plans)
                    candidates = plan["candidates"]
                    self.assertEqual(row["pairs"], [p["pair"] for p in candidates])
                    self.assertEqual(row["excluded"], plan["excluded"])
                    if row["status"] == "failed":
                        self.assertIn("Initialization error", row["error"])
                        self.assertNotIn("receipt", row)
                        continue
                    self.assertEqual(row["status"], "measured")
                    covered.add(spec)
                    seed = seed_base + int(spec) * 1000
                    n = data["n"]
                    search = row["search"]
                    self.assertEqual(search["method"], "reference")
                    scores = search["scores"]
                    keys = range(len(candidates))
                    self.assertEqual(set(scores), set(map(str, keys)))
                    for k in keys:
                        sample = scores[str(k)]
                        self.assertEqual((sample["n"], sample["seed"]), (n, seed + k))
                        Sample(sample["n"], sample["dps"], sample["se"])
                    final = search["final"]
                    order = sorted(keys, key=lambda k: -scores[str(k)]["dps"])
                    self.assertEqual(final["shortlist"], order[:5])
                    audit(final, (n,), seed + len(keys))
                    if "0" in final["scores"]:
                        baseline = Sample(**final["scores"]["0"])
                        self.assertNotIn("baseline_sample", row)
                    else:
                        extra = row["baseline_sample"]
                        self.assertEqual(
                            (extra["seed"], extra["n"]), (seed + len(keys) + 5, n)
                        )
                        baseline = Sample.from_simc(n, extra["dps"], extra["se"])
                    self.assertEqual(row["baseline_dps"], baseline.dps)
                    winner = final["winner"]
                    leader = Sample(**final["scores"][str(winner)])
                    gain = leader.dps - baseline.dps
                    self.assertAlmostEqual(
                        row["leader_delta_pct"], 100 * gain / baseline.dps
                    )
                    confident = final["resolved"] and gain > final["z"] * hypot(
                        leader.se, baseline.se
                    )
                    chosen = winner if confident else 0
                    self.assertEqual(row["recommended"], chosen)
                    self.assertEqual(row["receipt"], candidates[chosen])
                    self.assertEqual(row["leader_receipt"], candidates[winner])
        self.assertEqual(len(covered), 32)
