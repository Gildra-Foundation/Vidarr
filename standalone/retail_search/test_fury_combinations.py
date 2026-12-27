import unittest
from .fury_combinations import attach, combine
from .fury_verify import shortlist


def host(auction, slot, price=100):
    return dict(
        realm=1,
        commands=[slot],
        parts=[[slot, "k", auction, price, auction]],
        ratio=1.1,
        cost=price,
    )


class FuryCombinations(unittest.TestCase):
    def test_budget_and_inventory(self):
        a = host(1, "head")
        self.assertIsNone(combine(a, host(1, "chest")))
        self.assertIsNone(combine(a, host(2, "head")))
        self.assertIsNone(combine(a, host(2, "chest", 12500000)))
        self.assertEqual(combine(a, host(2, "chest", 12499900))["cost"], 12500000)

    def test_enchant_match(self):
        a = host(1, "head")
        q = dict(
            realm=1,
            key="k",
            slot="head",
            hostPrice=100,
            auctionId=1,
            kind="enchant",
            simulationId=7961,
            socket=-1,
            price=200,
        )
        result = attach(a, q)
        self.assertEqual(result["cost"], 300)
        self.assertEqual(result["commands"], ["head,enchant_id=7961"])
        for bad in (
            dict(socket=0),
            dict(auctionId=2),
            dict(price=12500000),
            dict(key="other"),
            dict(realm=2),
        ):
            with self.assertRaises(ValueError):
                attach(a, dict(q, **bad))

    def test_tied_native_scores_favor_lower_price(self):
        a, b = host(1, "head"), host(2, "back", 99)
        native = {("head",): (20, 10, 1), ("back",): (40, 20, 1)}
        self.assertEqual(shortlist([a, b], native), [b, a])
