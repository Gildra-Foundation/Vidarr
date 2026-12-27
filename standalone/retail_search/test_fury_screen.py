import json
from pathlib import Path
from .fury_build import Native
import tempfile
import unittest
from .fury_screen import offers
from .fury_rank import retained


class FuryScreen(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.name = "eu.fury-warrior"
        v = dict(
            key="k",
            change=dict(
                itemId=1, bonusIds=[20, 21], modifiers=[dict(type=9, value=70)]
            ),
        )
        (self.root / (self.name + ".input.json")).write_text(
            json.dumps(dict(variants=[v]))
        )

    def stream(self, price=10, remove=False):
        path = self.root / "rows"
        path.write_text(
            json.dumps(
                [
                    self.name,
                    42,
                    "k",
                    1,
                    [[7, price, 1], [9, price, 1]],
                    [["TRINKET_2", remove, [123], []]],
                ]
            )
        )
        return list(offers(self.root, path))

    def test_exact_slot(self):
        [(cmd, row)] = self.stream()
        self.assertEqual(
            cmd, "trinket2=,id=1,source=local,drop_level=70,bonus_id=20/21"
        )
        self.assertEqual(row[2], [7, 10, 1])

    def test_refuse_unusable(self):
        with self.assertRaises(ValueError):
            self.stream(price=12500001)
        with self.assertRaises(ValueError):
            self.stream(remove=True)

    def test_simultaneous_losses(self):
        self.assertEqual(
            retained("1\n", [("TRINKET_1", "a"), ("MAIN_HAND", "b"), ("WRIST", "c")]),
            "1 0 344 0 331 0\n",
        )

    def test_market_raid_input_requires_independent_hosts(self):
        self.assertEqual(
            retained("1\n", [("NECK", "a"), ("OFF_HAND", "b")], venom=True),
            "1 344 344 344 0 331 344 0\n",
        )
        self.assertEqual(
            retained("1\n", [("LEGS", "a")], venom=True),
            "1 344 344 344 331 331 0 344\n",
        )
        from .fury_rank import run as rank

        with self.assertRaisesRegex(ValueError, "requires host effects"):
            rank(
                None,
                self.root,
                self.root / "rank",
                20,
                1,
                active=False,
                native_raid=True,
            )

    def test_refuse_pre_correction_budgets_and_engine(self):
        from .fury_rank import run as rank
        from .fury_screen import run as screen
        from unittest.mock import patch

        out = self.root / "rank"
        (self.root / "m69").mkdir()
        (self.root / "m69/answers.txt").write_text("stale")
        with patch("retail_search.fury_rank.profile", return_value=""):
            with self.assertRaisesRegex(ValueError, "unverified market allocations"):
                rank(None, self.root, out, 20, 1, squish=True)
        with self.assertRaisesRegex(ValueError, "wrong binary"):
            screen(
                self.root / "m69/answers.txt",
                self.root,
                out,
                [],
                20,
                1,
                1,
                version=Native.DROPS,
            )

    def test_weapon_budget_includes_oil_and_both_rolls(self):
        from .fury_drop_report import verify_stats

        stats = [0] * 46
        stats[27] = 5
        row = [
            "72",
            "name",
            "key",
            "stats",
            78,
            70,
            2,
            "2",
            4,
            13,
            0,
            *stats,
            22,
            29,
            2.6,
            9.81,
            9.86658,
        ]
        stats[27:29] = [21, 16]
        weapon = dict(minDamage=22, maxDamage=29, speedSeconds=2.6, dps=9.86658)
        gear = dict(
            ilevel=78,
            required_level=70,
            quality=2,
            unknown_bonus_count=0,
            gildra_applied_stats_v1=stats,
            gildra_weapon=weapon,
        )
        verify_stats(row, gear)
        with self.assertRaisesRegex(ValueError, "weapon mismatch"):
            verify_stats(row, dict(gear, gildra_weapon=dict(weapon, maxDamage=28)))
        with self.assertRaisesRegex(ValueError, "incorrect stats"):
            verify_stats(row, dict(gear, ilevel=532))
