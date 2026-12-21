"""Cross-check the native market index against the independent whole-lot solver."""
from random import Random
import unittest
from unittest.mock import patch

from auctions import Buyouts
import gear_core
from improvements import market_book
from variants import MarketCatalog, Variant


def catalog():
    return MarketCatalog([
        dict(id=1, scalingOptions={"0": {}}),
        dict(id=2, scalingOptions={"0": {}}, randomSuffixOptions=[5, 6]),
        dict(id=3, scalingOptions={"0": {}, "1": {}}),
    ], [dict(id=5), dict(id=6)])


def lot(ident, price=1, quantity=1, **item):
    return dict(id=ident, buyout=price, quantity=quantity, item=item or dict(id=1))


@unittest.skipUnless(gear_core.library(), "Build native gear library")
class MarketTests(unittest.TestCase):
    def compare(self, rows):
        cat = catalog()
        expected = Buyouts(rows, cat.resolve)
        with patch.object(cat, "resolve", side_effect=AssertionError("Python resolution")):
            actual = market_book({"auctions":rows}, cat, False)
        self.assertEqual(expected.counts, actual.counts)
        self.assertEqual(list(expected.by_item), list(actual.by_item))
        for key in expected.by_item:
            self.assertEqual(expected.by_item[key], list(actual.by_item[key]))
            for n in (1, 2):
                self.assertEqual(expected.quote(key, n), actual.quote(key, n))
        return actual

    def test_exact_costs_and_ids_with_duplicates_and_ties(self):
        rng = Random(538695)
        for _ in range(100):
            rows = [lot(i, rng.choice([1, 4, 4, 5, 9, 2**55]), rng.choice([1, 1, 2, 4]))
                    for i in range(1, rng.randrange(2, 14))]
            rng.shuffle(rows)
            self.compare([*rows, dict(reversed(list(rows[0].items())))])
        # Lexicographic ID order can prefer a pair over a stack of equal price.
        book = self.compare([lot(9, 10, 4), lot(1, 6), lot(3, 4)])
        self.assertEqual(book.quote(Variant(1), 2), (10, (1, 3)))
        book.drops[Variant(1)] = [{}]
        book.quote.cache_clear()
        self.assertEqual(book.quote(Variant(1), 2), (0, ()))

    def test_price_index_does_not_materialize_all_offers(self):
        rows = [lot(2**63+i, 2**64-1, 1) for i in range(1, 3)]
        with patch.object(gear_core, "Lot", side_effect=AssertionError("Eager lot conversion")):
            book = market_book({"auctions":rows}, catalog(), False)
            self.assertEqual(book.quote(Variant(1), 2), (2**65-2, (2**63+1, 2**63+2)))
        self.assertEqual([x.copper for x in book.by_item[Variant(1)]], [2**64-1]*2)

    def test_rejections_stay_in_the_same_bucket(self):
        self.compare([lot(1, id=1, bonus_lists=[6]), lot(2, id=2, bonus_lists=[5]),
                      lot(3, id=2, bonus_lists=[6]), lot(4, id=2, bonus_lists=[7]),
                      lot(5, id=2, bonus_lists=[True]), lot(6, id=3), lot(7, id=4),
                      lot(8, id=1, context=4), lot(9, 0), lot(10, id=1, bonus_lists=[]),
                      lot(11, id=2), lot(12, id=2, bonus_lists=None), lot(13, id=1, bonus_lists=None)])

    def test_corrupt_rows_fail_before_search(self):
        for rows in ([lot(1),lot(1, quantity=True)], [lot(0)], [lot(2, -1)],
                     [lot(3, True)], [lot(3, None)], [lot(1, quantity=0)], [lot(2,id=False)]):
            with self.assertRaises(ValueError):
                market_book({"auctions":rows}, catalog(), False)

    def test_consumable_index_and_duplicate_id_policy(self):
        from improvements import Improvements
        cat=catalog()
        cat.enchants[8491]=[dict(effectId=8491,type=5,extraTypes=[7])]
        rows=[dict(id=i,item={"id":252488},quantity=2,unit_price=price)
              for i,price in ((2,9),(3,5),(1,5),(2**54,2**55))]
        rows.append(dict(id=9,item={"id":252488,"bonus_lists":[]},quantity=1,unit_price=1))
        expected=Improvements(rows,cat)
        actual=market_book(dict(auctions=[],commodities=rows),cat,True).improvements
        self.assertEqual(expected.effects,actual.effects)
        self.assertEqual(expected.prices,actual.prices)
        self.assertEqual(expected.options,actual.options)
        self.assertTrue(getattr(actual,"indexed",False))
        for bad in (rows[0],dict(rows[0],id=5,unit_price=0),dict(rows[0],id=6,quantity=True)):
            with self.assertRaises(ValueError):
                market_book(dict(auctions=[],commodities=[*rows,bad]),cat,True)
