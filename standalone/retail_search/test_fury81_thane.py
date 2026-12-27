"""Offline cross-checks of the archived M93 controls."""

import csv
from math import isclose
import unittest

from . import fury81_thane as t


def rows(suffix=""):
    with (t.SOURCE.parent / (t.STEM + suffix + ".csv")).open() as f:
        return list(csv.DictReader(f))


class Thane(unittest.TestCase):
    def test_scoring_rows_reject_incomplete_or_duplicate_results(self):
        full = "damage 0 123\ntotal 123 0.1 2000\n"
        self.assertEqual(t.sample(full)["dps"], 123.0)
        for broken in (
            "",
            "total 123 0.1 2000",
            full + full,
            full + "damage 0 0",
            full.replace("2000", "1"),
            full + "trace 1 charge 101",
            full + "casts invalid nan",
        ):
            with self.assertRaises(ValueError):
                t.sample(broken)

    def test_independent_rng_opening(self):
        trace = [
            (int(row["rust_ms"]), row["rust_action"], float(row["rust_rage"]))
            for row in rows("-opening")
        ]
        self.assertEqual(len(t.opening(trace)), 10)
        for i, bad in ((4, (0, "rampage", 100.0)), (5, (1120, "bloodbath", 30.0))):
            with self.assertRaises(ValueError):
                t.opening(trace[:i] + [bad] + trace[i + 1 :])

    def test_aggregate_damage_and_resource_balance(self):
        base = rows()[0]
        self.assertEqual(base["case"], "owned")
        metrics = rows("-details")
        damage = [r for r in metrics if r["metric"] == "damage"]
        self.assertEqual(len(damage), 19)
        self.assertIn("lightning_strike", {r["name"] for r in damage})
        for col in ("simc", "rust"):
            self.assertAlmostEqual(
                sum(float(r[col]) for r in damage), float(base[col]), delta=0.001
            )
            rage = {r["name"]: float(r[col]) for r in metrics if r["metric"] == "rage"}
            self.assertTrue(0 <= rage["gained"] - rage["spent"] <= 100)
        self.assertEqual(
            {r["name"] for r in metrics if r["metric"] == "casts"},
            {
                "charge",
                "recklessness",
                "potion",
                "rampage",
                "bloodthirst",
                "bloodbath",
                "raging_blow",
                "crushing_blow",
                "execute",
                "odyns_fury",
            },
        )

    def test_exact_native_receipts_and_relative_gain(self):
        with t.SOURCE.open() as f:
            controls = list(csv.DictReader(f))
        base, *receipts = rows()
        self.assertEqual(len(receipts), 12)
        for row, ctl in zip(receipts, controls, strict=True):
            self.assertEqual(row["receipt"], ctl["receipt"])
            self.assertEqual(row["case"], ctl["snapshot"] + "/" + ctl["realm"])
            self.assertEqual(float(row["simc"]), float(ctl["dps"]))
            self.assertEqual(int(row["n"]), t.TRIALS)
            self.assertEqual(int(row["seed"]), t.SEED)
            rust, simc = [
                float(row[col]) / float(base[col]) for col in ("rust", "simc")
            ]
            self.assertTrue(
                isclose(
                    float(row["gain_error_pp"]), 100 * (rust - simc), abs_tol=0.00002
                )
            )
