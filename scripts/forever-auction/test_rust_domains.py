"""Rust and the independent slot-by-slot interpreter must expose the same choices."""
from unittest import TestCase, skipUnless
from unittest.mock import patch
import gear_core
from market_search import domains, ranking_fields, quick_baskets
from player_gear import Worn, RULES
from stat_corners import all_ranges
from test_gear_core import market


@skipUnless(gear_core.library(), "Build native gear library")
class Domains(TestCase):
    def compare(self, player, book, slots, budget, allowed=None):
        expected = domains(player, book, slots, budget, allowed)
        fields = ranking_fields(player, expected)
        weights = {i: (i+2)/7 for _, i in fields}
        ranges = all_ranges(player, expected, weights)
        with patch.object(player, 'eligible_slots', side_effect=AssertionError("Python class rules")), \
             patch.object(player, 'ranking_stats', side_effect=AssertionError("Python stats")), \
             gear_core.prepare(player, book, slots, budget, allowed) as engine:
            self.assertEqual(expected, engine.options)
            self.assertEqual([i for _,i in fields], engine.fields)
            self.assertEqual(ranges, engine.ranges(weights))
            preview = engine.quick(engine.options, weights, {14:2.,15:.5}, 12, None)
        self.assertEqual(quick_baskets(player,book,expected,weights,budget,12,{14:2.,15:.5}),preview)

    def test_allowed_owned_enchants_and_caps(self):
        for seed in range(10):
            budget = [0,7,17,100][seed%4]
            player,book,opts = market(seed,budget,seed%2 == 0)
            allowed = {s:{w.variant for w in values[::2]} for s,values in opts.items()} if seed%3==0 else None
            self.compare(player,book,list(reversed(opts)),budget,allowed)

    def test_all_class_rules_both_hands_faction_and_professions(self):
        for name, rules in RULES['classes'].items():
            player,book,_ = market(18,100)
            player.rules,player.class_name=rules,name
            for i,item in player.catalog.items.items():
                if item['type']==13:
                    item.update(weaponType=(i//4)%10, handType=1+(i//4)%4)
                if i%7==0: item.update(armorType=i%4+1)
                if i%11==0: item.update(factionRestriction=2)
                if i%13==0: item.update(reqLvl=61)
                if i%17==0: item.update(requiredProfession=7)
                if i%19==0: item.update(classAllowlist=[3,8])
                if i%9==0: item.update(type=14,rangedWeaponType=(i//9)+1)
            for dual in (False,True):
                player.dual_wield = dual
                self.compare(player,book,list(range(17)),100)

    def test_suffix_half_rounding_and_enchant(self):
        player,book,_ = market(7,100,True)
        player.catalog.items[2]["scalingOptions"]["0"].update(randPropPoints=5)
        player.catalog.suffixes[6] = dict(id=6, stats=[-1000, 1000, 5000])
        book.drops[Worn(2,6).variant] = [{}]
        self.compare(player,book,[4,6],100)

    def test_pinned_databases_are_independent_and_released(self):
        a,b = market(7,100),market(2,100)
        one,two = a[0].catalog,b[0].catalog
        with gear_core.pin_catalog(one), gear_core.pin_catalog(two):
            self.assertNotEqual(one.gear_handle, two.gear_handle)
            for player,book,opts in (a,b,a):
                self.compare(player,book,list(opts),100)
            closed=one.gear_handle
        self.assertFalse(hasattr(one,'gear_handle'))
        self.assertFalse(hasattr(two,'gear_handle'))
        one.gear_handle=closed
        with self.assertRaises(ValueError), gear_core.prepare(a[0],a[1],list(a[2]),100):
            self.fail("A closed catalog must not fall back to stale data")

    def test_import_never_calls_interpreted_rules(self):
        import test_exporter_bags
        from owned_items import inventory
        from player_gear import PlayerGear
        example=test_exporter_bags.ExporterBags()
        example.setUp()
        expected=inventory(example.data,example.player)
        with patch.object(PlayerGear,'eligible_slots',side_effect=AssertionError("Python class rules")), \
             patch.object(PlayerGear,'enchant_fits',side_effect=AssertionError("Python enchant rules")), \
             patch.object(PlayerGear,'valid',side_effect=AssertionError("Python compatibility")):
            player=PlayerGear(example.player.request,example.catalog)
            self.assertEqual(expected,inventory(example.data,player))
            example.data["export"]["items"][2]["enchant"]=9999
            self.assertEqual(inventory(example.data,player)[1],1)

    def test_native_ordinal_above_u64_and_seen_on_resume(self):
        import math
        from auctions import Buyouts
        from variants import Variant
        player,_,_=market(2,0)
        player.owned.clear()
        book=Buyouts([])
        for kind in range(1,15):
            for j in range(23):
                base=1000+kind*30+j
                record=dict(type=kind,id=base,scalingOptions={"0":{}})
                if kind==13: record.update(handType=2,weaponType=1)
                if kind==14: record.update(rangedWeaponType=player.rules["ranged"][0])
                player.catalog.items[base]=record
                book.drops[Variant(base)]=[{}]
        with gear_core.prepare(player,book,range(17),0) as job:
            n=math.prod(map(len,job.options.values()))
            self.assertGreater(n,2**64)
            self.assertEqual(job.size,n)
            last=tuple(v[-1] for v in job.options.values())
            seen={last}
            cursor,window,bad,expensive=job.resume(n-15,seen,12)
            self.assertEqual((cursor,len(window),bad,expensive),(n-3,12,0,0))
            cursor,window,bad,expensive=job.resume(cursor,seen,12)
            self.assertEqual((cursor,len(window),bad,expensive),(n,2,0,0))
            self.assertNotIn(last,window)
            with self.assertRaises(ValueError):
                job.resume(n+1,seen,12)
