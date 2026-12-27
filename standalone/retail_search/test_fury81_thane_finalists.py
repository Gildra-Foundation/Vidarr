"""Published comparisons must keep identical cohorts and denominators."""

import csv
from statistics import mean
import unittest

from . import fury81_thane_finalists as f
from .test_fury81_thane import rows


class Finalists(unittest.TestCase):
    def test_require_the_whole_validated_cohort(self):
        ref = {(): dict(dps=100, se=1), ("neck=1",): dict(dps=112, se=1)}
        with self.assertRaises(ValueError):
            f.compare(ref, {(): ref[()]}, ref)
        with self.assertRaises(ValueError):
            f.compare(ref, ref, {(): ref[()]})
        short = {(): dict(dps=90, se=2), ("neck=1",): dict(dps=108, se=2)}
        comparison = f.compare(ref, short, ref)
        self.assertEqual(comparison[1]["long_gain_error_pp"], 0)
        self.assertEqual(comparison[1]["short_gain_error_pp"], 8)

    def test_comparable_errors_and_common_baseline(self):
        owned, *finalists = rows("-finalists")
        self.assertEqual(owned["command_sha256"], "owned")
        self.assertEqual(len(finalists), 45)
        self.assertEqual(len({r["command_sha256"] for r in finalists}), 45)
        for row in finalists:
            for field in ("short", "long"):
                value = float(row[field])
                gain = 100 * (value / float(owned[field]) - 1)
                self.assertAlmostEqual(
                    100 * (value / float(row["simc"]) - 1),
                    float(row[field + "_error_pct"]),
                    delta=0.000002,
                )
                self.assertAlmostEqual(
                    gain - float(row["simc_gain"]),
                    float(row[field + "_gain_error_pp"]),
                    delta=0.000002,
                )

        def mae(column):
            return mean(abs(float(row[column])) for row in finalists)

        self.assertAlmostEqual(mae("long_gain_error_pp"), 0.13124, places=5)
        self.assertAlmostEqual(mae("short_gain_error_pp"), 1.56025, places=5)
        changed_base = mean(
            abs(
                100 * (float(r["short"]) / float(owned["long"]) - 1)
                - float(r["simc_gain"])
            )
            for r in finalists
        )
        self.assertAlmostEqual(changed_base, 0.50866, places=5)

    def test_known_winners_and_incomplete_verification(self):
        ranking = rows("-ranking")
        with f.SOURCE.open() as src:
            for row, control in zip(ranking, csv.DictReader(src), strict=True):
                self.assertEqual(row["receipt"], control["receipt"])
                self.assertEqual(row["rows"], control["purchase_controls"])
        self.assertEqual(sum(int(r["rows"]) for r in ranking), 1246)
        self.assertEqual(sum(int(r["checked_in_short_top5"]) for r in ranking), 41)
        self.assertEqual(sum(int(r["winner_rank_short"]) <= 5 for r in ranking), 12)
        self.assertEqual(sum(r["winner_rank_short"] == "1" for r in ranking), 8)

    def test_incoming_effects_cannot_silently_disappear(self):
        row = {"parts": [dict(slot="neck", change=dict(itemId=1), level=175)]}
        for effect, set_id in ((False, 0), (True, 1)):
            item = dict(id=1, ilevel=175, gildra_no_item_effects=effect, set_id=set_id)
            with self.assertRaisesRegex(ValueError, "unverified replacement"):
                f.aggregate(row, {'{"itemId": 1}': item}, {"neck": {}})
