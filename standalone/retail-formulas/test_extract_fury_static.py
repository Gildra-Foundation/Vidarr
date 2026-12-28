import csv
from itertools import product
import unittest

import extract_fury_static as market


class StaticIntake(unittest.TestCase):
    def test_equipped_and_every_offer_match_the_realm(self):
        self.verify_realm(
            market.REALM,
            market.FIXTURE,
            [148, 126],
            [(10_000_000, 10537, 3579), (25_000_000, 18648, 5476)],
        )
        self.verify_realm(
            market.US,
            market.FIXTURE.parent / "us-3676/market.tsv",
            [59, 75],
            [(10_000_000, 1555, 465), (25_000_000, 4425, 1790)],
        )

    def verify_realm(self, realm, path, sizes, limits):
        actual = market.auctions(realm)
        options = {s: [] for s in market.SLOTS}
        lots = set()
        with path.open() as src:
            data = csv.reader(src, delimiter="\t")
            self.assertEqual(next(data), market.HEADER)
            for slot, *fields in data:
                lot, item, price, quantity, *stats = map(int, fields)
                self.assertEqual(len(stats), 6)
                self.assertGreaterEqual(min(stats), 0)
                if lot == 0:
                    self.assertFalse(options[slot])
                    self.assertEqual(
                        (slot, lot, item, price, quantity, *stats),
                        market.equipped(slot),
                    )
                else:
                    self.assertNotIn(lot, lots)
                    lots.add(lot)
                    source = actual[lot]
                    self.assertEqual(
                        (item, price, quantity),
                        (source["item"]["id"], source["buyout"], source["quantity"]),
                    )
                options[slot].append((price, stats))
        self.assertEqual(len(lots), sum(sizes) - 2)
        self.assertEqual([len(options[k]) for k in ("head", "chest")], sizes)
        # Counts include keeping the equipped item. Restrict prices before
        # collapsing duplicate stat vectors.
        for limit, n, total in limits:
            feasible = [
                tuple(x + y for x, y in zip(a, b, strict=True))
                for (p, a), (q, b) in product(options["head"], options["chest"])
                if p + q <= limit
            ]
            self.assertEqual((len(feasible), len(set(feasible))), (n, total))

    def test_effects_requirements_and_unknown_stats_are_excluded(self):
        row = (
            "72 thane 0 stats 100 81 3 4 4 1 0".split()
            + ["0"] * 46
            + ["gear"]
            + ["0"] * 8
        )
        for i, k in enumerate(market.STATS, 1):
            row[11 + k] = str(i)
        self.assertEqual(market.classify("head", row), ("accepted", (1, 2, 3, 4, 5, 6)))
        for index, value in [
            (5, "82"),
            (8, "3"),
            (9, "5"),
            (10, "1"),
            (11, "-2"),
            (32, "1"),
            *[(i, "1") for i in range(58, 66)],
        ]:
            with self.subTest(index=index):
                bad = row.copy()
                bad[index] = value
                self.assertIsNone(market.classify("head", bad)[1])
        self.assertEqual(market.classify("head", row + ["12345"]), ("effects", None))
        self.assertEqual(
            market.classify("head", ["72", "thane", "0", "fallback", "OutOfRange"]),
            ("fallback", None),
        )
        with self.assertRaises(ValueError):
            market.classify("head", row[:-1])

    def test_modified_variants_and_prices_never_join(self):
        auction = dict(
            id=19, item=dict(id=42, bonus_lists=[92, 95]), quantity=1, buyout=300
        )
        change = dict(
            slot="head", itemId=42, bonusIds=[92, 95], contextId=0, modifiers=[]
        )
        offer = dict(change=change, slots=["HEAD"], lot=[19, 300, 1])
        market.verify_offer(offer, auction)
        for override in [
            dict(change=dict(change, bonusIds=[95, 92])),
            dict(lot=[19, 299, 1]),
            dict(lot=[19, 300, 2]),
            dict(slots=["CHEST"]),
        ]:
            with self.assertRaises(ValueError):
                market.verify_offer(dict(offer, **override), auction)
