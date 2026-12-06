"""Regression and metamorphic checks for auction estimates against equipped gear."""
from random import Random
import unittest

from market_search import shortlists
from player_gear import PlayerGear, Worn
import stat_corners as sc
from test_stat_curves import fit, market, profile, Samples


class WeightAccuracy(unittest.TestCase):
    def setUp(self):
        self.cat,self.book = market([(11,{17:20},10),(11,{17:23},20),(2,{17:50},40)])
        self.cat.enchants = {7:[dict(type=2,stats=[100]),dict(type=11,stats=[0]*17+[10])],
                             8:[dict(type=11,stats=[0]*17+[15])]}
        q = profile()
        q["raid"]["parties"][0]["players"][0]["equipment"]["items"][10] = {"id":1,"enchant":7}
        self.player = PlayerGear(q,self.cat)
        self.old = self.player.original[10]

    def test_replacement_loses_only_fitting_enchant_even_without_upgrade_market(self):
        for upgraded in (False,True):
            if upgraded:
                self.book.improvements = object()
            _,score = shortlists(self.player,self.book,{}, {0:5,17:2},100,{})
            self.assertEqual(score(10,self.old),60)
            self.assertEqual(score(10,Worn(2))-score(10,self.old),-14)
            self.assertEqual(score(10,Worn(1,0,8))-score(10,self.old),10)
            self.assertEqual(score(10,Worn(1)),40)
            self.assertEqual(self.cat.raw_stats(self.old.variant),{17:20})

    def test_calibration_and_boundary_candidates_include_enchant_losses(self):
        domain = {10:[self.old,Worn(2),Worn(1,0,8)]}
        self.assertEqual(sc.all_ranges(self.player,domain,{17:1}),((17,-7,5),))
        self.cat.enchants[8][0]["enchantEffects"] = [1]
        self.assertEqual(sc.all_ranges(self.player,domain,{17:1}),((17,-7,0),))
        self.cat.items[4] = dict(id=4,type=11,scalingOptions={"0":{"stats":{17:16}}})
        from auctions import Buyouts
        book = Buyouts([dict(id=i,item={"id":i},quantity=1,buyout=10) for i in (2,4)],self.cat.resolve)
        model = fit(Samples(lambda x,y,z:min(0,x+7)),((17,-14,0),))
        swaps = sc.boundary_swaps(self.player,book,100,{10:[self.old,Worn(2),Worn(4)]},model,72)
        self.assertIn(Worn(2),[g[10] for g in swaps])

    def test_joint_gain_uses_total_change_including_enchants_and_hand_stats(self):
        model = fit(Samples(lambda x,y,z:min(x,30)),((17,-20,60),))
        weights = model.adjusted({17:1})
        correct = sc.interactions(self.player,model,weights)
        self.cat.items[4] = dict(id=4,type=13,scalingOptions={"0":{"stats":{17:50},"unroundedDps":5}})
        _,score = shortlists(self.player,self.book,{},weights,100,{14:2})
        for slot,item in [(1,Worn(3)),(14,Worn(4))]:
            for new,change in [(Worn(2),-7),(Worn(1,0,8),5),(self.old,0)]:
                pair = [(10,new),(slot,item)]
                dps = 10 if slot==14 else 0
                linear = score(10,new)-score(10,self.old)+score(slot,item)
                self.assertAlmostEqual(linear,weights[17]*(50+change)+dps)
                self.assertAlmostEqual(linear+correct(pair),30+dps)
                self.assertEqual(correct(pair),correct(reversed(pair)))

    def test_stat_location_invariance_generated(self):
        rng = Random(21261)
        for _ in range(50):
            v = rng.randrange(1,30)
            self.cat.enchants[7][1]["stats"][17] = v
            self.cat.items[2]["scalingOptions"]["0"]["stats"][17] = 20+v
            _,score = shortlists(self.player,self.book,{}, {17:2},100,{})
            self.assertEqual(score(10,self.old),score(10,Worn(2)))
            self.assertEqual(sc.all_ranges(self.player,{10:[self.old,Worn(2)]},{17:2}),())

    def test_uncertain_slope_protects_a_cheap_swap_in_both_directions(self):
        # Negative fitted gain is smaller than the paired uncertainty of the slope.
        rows = [dict(stat="StatHitRating",standardError=e) for e in (.1,.7)]
        errors = sc.weight_errors(rows)
        self.assertAlmostEqual(errors[17],.4)
        q = profile()
        q["raid"]["parties"][0]["players"][0]["equipment"]["items"][10] = {"id":2}
        p = PlayerGear(q,self.cat)
        changed = p.original[:10]+(Worn(1),)+p.original[11:]
        model = sc.Corners(((17,-3,0),),(97,100))
        args = p,self.book,100,[p.original,changed],{17:1},model,100,72
        self.assertEqual(sc.screen(*args)[1],1)
        self.assertIn(changed,sc.screen(*args,errors=errors)[0])
        self.assertEqual(sc.screen(*args,errors={17:.01})[1],1)


