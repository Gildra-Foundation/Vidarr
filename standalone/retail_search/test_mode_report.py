"""Audit each physical purchase, external ranking and final across encounter types."""

from hashlib import sha256
import json
from math import hypot
import unittest

from .audit import audit
from .encounters import PRESETS
from .final import Sample
from .market_probe import MANIFEST, quote
from .mode_report import ROOT, SEEDS, sources
from .starter_probe import DONORS, starter


def load(mode):
    return json.loads((ROOT / f"modes_{mode}.json").read_bytes())


class ModeReportTest(unittest.TestCase):
    def test_donor_boundaries(self):
        src = "druid=source\nrole=attack\nspec=feral\ntalents=wrong\nactions=shred\nfinger1=ring,id=5"
        result = starter("DRUID_RESTORATION", src)
        self.assertIn("load_default_talents=1", result)
        self.assertIn("finger1=ring,id=5", result)
        self.assertNotIn("shred", result)
        self.assertNotIn("wrong", result)
        with self.assertRaises(ValueError):
            starter("EVOKER_AUGMENTATION", src)

    def test_all_modes(self):
        raw = (ROOT / "ring_market.json").read_bytes()
        market = json.loads(raw)
        official = sources()
        self.assertEqual(len(official), 32)
        profiles = {}
        installed_pairs = sorted(
            {tuple(r["pairs"][0]) for r in load("single")["results"].values()}
        )
        pairs = dict(
            zip(
                installed_pairs,
                quote(dict(market, installed=installed_pairs)),
                strict=True,
            )
        )
        for j, mode in enumerate(PRESETS):
            d = load(mode)
            self.assertEqual(d["encounter"], mode)
            self.assertEqual(d["arguments"], PRESETS[mode].arguments())
            self.assertTrue(d["include_mid1"] and d["separate_baseline"])
            self.assertEqual(d["market_sha256"], sha256(raw).hexdigest())
            self.assertEqual(d["seed"], SEEDS[mode])
            self.assertEqual(d["starter"]["seed"], 760000000 + 3000000 * j)
            for key in ["revision", "build"]:
                self.assertEqual(d[key], MANIFEST[key])
            rows = d["results"]
            self.assertEqual(set(rows), set(MANIFEST["specs"]))
            for spec, row in rows.items():
                with self.subTest(mode=mode, spec=spec):
                    identity = row["profile"], row["sha256"]
                    self.assertEqual(profiles.setdefault(spec, identity), identity)
                    name = MANIFEST["specs"][spec][1]
                    if spec in official:
                        self.assertEqual(identity, official[spec])
                        seed = d["seed"]
                    else:
                        donor = d["starter"]["donors"][name]
                        self.assertEqual(donor["profile"], DONORS[name] + ".simc")
                        self.assertIn(
                            (donor["profile"], donor["sha256"]), official.values()
                        )
                        seed = d["starter"]["seed"]
                    unsupported = {"65", "256", "257", "270", "1468"}
                    if mode == "route":
                        unsupported.update(("73", "66", "250", "262", "268"))
                    self.assertEqual(row["status"] == "failed", spec in unsupported)
                    if row["status"] == "failed":
                        self.assertTrue(row["error"])
                        self.assertNotIn("receipt", row)
                        self.assertNotIn("search", row)
                        if spec in official:
                            self.assertEqual(mode, "route")
                            self.assertIn("fight style", row["error"])
                        continue
                    self.assertEqual(row["status"], "measured")
                    control = row["control"]
                    self.assertTrue(control["actions"] and control["talents"])
                    self.assertTrue(
                        all(
                            w["message"] and w["level"] != "trivial"
                            for w in control["warnings"]
                        )
                    )
                    self.assertTrue(0 < control["seconds"] < 5400)
                    if mode != "route":
                        self.assertEqual(control["seconds"], 120)
                    installed = tuple(row["pairs"][0])
                    plan = pairs[installed]
                    candidates = plan["candidates"]
                    self.assertEqual(row["pairs"], [p["pair"] for p in candidates])
                    self.assertEqual(row["excluded"], plan["excluded"])
                    self.check_search(row, candidates, d["n"], seed + 1000 * int(spec))

    def check_search(self, row, candidates, n, seed):
        result = row["search"]
        self.assertEqual(result["method"], "reference")
        scores = result["scores"]
        self.assertEqual(len(scores), len(candidates))
        for i in range(len(candidates)):
            s = scores[str(i)]
            self.assertEqual((s["seed"], s["n"]), (seed + i, n))
            Sample.from_simc(n, s["dps"], s["se"])
        order = sorted(range(1, len(candidates)), key=lambda i: -scores[str(i)]["dps"])
        final = result["final"]
        self.assertEqual(final["shortlist"], order[:5])
        audit(final, (n,), seed + len(scores), baseline=0)
        leader = final["winner"]
        base = Sample(**final["scores"]["0"])
        best = Sample(**final["scores"][str(leader)])
        self.assertEqual(base.dps, row["baseline_dps"])
        delta = best.dps - base.dps
        self.assertAlmostEqual(row["leader_delta_pct"], 100 * delta / base.dps)
        significant = delta > final["z"] * hypot(best.se, base.se)
        choice = leader if significant and final["resolved"] else 0
        self.assertEqual(row["recommended"], choice)
        self.assertEqual(row["receipt"], candidates[choice])
        self.assertEqual(row["leader_receipt"], candidates[leader])


if __name__ == "__main__":
    for mode in PRESETS:
        d = load(mode)
        rows = [r for r in d["results"].values() if r["status"] == "measured"]
        print(
            mode,
            len(rows),
            sum(len(r["pairs"]) for r in rows),
            sum(len(r["search"]["final"]["scores"]) for r in rows),
            sum(bool(r["control"]["warnings"]) for r in rows),
            sum(bool(r["recommended"]) for r in rows),
            round(d["seconds"] + d["starter"]["seconds"], 2),
            max(d["max_child_rss_kib"], d["starter"]["max_child_rss_kib"]),
        )
