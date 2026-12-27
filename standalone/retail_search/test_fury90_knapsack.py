from dataclasses import replace
from itertools import product
from pathlib import Path
from random import Random
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from .fury90_gems import Offer, quote as gems
from .fury90_inputs import BUDGET, Placement, quote
from .fury90_knapsack import blocks, plan, signal
from .fury90_outfits import Outfit
from .fury_slot_combat import Item

GEM = Offer(
    "NECK", "gem", 240874, 240874, (12, 5, 0, 0), 0, 0, (1_000_000, 2_500_000, None)
)
SCROLL = Offer(
    "FINGER_1", "enchant", 7995, 243985, (24, 0, 0, 0), 0, 0, (500000, 1000000, 1500000)
)


def equip(ident, cat=0):
    return dict(
        itemId=ident,
        uniqueEquipped=ident % 4 == 0,
        limitCategoryId=cat,
        limitQuantity=2,
    )


def brute(base, by_slot, options, scores):
    best = {}
    for choice in product(*[[None, *items] for items in by_slot.values()]):
        active = tuple(p for p in choice if p)
        if not active:
            continue
        receipt = quote(base, active)
        if not receipt:
            continue
        cost = receipt[0]
        changed = {p.slot for p in active}
        for bundle in [None, *options]:
            if bundle and any(v.slot in changed for v in bundle.selected):
                continue
            price = cost + (bundle.cost if bundle else 0)
            if price > BUDGET:
                continue
            value = sum(signal(scores[(p.command,)]) for p in active)
            if bundle:
                value += signal(scores[tuple(sorted(bundle.commands))])
            key = len(active)
            best[key] = max(best.get(key, (float("-inf"), 0)), (value, -price))
    return best


@skipUnless(shutil.which("rustc"), "rustc required")
class JointProjection(TestCase):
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

    def test_exact_budget_and_every_depth_against_cartesian_search(self):
        slots = ("HEAD", "NECK", "FINGER_1", "FINGER_2", "MAIN_HAND", "OFF_HAND")
        base = [dict(equip(10_000 + i), slotType=slot) for i, slot in enumerate(slots)]
        ring = replace(GEM, slot="FINGER_1")
        options = [gems([GEM]), gems([SCROLL, ring]), gems([SCROLL, GEM, ring])]
        for seed in range(3):
            rng = Random(seed + 72)
            offers = []
            by_slot = {s: [] for s in slots}
            rows = {}
            scores = {}
            for i, slot in enumerate(slots):
                for j in range(3):
                    # Both hands share stock. Rings include a unique variant.
                    group = i if i < 2 else i // 2 * 2
                    n = group * 10 + j + 2
                    price = 900000 + n * 17000
                    lots = (
                        ((price, n), (price + 5000000, 100 + n))
                        if j == 0
                        else ((price, n),)
                    )
                    item = Item(n, 5, (1, 2, 3, 4), 0, ()) if j != 2 else None
                    p = Placement(
                        slot,
                        str(n),
                        f"{slot}={n}",
                        100 + j,
                        lots,
                        equip(n, 341 if j == 1 else 0),
                        item,
                    )
                    offers.append(p)
                    by_slot[slot].append(p)
                    outfit = Outfit((p,), quote(base, [p])[1])
                    rows[outfit.commands] = outfit
                    scores[outfit.commands] = (
                        rng.uniform(0.96, 1.04) if j != 1 else 1.04
                    )
            for option in options:
                outfit = Outfit((), (), option)
                rows[outfit.commands] = outfit
                scores[outfit.commands] = 1 + 0.01 * len(option.selected)
            expected = brute(base, by_slot, options, scores)
            selected, stats = plan(base, offers, rows, scores, self.exe)
            self.assertEqual(len(stats), 15)
            actual = {}
            for outfit, reasons in selected.values():
                self.assertEqual(outfit.parts, quote(base, outfit.picks)[1])
                self.assertLessEqual(outfit.cost, BUDGET)
                if "depth" not in reasons:
                    continue
                value = sum(signal(scores[(p.command,)]) for p in outfit.picks)
                if outfit.enhancements:
                    value += signal(scores[tuple(sorted(outfit.enhancements.commands))])
                actual[len(outfit.picks)] = value, -outfit.cost
            self.assertEqual(actual, expected)
            self.assertEqual(set(actual), set(range(1, 7)))

    def test_reject_unmodeled_coupling(self):
        base = [
            dict(equip(i), slotType=slot) for i, slot in enumerate(("HEAD", "CHEST"), 1)
        ]
        with self.assertRaisesRegex(ValueError, "spans"):
            blocks([base[0], dict(base[1], itemId=1)], [])
        with self.assertRaisesRegex(ValueError, "cross-group"):
            blocks([dict(v, limitCategoryId=23) for v in base], [])
        for value in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                signal(value)
