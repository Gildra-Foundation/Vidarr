import csv
from pathlib import Path
from unittest import TestCase

from .fury90_maghar import BUFFS, CASES, RATINGS, SEED, counts, opening

CSV = (
    Path(__file__).resolve().parents[2]
    / "docs/gildra-engine/fury90-maghar-simc-m81.csv"
)


class MagharReference(TestCase):
    def test_paired_native_counts_and_rating_order(self):
        with CSV.open() as f:
            rows = list(csv.DictReader(f))
        selected = {
            "off": [],
            "on": [0, 2],
            "armory_off": [],
            "armory_on": [1, 2],
            "tie": [0, 1],
            "dr_cap": [2, 3],
        }
        for (case, n, ratings), row in zip(CASES, rows, strict=True):
            self.assertEqual(
                (row["case"], int(row["fights"]), int(row["seed"])), (case, n, SEED)
            )
            self.assertEqual(tuple(int(row[key]) for key in RATINGS), ratings)
            picks = [int(row[k.removesuffix("_rating") + "_calls"]) for k in RATINGS]
            self.assertEqual(sum(picks), int(row["calls"]))
            self.assertEqual(sum(picks), n if selected[case] else 0)
            self.assertEqual(
                [i for i, count in enumerate(picks) if count], selected[case]
            )

    def test_reject_wrong_buff_window_or_extra_cast(self):
        ratings = CASES[1][2]
        crit = dict(
            spell=BUFFS[0], duration=15, start_count=0.5, expire_count=0.5, uptime=6.25
        )
        mastery = dict(crit, spell=BUFFS[2])
        self.assertEqual(counts([crit, mastery], ratings, 2, True), [1, 0, 1, 0])
        for bad in (
            dict(crit, spell=BUFFS[1]),
            dict(crit, duration=14),
            dict(crit, uptime=12.5),
            dict(crit, expire_count=0),
        ):
            with self.assertRaises(ValueError):
                counts([bad, mastery], ratings, 2, True)
        with self.assertRaises(ValueError):
            counts([crit, mastery, crit], ratings, 2, True)
        with self.assertRaises(ValueError):
            counts([crit], ratings, 2, False)

    def test_require_charge_before_racial_and_no_gcd(self):
        events = [
            dict(name=name, time=0)
            for name in (
                "auto_attack",
                "charge",
                "ancestral_call",
                "recklessness",
                "potion",
                "rampage",
            )
        ]
        events[2]["id"] = 274738
        p = dict(collected_data=dict(action_sequence=events))
        opening(p, True)
        events[3]["time"] = 1
        with self.assertRaises(ValueError):
            opening(p, True)
        events[3]["time"] = 0
        events[1], events[2] = events[2], events[1]
        with self.assertRaises(ValueError):
            opening(p, True)
