"""Reconcile single and repeated owned copies against the original inventory."""

import unittest
from copy import deepcopy

from market_search import run
from native_loot import verified_swaps
from player_gear import PlayerGear, Worn


class InventoryReceipt(unittest.TestCase):
    def setUp(self):
        from test_market_search import Fights, Picker

        case = Picker()
        case.setUp()
        case.catalog.items[3].pop("unique")
        self.player = PlayerGear(case.p, case.catalog)
        self.book = case.book
        self.book.inventory = [{"id": 3}, {"id": 3}]
        self.winner = run(
            Fights(),
            case.p,
            case.catalog,
            self.book,
            1,
            0,
            [10, 11],
            "full",
            iterations=4,
        )["bestDps"]
        self.assertEqual(
            [x["acquisition"] for x in self.winner["changes"]], ["owned", "owned"]
        )

    def verify(self, winner):
        return verified_swaps(self.player, self.book, winner, 0, [10, 11])

    def test_inventory_is_credited_once_and_not_mutated(self):
        original = self.player.owned.copy()
        self.assertEqual(self.verify(self.winner), self.winner["changes"])
        self.assertEqual(self.player.owned, original)
        self.player.owned[Worn(3)] = 2
        self.book.inventory.pop()
        with self.assertRaises(ValueError):
            self.verify(self.winner)
        self.assertEqual(self.player.owned[Worn(3)], 2)

    def test_wrong_item_variant_or_quantity_is_rejected(self):
        for other in (
            [],
            [{"id": 2}],
            [{"id": 3, "enchant": 22}],
            [{"id": 3, "randomSuffix": 1}],
        ):
            self.book.inventory = [{"id": 3}] + other
            with self.subTest(other=other), self.assertRaises(ValueError):
                self.verify(self.winner)

    def test_no_invented_origin_or_payment(self):
        for patch in (
            {"sources": [{"npcId": 1}]},
            {"acquisition": "loot"},
            {"acquisition": "market"},
        ):
            result = deepcopy(self.winner)
            result["changes"][0].update(patch)
            with self.assertRaises(ValueError):
                self.verify(result)
        for patch in ({"lots": [12]}, {"copper": 1}, {"purchases": [{"id": 12}]}):
            with self.assertRaises(ValueError):
                self.verify(self.winner | patch)
