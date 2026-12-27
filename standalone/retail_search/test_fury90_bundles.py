import shutil
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import fury90_bundles as bundles
from .fury90_gems import BUDGET, HOSTS, Offer


def offer(slot, item, stats, units, kind="gem"):
    return Offer(
        slot, kind, item, item, stats[1:], stats[0], 698 if stats[0] else 0, units
    )


class Exhaustive(TestCase):
    def setUp(self):
        # Two gems share a vector. The first is cheaper at one unit, the
        # second sells only one. Mixing both is cheapest at two units.
        gems = (
            offer("NECK", 1, (0, 3, 0, 0, 0), (2, 8, 15)),
            offer("NECK", 2, (0, 3, 0, 0, 0), (3, None, None)),
            offer("NECK", 3, (26, 0, 0, 0, 0), (5, 10, 15)),
            offer("NECK", 4, (32, 0, 0, 0, 0), (8, 16, 24)),
        )
        scrolls = (
            offer("FINGER_1", 5, (0, 3, 0, 0, 0), (1, 9, None), "enchant"),
            offer("FINGER_1", 6, (0, 0, 0, 0, 4), (2, 5, None), "enchant"),
        )
        self.gems = bundles.build(gems, 3, 7)
        self.scrolls = bundles.build(scrolls, 2, 5)
        self.expected = {}
        # Independent labeled positions, including a deliberate empty option.
        for g in product((0, 1, 2, 3, 4), repeat=3):
            if g.count(2) > 1 or g.count(3) + g.count(4) > 1:
                continue
            for h in product((0, 5, 6), repeat=2):
                cost = (
                    (0, 2, 8, 15)[g.count(1)]
                    + 3 * g.count(2)
                    + 5 * g.count(3)
                    + 8 * g.count(4)
                    + (0, 1, 9)[h.count(5)]
                    + (0, 2, 5)[h.count(6)]
                )
                key = (
                    26 * g.count(3) + 32 * g.count(4),
                    3 * (g.count(1) + g.count(2) + h.count(5)),
                    0,
                    0,
                    4 * h.count(6),
                )
                self.expected[key] = min(cost, self.expected.get(key, BUDGET))

    def test_exact_additive_seed_including_partial_and_zero_budgets(self):
        for weights in [(1, 0.5, 0, 0, 1), (0, 0, 0, 0, 0), (-1, 2, 0, 0, -1)]:

            def value(stats):
                return sum(a * b for a, b in zip(weights, stats, strict=True))

            for budget in range(25):
                gem, scroll = bundles.winner(self.gems, self.scrolls, weights, budget)
                item = bundles.quote(
                    self.gems.decode(gem, HOSTS)
                    + self.scrolls.decode(scroll, HOSTS[1:])
                )
                self.assertEqual(
                    (value((item.strength, *item.ratings)), -item.cost),
                    max(
                        (value(v), -p) for v, p in self.expected.items() if p <= budget
                    ),
                )

    def test_replaced_hosts_receive_no_purchases(self):
        g = bundles.build(self.gems.offers, 1, 7)
        s = bundles.build(self.scrolls.offers, 0, 5)
        with patch.object(bundles, "group", side_effect=[g, s]) as group:
            row = bundles.best(
                None, "snapshot", (1, 1, 1, 1, 1), ["FINGER_1", "FINGER_2"]
            )
            self.assertEqual([x.args[3] for x in group.call_args_list], [1, 0])
            self.assertEqual([v.slot for v in row.selected], ["NECK"])

    @skipUnless(shutil.which("rustc"), "requires rustc")
    def test_cheapest_receipt_for_every_feasible_vector(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = bundles.compile_join(root)
            path = root / "prices"
            for budget in (0, 10, 50):
                count = bundles.join(exe, path, self.gems, self.scrolls, budget)
                with patch.object(
                    bundles,
                    "groups",
                    return_value=(HOSTS, HOSTS[1:], self.gems, self.scrolls),
                ):
                    actual = {
                        (v.strength, *v.ratings): v.cost
                        for v in bundles.receipts(root, "test", path)
                    }
                self.assertEqual(count, len(actual))
                self.assertEqual(
                    actual, {k: v for k, v in self.expected.items() if v <= budget}
                )
