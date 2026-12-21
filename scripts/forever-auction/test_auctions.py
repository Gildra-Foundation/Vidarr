import unittest
from collections import Counter
from itertools import combinations
from auctions import Buyouts, EquipLimits


def row(i, price, qty, **fields):
    return dict(id=i, item=dict(id=42, **fields), buyout=price, quantity=qty)


class Shopping(unittest.TestCase):
    def test_stack_or_two_distinct_lots(self):
        for stack_price in (7, 11, 50):
            rows = [row(3, 5, 1), row(2, 6, 1), row(4, stack_price, 4), row(1, 0, 1),
                    row(5, 1, 1, bonus_lists=[7])]
            book = Buyouts(rows[::-1])
            for n in range(1, 8):
                oracle = [(sum(r['buyout'] for r in combo), tuple(sorted(r['id'] for r in combo)))
                          for length in range(1, 4) for combo in combinations(rows[:3], length)
                          if sum(r['quantity'] for r in combo) >= n]
                self.assertEqual(book.quote(42, n), min(oracle, default=None))
            self.assertEqual(book.counts, dict(baseBuyout=3, bidOnly=1, nonBasePayload=1))
            self.assertEqual(book.receipt(dict(finger1=42, finger2=42), Counter({42:1}), 5), (5,(3,)))
            self.assertIsNone(book.receipt(dict(finger1=42, finger2=42), Counter({42:1}), 4))

    def test_same_listing_is_only_purchasable_once(self):
        lot = row(607066347, 10000, 1)
        book = Buyouts([lot, dict(reversed(list(lot.items()))), lot.copy()])
        self.assertEqual(book.quote(42, 1), (10000, (607066347,)))
        self.assertIsNone(book.quote(42, 2))
        self.assertEqual(book.counts, {"baseBuyout": 1})
        for diff in (dict(quantity=True), dict(quantity=2), dict(buyout=0), dict(item={"id": 43})):
            with self.assertRaises(ValueError):
                Buyouts([lot, lot | diff])

    def test_slot_restrictions(self):
        limits = EquipLimits({1:dict(unique=True), 2:dict(limitCategory=8), 3:dict(limitCategory=8),
                              4:dict(handType=4), 5:{}, 6:{}})
        self.assertFalse(limits.valid(dict(finger1=1, finger2=1)))
        self.assertFalse(limits.valid(dict(finger1=2, finger2=3)))
        self.assertFalse(limits.valid(dict(main_hand=4, off_hand=5)))
        self.assertTrue(limits.valid(dict(main_hand=4, off_hand=0, finger1=6, finger2=6)))
        with self.assertRaises(ValueError):
            Buyouts([row(1, 5, 1), row(1, 6, 1)])

    def test_auto_clear_offhand_and_tradeoff_in_one_budget(self):
        from auctions import exhaustive

        class Fights:
            def score(self, engine, profile):
                values = {0:0, 1:10, 2:5, 3:21, 4:18, 5:20}
                total = sum(values[i] for i in profile["gear"].values())
                return dict(scores=[total,total], unresolved=[])

        profile = dict(gear=dict(main_hand=1, off_hand=2), iterations=2)
        limits = EquipLimits({1:{}, 2:{}, 3:dict(handType=4), 4:dict(handType=4), 5:{}})
        book = Buyouts([dict(id=i, item=dict(id=i), buyout=price, quantity=1)
                        for i,price in ((3,10_000), (4,1_000), (5,20_001))])
        result = exhaustive(Fights(), "paladin", profile, {"main_hand":[3,4,5]}, book, limits, 20_000)
        self.assertEqual(result["bestDps"]["choice"], (3,0))
        self.assertEqual(result["bestValue"]["choice"], (4,0))
        self.assertEqual(result["bestValue"]["gainPerGold"], 30)
        self.assertEqual(result["counts"]["scored"], 3)
        result = exhaustive(Fights(), "paladin", profile, {"main_hand":[3,4,5]}, book, limits, 999)
        self.assertIsNone(result["bestValue"])
        self.assertEqual(result["bestDps"]["copper"], 0)
