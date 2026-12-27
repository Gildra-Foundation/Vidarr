from pathlib import Path
import unittest
from unittest.mock import patch

from . import fury_lust_reference as ref


class BloodlustControls(unittest.TestCase):
    def test_only_override_changes_between_paired_fights(self):
        args = ["armory.simc", "deterministic=1", "report_details=0"]
        off, on = [ref.options(args, active) for active in (0, 1)]
        self.assertEqual(off[:-1], on[:-1])
        self.assertEqual(off[-1], "override.bloodlust=0")
        self.assertEqual(on[-1], "override.bloodlust=1")
        self.assertEqual(on[3], "optimal_raid=0")
        self.assertCountEqual(
            on[4:-1],
            [
                "food=disabled",
                "flask=disabled",
                "potion=disabled",
                "augmentation=disabled",
            ],
        )

    def test_one_complete_window_required(self):
        buff = dict(
            name="bloodlust",
            spell=2825,
            start_count=1,
            expire_count=1,
            duration=40,
            default_value=0.3,
            uptime=100 / 3,
        )
        self.assertEqual(ref.uptime([], 0), 0)
        self.assertAlmostEqual(ref.uptime([buff], 1), 100 / 3)
        for buffs, flag in (
            ([], 1),
            ([buff], 0),
            ([buff, buff], 1),
            ([dict(buff, uptime=32.0)], 1),
            ([dict(buff, default_value=0.2)], 1),
        ):
            with self.assertRaises(ValueError):
                ref.uptime(buffs, flag)

    def test_fixed_auctions_must_match_exactly_once_and_be_set_neutral(self):
        rows = [
            ("encoded", (realm, "k", [auction, 10, 1], slot, 7, [], []))
            for slot, realm, auction, _ in ref.SWAPS
        ]
        with patch.object(ref, "offers", return_value=rows[::-1]):
            loaded = list(ref.cases(Path(".")))
        self.assertEqual(loaded[0]["case"], "base")
        self.assertEqual([x["auction"] for x in loaded[1:]], [s[2] for s in ref.SWAPS])
        changed = ("encoded", (*rows[0][1][:-2], [1234], []))
        for bad in (rows[1:], rows + [rows[0]], [changed] + rows[1:]):
            with patch.object(ref, "offers", return_value=bad), self.assertRaises(
                ValueError
            ):
                list(ref.cases(Path(".")))