class SwapCalibration(unittest.TestCase):
    def setUp(self):
        self.cat,self.book = market([(2,{0:8},3),(11,{0:7},5),(11,{0:2},1),(11,{0:3},8)])
        self.player = PlayerGear(profile(),self.cat)
        self.base = self.player.original
        self.a = self.gear(1)
        self.b = self.gear(0,2)
        self.ab = self.gear(1,2)
        self.ac = self.gear(1,3)
        self.ad = self.gear(1,4)

    def gear(self,neck,ring=0):
        g = list(self.base)
        g[1],g[10] = Worn(neck),Worn(ring)
        return tuple(g)

    def test_paired_residual_preserves_interaction_and_checks_receipts(self):
        from swap_calibration import calibrate
        calls = []
        def measure(gears,n):
            self.assertEqual(n,32)
            calls.extend(gears)
            return [[80+j for j in range(n)] for g in gears]
        def estimate(g):
            return {self.a:8,self.b:7,self.ab:19,self.ac:11,self.ad:14}[g]
        pool = [self.base,self.ab,self.ac,self.ad,self.b,self.a]
        def fit(budget):
            return calibrate(self.player,self.book,budget,pool,estimate,measure,
                             [100+j for j in range(750)],1)
        self.assertFalse(fit(2))
        self.assertFalse(calls)
        corrections = fit(100)
        self.assertEqual(calls,[self.a])
        self.assertEqual(corrections(self.ab),-28)
        self.assertEqual(estimate(self.ab)+corrections(self.ab),-9)
        self.assertEqual(corrections(self.b),0)
        self.assertEqual(corrections(self.base),0)

    def test_group_equipment_dependencies_and_reject_noise(self):
        from swap_calibration import calibrate, groups
        self.cat.items[1]["setId"] = self.cat.items[2]["setId"] = 7
        self.assertEqual(len(groups(self.player,self.ab)),1)
        hands = list(self.base)
        hands[14:16] = [Worn(3),Worn(4)]
        self.assertEqual(len(groups(self.player,tuple(hands))),1)
        hands[12:14] = [Worn(3),Worn(4)]
        self.assertEqual(len(groups(self.player,tuple(hands))),2)
        def noisy(gears,n):
            return [[100+(-1)**j*50 for j in range(n)] for g in gears]
        self.assertFalse(calibrate(self.player,self.book,100,[self.ac,self.ad],lambda g:2,
                                   noisy,[100]*750,2))

    def test_reorder_keeps_diversity_and_both_objectives(self):
        from swap_calibration import prioritize
        pool = [self.base,self.a,self.ab,self.ac,self.ad,self.b]
        estimates = {self.a:-10,self.ab:-40,self.ac:6,self.ad:10,self.b:1}
        ranked = prioritize(self.player,self.book,100,pool,estimates.get,6)
        self.assertEqual(set(ranked),set(pool))
        self.assertEqual(ranked[0],self.base)
        self.assertLess(ranked.index(self.ad),ranked.index(self.ab))
        self.assertLess(ranked.index(self.ac),ranked.index(self.ab))

    def test_quick_reuses_probes_and_full_visits_all_baskets(self):
        from market_search import run
        rows = [(kind,{17:5*i,0:12-i},2*i+1) for kind in (2,11) for i in range(1,11)]
        cat,book = market(rows)
        class Observe(Samples):
            def __init__(self):
                super().__init__(lambda x,y,z:min(x,30)+y,cat)
                self.previews = set()

            def score(self,q):
                p = q["raid"]["parties"][0]["players"][0]
                pair = tuple(p["equipment"]["items"][s].get("id",0) for s in (1,10))
                if q["simOptions"]["iterations"]==32 and any(pair):
                    if pair in self.previews:
                        raise AssertionError("Duplicate preview")
                    self.previews.add(pair)
                values = super().score(q)
                return [v-80 for v in values] if pair[0]==10 else values
        fast,exact = Observe(),Observe()
        quick = run(fast,profile(),cat,book,1,100,[1,10])
        full = run(exact,profile(),cat,book,1,100,[1,10],mode="full")
        self.assertEqual(full["scored"],121)
        self.assertTrue(full["domainExhausted"])
        self.assertFalse(exact.previews)
        for key in ("bestDps","bestValue","scored"):
            self.assertEqual(full["quickComparison"][key],quick[key])
        self.assertLessEqual(len(fast.previews),71+24)
        self.assertGreater(quick["cacheHits"],0)
        self.assertEqual(quick["bestDps"],full["bestDps"])
        self.assertEqual(quick["bestValue"],full["bestValue"])
        self.assertNotEqual(quick["bestDps"],quick["bestValue"])
