"""Contract checks without SimC, DBC files or precomputed item answers."""

from pathlib import Path
import unittest
from unittest.mock import patch

from . import fury_allocations as allocations, fury90_allocations as slayer
from .fury90_inputs import static
from .fury90_market_join import compatible


def answer(weapon=(), masks=(14, 32, 0), set_id=0):
    attrs = [2, 1, 17] if weapon else [4, 4, 5]
    stats = [0] * 46
    stats[0], stats[27], stats[36] = 15, 21, 46
    header = [72, "slayer", 0, "stats", 123, 90, 3, *attrs, 4138]
    gear = ["gear", 1, set_id, 0, 0, *masks, sum(bool(m) for m in masks)]
    return " ".join(map(str, [*header, *stats, *weapon, *gear]))


class SlayerAllocations(unittest.TestCase):
    def setUp(self):
        self.change = dict(
            itemId=42,
            contextId=12,
            slot="chest",
            bonusIds=[9, 2, 7],
            modifiers=[dict(type=28, value=52), dict(type=9, value=79)],
        )

    def test_static_item_and_set_combat_are_distinct(self):
        for set_id in (0, 10):
            line = answer(set_id=set_id)
            item = allocations.decode(line, 0, self.change, "slayer")
            self.assertTrue(compatible(line.split(), item))
            self.assertEqual(item["socket_colors"], [7, 6, 0])
            self.assertEqual(item["id"], 42)
            self.assertIs(item["unique_equipped"], True)
            self.assertEqual(static(item, "CHEST") is None, bool(set_id))

    def test_weapon_uses_combat_dps_and_missing_native_damage_is_probed(self):
        line = answer(weapon=(1, 3, 2, 1, 1.125))
        item = allocations.decode(line, 0, self.change, "slayer")
        self.assertTrue(compatible(line.split(), item))
        self.assertEqual(item["gildra_weapon"]["dps"], 1.125)
        for weapon in [(0, 0, 1.8, 0, 0.2), (1, 3, 2, 1, "NaN")]:
            self.assertIsNone(
                allocations.decode(answer(weapon), 0, self.change, "slayer")
            )

    def test_unknowns_and_all_item_spells_need_native(self):
        for line in [
            "72 slayer 0 fallback UnsupportedConversion",
            "72 slayer 0 fallback UnknownTuning",
            answer(masks=(256, 0, 0)),
            answer() + " 1244254 1 0 -1 -1",
            answer(set_id=10) + " 345229 1 0 -1 -1",
        ]:
            self.assertIsNone(allocations.decode(line, 0, self.change, "slayer"))
        with self.assertRaisesRegex(ValueError, "response order"):
            allocations.decode(answer(), 1, self.change, "slayer")
        with self.assertRaisesRegex(ValueError, "constraints"):
            allocations.decode(answer()[:-1] + "3", 0, self.change, "slayer")

    def test_no_item_cache_and_exact_request_order(self):
        root = Path("empty")
        folder = root / "raw"
        exe = root / "market_allocations"
        variants = [self.change, dict(self.change, contextId=7)]
        with patch.object(slayer, "changes", return_value=variants), patch.object(
            allocations,
            "digest",
            side_effect=lambda p: allocations.TABLES[str(p.relative_to(root))],
        ), patch.object(allocations.subprocess, "run") as run:
            run.return_value.stdout = answer() + "\n72 slayer 1 fallback Unsupported\n"
            result = slayer.resolve(root, folder, exe)
            self.assertEqual(
                result, [allocations.decode(answer(), 0, self.change, "slayer"), None]
            )
            self.assertEqual(run.call_args.args[0][0], exe)
            self.assertIn("--gear", run.call_args.args[0])
            self.assertEqual(
                run.call_args.kwargs["input"],
                "72 slayer 0 42 79 52 0 0 0 3 9 2 7\n72 slayer 1 42 79 52 0 0 0 3 9 2 7\n",
            )
            run.return_value.stdout = answer()
            with self.assertRaises(ValueError):
                slayer.resolve(root, folder, exe)
        with patch.object(allocations, "digest", return_value="wrong build"):
            with self.assertRaisesRegex(ValueError, "unverified allocation table"):
                allocations.allocation_rows(root, exe, variants, "slayer", 90)
