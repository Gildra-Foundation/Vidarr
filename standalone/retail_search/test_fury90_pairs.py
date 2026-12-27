from dataclasses import replace
from itertools import product
from pathlib import Path
from random import Random
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from .fury90_inputs import BUDGET, Placement, quote
from .fury90_pairs import pairs


@skipUnless(shutil.which("rustc"), "rustc required")
class ExactPairs(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.exe = Path(tmp.name) / "pairs"
        subprocess.run(
            [
                "rustc",
                "--edition=2021",
                Path(__file__).with_name("gear_pairs.rs"),
                "-o",
                cls.exe,
            ],
            check=True,
        )

    def test_compare_every_pair_with_independent_receipt_quote(self):
        rng = Random(72)

        def rule(i):
            return dict(
                itemId=i,
                uniqueEquipped=i % 3 == 0,
                limitCategoryId=i % 5,
                limitQuantity=2,
            )

        base = [dict(rule(i), slotType=str(i)) for i in range(1, 6)]
        groups = {r["slotType"]: [] for r in base}
        for n in range(60):
            price = rng.randrange(1, BUDGET)
            lots = [(price, 100 + n)]
            if n % 2:
                lots.append((rng.randrange(price, BUDGET + 1), 200 + n))
            p = Placement(
                "",
                str(n),
                "",
                rng.randrange(1, 200),
                tuple(lots),
                rule(rng.randrange(1, 25)),
                None if n % 7 == 0 else object(),
            )
            for slot in rng.sample(list(groups), 3):
                groups[slot].append(replace(p, slot=slot))

        offers = sum(groups.values(), [])
        rows = list(pairs(self.exe, base, offers))
        self.assertEqual(len(rows), 10)
        for row, best in rows:
            expected = []
            direct = repeated = 0
            for a, b in product(groups[row["left"]], groups[row["right"]]):
                receipt = quote(base, [a, b])
                if receipt:
                    expected.append((-(a.level + b.level), receipt[0], a.key, b.key))
                    direct += int(a.item is not None and b.item is not None)
                    repeated += int(a.key == b.key)
            self.assertEqual(row["affordable"], len(expected))
            self.assertEqual(row["repeated"], repeated)
            self.assertEqual(row["direct"], direct)
            self.assertEqual(
                min(expected),
                (
                    -row["highest_level_sum"],
                    row["lowest_cost_at_highest"],
                    best[0].key,
                    best[1].key,
                ),
            )

    def test_every_price_breakpoint_and_effect_branch(self):
        from .fury90_projection import project, signal
        from .fury_slot_combat import Item

        base = [
            dict(slotType=s, itemId=i, uniqueEquipped=False)
            for i, s in enumerate(("a", "b"), 1)
        ]
        items = []
        values = {}
        rng = Random(81)
        for i in range(50):
            id = i % 13 + 1
            r = dict(
                itemId=id,
                uniqueEquipped=(id == 1),
                limitCategoryId=341 if id % 3 == 0 else 0,
                limitQuantity=3,
            )
            price = rng.randrange(1, BUDGET)
            lots = (
                ((price, i + 1), (price + 20, i + 51)) if i % 2 else ((price, i + 1),)
            )
            item = Item(id, 10, (0, 0, 0, 0), 0, ()) if i % 5 else None
            for slot in ("a", "b"):
                cmd = f"{slot}-{i}"
                items.append(Placement(slot, str(i), cmd, 1, lots, r, item))
                values[cmd] = signal(0.8 + rng.randrange(10) / 50)
        ((row, _, front),) = project(self.exe, base, items, values, 341)
        self.assertLess(row["direct_classes"], row["direct"])

        def key(picks):
            return sum(p.equip["limitCategoryId"] == 341 for p in picks), any(
                p.item is None for p in picks
            )

        expected = {}
        for picks in product(items[::2], items[1::2]):
            receipt = quote(base, picks)
            if receipt:
                cost, _ = receipt
                score = sum(values[p.command] for p in picks)
                d = expected.setdefault(key(picks), {})
                d[cost] = max(score, d.get(cost, score))
        actual = {}
        for cost, score, picks in front:
            self.assertEqual(quote(base, picks)[0], cost)
            actual.setdefault(key(picks), []).append((cost, score))
        self.assertEqual(actual.keys(), expected.keys())
        for k, options in expected.items():
            best = float("-inf")
            points = []
            for cost, score in sorted(options.items()):
                if score > best:
                    best = score
                    points.append((cost, score))
            self.assertEqual(actual[k], points)

    def test_both_hosts_leave_before_choosing_new_pieces(self):
        base = [
            dict(slotType=s, itemId=i, uniqueEquipped=True)
            for i, s in enumerate(("a", "b"), 1)
        ]
        x = Placement("a", "x", "", 2, ((2, 4),), base[1], None)
        y = Placement("b", "y", "", 2, ((3, 5),), base[0], None)
        self.assertIsNone(quote(base, [x]))
        ((row, best),) = pairs(self.exe, base, [x, y])
        self.assertEqual(row["affordable"], 1)
        self.assertEqual(best, (x, y))
        with self.assertRaises(ValueError):
            list(pairs(self.exe, base, [x, replace(y, lots=x.lots)]))
