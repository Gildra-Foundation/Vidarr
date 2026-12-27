from dataclasses import replace
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from . import fury90_upgrade_ladder as pricing
from .fury90_bundles import build
from .fury90_gems import HOSTS, quote
from .fury90_mixed import Market
from .fury90_outfits import Outfit
from .fury90_projection import signal
from .test_fury90_bundles import offer
from .test_fury90_picker import pick


class PurchasedJewelry(TestCase):
    def setUp(self):
        self.items = []
        self.gems = (
            offer("NECK", 1, (0, 3, 0, 0, 0), (2, 9, 15)),
            offer("NECK", 2, (5, 0, 0, 0, 0), (4, 7, 9)),
        )
        self.chants = (
            offer("FINGER_1", 3, (0, 4, 0, 0, 0), (3, 12, None), "enchant"),
            offer("FINGER_1", 4, (0, 7, 0, 0, 0), (5, None, None), "enchant"),
        )
        for slot in HOSTS:
            self.items.extend(replace(v, slot=slot) for v in self.gems)
            if slot != "NECK":
                self.items.extend(replace(v, slot=slot) for v in self.chants)
        # One ring accepts only a weaker enchant, the other only strong.
        groups = [
            (),
            tuple(v for v in self.items if v.slot == "FINGER_1" and v.item != 4),
            (replace(self.chants[1], slot="FINGER_2"),),
        ]
        with patch.object(pricing, "pool", return_value={v.key: v for v in self.items}):
            self.ladders = pricing.Ladders(None, "EU", groups, (1, 1, 1, 1, 1), 100)
        patcher = patch.object(
            pricing, "group", side_effect=lambda r, s, k, n: build(self.gems, n, 7)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_exact_on_changed_and_retained_hosts_for_all_budgets(self):
        for signature in (
            2 << 8,
            3 << 16,
            (2 << 8) | (3 << 16),
            1 | (2 << 8) | (3 << 16),
        ):
            hosts, changed = self.ladders.hosts(signature)
            slots = [
                [None, *[v for v in hosts[s] if v.kind == kind]]
                for s in HOSTS
                for kind in ("gem", "enchant")
            ]
            valid = []
            for assignment in product(*slots):
                selected = [v for v in assignment if v]
                if not any(v.slot in changed for v in selected):
                    continue
                try:
                    choice = quote(selected)
                except ValueError:
                    continue
                valid.append(
                    (
                        signal(1 + (choice.strength + sum(choice.ratings)) / 100000),
                        -choice.cost,
                    )
                )
            for budget in range(34):
                expected = max((p for p in valid if -p[1] <= budget), default=None)
                result = self.ladders.best(signature, budget)
                self.assertEqual(
                    expected, (result[0], -result[1].cost) if result else None
                )
                if result:
                    self.assertTrue(any(v.slot in changed for v in result[1].selected))
                    self.assertTrue(all(v in hosts[v.slot] for v in result[1].selected))

    def test_no_upgrade_to_unverified_or_incompatible_host(self):
        a, b = pick("NECK", 1), pick("FINGER_1", 2)
        source = dict(hosts=[(b.slot, b.key, 1)], gaps=[(a.slot, a.key, "effects")])
        market = Market(source, [a, b], self.ladders)
        self.assertIsNone(self.ladders.best(market.signature([a]), 100))
        with self.assertRaises(ValueError):
            market.verify(Outfit((a, b), (), quote([self.chants[1]])), 0)
        with self.assertRaises(ValueError):
            Market(source, [a], self.ladders)

    def test_require_matching_stock_for_repeated_scroll(self):
        a = self.chants[0]
        b = replace(a, slot="FINGER_2", units=(3, 8, 12))
        with self.assertRaises(ValueError):
            pricing.scroll_frontier([a], [b], set(), (1,) * 5)
