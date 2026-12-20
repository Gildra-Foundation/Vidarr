"""Both search modes must consume physical copies exactly as the independent oracle."""
from random import Random
from unittest import TestCase,skipUnless
from test_gear_core import market
from loot_sources import changes_for
from player_gear import Worn
import gear_core


@skipUnless(gear_core.library(),"Build libgear.so")
class PaymentTests(TestCase):
    def compare(self, player, book, budget, slots):
        rng = Random(231)
        with gear_core.prepare(player,book,slots,budget) as job:
            samples = []
            for _ in range(250):
                g = list(player.original)
                for slot,items in job.options.items():
                    g[slot]=rng.choice(items)
                samples.append(tuple(g))
            samples.extend(job.quick(job.options,{0:2,1:.4},{},32,None))
            for gear,invoice in zip(samples,job.receipts(samples),strict=True):
                expected=player.receipt(gear,book,budget)
                if not player.valid(gear):
                    self.assertFalse(invoice.valid)
                elif expected is None:
                    self.assertTrue(invoice.valid)
                    self.assertIsNone(invoice.price)
                else:
                    self.assertTrue(invoice.valid)
                    self.assertEqual(expected,(invoice.price,invoice.ids))
                    self.assertEqual(changes_for(player,gear,book),invoice.changes(player,gear,book))
                    if hasattr(book,'improvements'):
                        self.assertEqual(book.improvements.payment(player,gear,book,budget,details=True),invoice.enhancements())

    def test_inventory_costs_auctions_enchants_and_category_conflicts(self):
        for seed in range(10):
            budget=[0,5,50,100][seed%4]
            player,book,opts=market(seed,budget,seed%2==1)
            player.owned.update([Worn(6,0,8491),Worn(3)])
            self.compare(player,book,budget,list(opts))

    def test_overlapping_enchant_products_share_inventory(self):
        player,book,opts=market(1,100,True)
        source=book.improvements
        product=next(iter(source.effects))
        from improvements import PERMANENT
        alternative=next(i for i in PERMANENT if i!=product)
        source.prices[alternative]=[(9,100000000000000002,1)]
        source.effects[alternative]=dict(source.effects[product],extraTypes=[])
        source.options[5].append(alternative)
        source.by_equipment.clear()
        source.prices[product]=[(3,600,1)]
        self.compare(player,book,100,[4,6])
