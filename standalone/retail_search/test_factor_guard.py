"""Limits of the retained-ring approximation on the controlled hunter profile."""

import json
import unittest
from .depth import SEEDS
from .factor_guard import corrected, discrepancy, groups
from .factors import design
from .mixed import ROOT
from .final import Sample
from .test_depth import read
from .test_factors import errors, load


def audit():
    data, report = load("hunter")
    guard = json.loads((ROOT / "guard_hunter.json").read_bytes())
    return data["rows"], report, guard


class GuardTest(unittest.TestCase):
    def test_retained_equivalence_and_native_fallback(self):
        rows, report, guard = audit()
        paired = json.loads(read("_paired"))["scores"]
        retained = groups(rows)
        self.assertEqual(len(retained), 40)
        for group in retained:
            for i in group:
                self.assertEqual(paired[group[0]], paired[i])
        indices = design(rows)
        controls = [
            g[0] for g in retained if g[0] and indices[1][g[0]][2] == indices[0]
        ]
        samples = guard["samples"]
        self.assertEqual([s["i"] for s in samples[: len(controls)]], controls)
        failed = [
            s["i"] for s in samples[: len(controls)] if discrepancy(report, s, indices)
        ]
        self.assertEqual(guard["failed"], failed)
        self.assertTrue(failed)
        self.assertCountEqual(
            [s["i"] for s in samples], [g[0] for g in retained if g[0]]
        )
        for s in samples:
            self.assertEqual(s["seed"], SEEDS["hunter"] + 6000000 + s["i"])
            self.assertEqual(s["n"], 750)
            Sample.from_simc(s["n"], s["dps"], s["se"])
        scores = corrected(rows, report, guard)
        excluded = {p["i"] for p in report["probes"]}
        self.assertLess(
            errors(rows, scores, excluded)["gain"],
            errors(rows, report["scores"], excluded)["gain"],
        )
        guard["samples"][0]["dps"] *= 2
        with self.assertRaisesRegex(ValueError, "fresh native confirmation"):
            corrected(rows, report, guard)


if __name__ == "__main__":
    rows, report, guard = audit()
    scores = corrected(rows, report, guard)
    excluded = {p["i"] for p in report["probes"]}
    print("hybrid", errors(rows, scores, excluded))
    print("unmeasured", errors(rows, scores, excluded.union(*groups(rows))))
