from copy import deepcopy
import tempfile
import unittest

from auctions import Buyouts
from market_jobs import Jobs, WeightCache, demos
from market_search import import_request, quick_baskets, run
from player_gear import PlayerGear, Worn
from stat_corners import Corners, calibrate, ranges, screen
from variants import MarketCatalog


class Combat:
    def __init__(self,catalog):
        self.catalog = catalog
        self.points = []

    def score(self, req):
        player = req["raid"]["parties"][0]["players"][0]
        stats = list(player.get("bonusStats",{}).get("stats",[])) + [0]*39
        for item in player["equipment"]["items"]:
            if item:
                for k,v in self.catalog.raw_stats(Worn.from_item(item).variant).items():
                    stats[k] += v
        x,y,z = stats[:3]
        if req["simOptions"]["iterations"]==96:
            self.points.append((x,y,z))
        return [100+2*x+y+z+x*y]*req["simOptions"]["iterations"]


class StatCorners(unittest.TestCase):
    def setUp(self):
        self.profile = import_request(demos()["mage-fire"])
        p = self.profile["raid"]["parties"][0]["players"][0]
        p["equipment"]["items"] = [{} for _ in range(17)]
        p.pop("bonusStats",None)
        stats = [{0:10},{1:6},{2:3},{0:2},{0:4,1:3}]
        self.catalog = MarketCatalog([dict(id=i,name=str(i),type=11,
            scalingOptions={"0":{"stats":s}}) for i,s in enumerate(stats,1)],[])
        self.book = Buyouts([dict(id=i,item={"id":i},quantity=1,buyout=c)
                            for i,c in enumerate([100,50,40,1,90],1)],self.catalog.resolve)
        self.engine = Combat(self.catalog)

    def search(self, **kwargs):
        return run(self.engine,self.profile,self.catalog,self.book,1,kwargs.pop("budget",100),
                   slots=[10],**kwargs)

    def test_same_joint_points_across_changed_auction_limits(self):
        with tempfile.TemporaryDirectory() as state:
            jobs=Jobs(state)
            jobs.initialize()
            cache=WeightCache(jobs,"alice","build")
            def measure(hi,store):
                return calibrate(self.engine,dict(self.profile,simOptions={}),
                    ((0,0,hi),(1,-5,6),(2,0,4)),"mage",store,lambda *_:None,with_cost=True)
            self.assertEqual(measure(5,cache)[3],768)
            self.engine.points.clear()
            model,_,reused,cost=measure(9,cache)
            self.assertFalse(reused)
            self.assertEqual(cost,384)
            self.assertEqual(len(self.engine.points),4)
            self.assertTrue(all(x==9 for x,y,z in self.engine.points))
            self.assertEqual(model,measure(9,None)[0])
            self.assertEqual(measure(9,cache)[2:],(True,0))

    def test_factorial_contrasts_and_conditional_gain(self):
        before = deepcopy(self.profile)
        model,_,_ = calibrate(self.engine,dict(self.profile,simOptions={}),
                              ((0,0,10),(1,0,6),(2,0,3)),"a",None,lambda *a:None)
        self.assertEqual(len(set(self.engine.points)),8)
        self.assertEqual(model.adjusted({0:2,1:1,2:1,5:7}),{0:5,1:6,2:1,5:7})
        self.assertEqual(model.interpolate({0:4,1:3}),123)
        self.assertEqual(model.interpolate({0:4,1:0}),108)
        self.assertIsNone(model.interpolate({0:11}))
        self.assertEqual(self.profile,before)

    def test_ranges_add_slot_deltas_without_equipment_product(self):
        player = PlayerGear(self.profile,self.catalog)
        self.catalog.items[5]["itemEffects"] = [1]
        choices = {i:[Worn(),Worn(1),Worn(5)] for i in [10,11,14]}
        self.assertEqual(ranges(player,choices,{0:2,1:1}),((0,0,20),))
        self.assertEqual(ranges(player,choices,{0:0}),())
        self.assertEqual(ranges(player,{14:[Worn(1)]},{0:1}),())

    def test_guard_preserves_disagreement_price_and_unsafe_replacements(self):
        player = PlayerGear(self.profile,self.catalog)
        def gear(i):
            g = list(player.original)
            g[10] = Worn(i)
            return tuple(g)
        self.catalog.items[3]["setId"] = 1
        self.catalog.items[2]["scalingOptions"]["0"]["stats"] = {1:2}
        rows = [gear(i) for i in range(1,6)]
        # The average slopes favor 1. The interaction makes 5 stronger.
        model = Corners(((0,0,10),(1,0,6)),(100,106,120,186))
        selected,cut = screen(player,self.book,100,rows,{0:2,1:1,2:1},model,100,72)
        self.assertEqual(cut,1)
        self.assertNotIn(gear(2),selected)
        for i in [1,3,4,5]:
            self.assertIn(gear(i),selected)
        selected,cut = screen(player,self.book,100,rows,{0:2,1:-1,2:1},model,100,72)
        self.assertEqual(cut,0)
        self.assertIn(gear(2),selected)

    def test_margin_and_out_of_box_never_discard_a_close_buy(self):
        player = PlayerGear(self.profile,self.catalog)
        rows = []
        for i in (1,2,3):
            items = list(player.original)
            items[10] = Worn(i)
            rows.append(tuple(items))
        model = Corners(((0,0,10),),(100,120))
        self.catalog.items[3]["scalingOptions"]["0"]["stats"] = {2:10}
        # Both endpoints of the interval include uncertainty. A near tie remains.
        selected,_ = screen(player,self.book,100,rows,{0:2,1:3.32,2:1.8},model,100,72)
        self.assertIn(rows[1],selected)
        other = Corners(((0,0,5),),(100,110))
        selected,_ = screen(player,self.book,100,rows,{0:2,1:4,2:0},other,100,72)
        self.assertIn(rows[0],selected)

    def test_cache_identity_complete_search_and_resume(self):
        with tempfile.TemporaryDirectory() as state:
            jobs = Jobs(state,"revision")
            jobs.initialize()
            cache = WeightCache(jobs,"alice","revision")
            fast = self.search(weight_cache=cache)
            self.assertEqual(fast["cornerFights"],768)
            self.assertGreater(fast["previewScreened"],0)
            self.assertEqual(fast["bestDps"]["lots"],(5,))
            self.assertEqual(fast["bestValue"]["lots"],(4,))
            checkpoint = {}
            def pause(s):
                if s["stage"]=="simulate" and s["visited"]>=3:
                    checkpoint.update(deepcopy(s))
                    raise InterruptedError()
            with self.assertRaises(InterruptedError):
                self.search(mode="full",weight_cache=cache,publish=pause)
            result = self.search(mode="full",weight_cache=cache,resume=checkpoint)
            self.assertTrue(result["domainExhausted"])
            self.assertEqual(result["scored"],6)
            self.assertTrue(result["cornersReused"])
            self.assertEqual(result["cornerFights"],0)
            self.assertEqual(len(self.engine.points),8)
            for key in ("bestDps","bestValue"):
                self.assertEqual(result[key],fast[key])
            changed = self.search(weight_cache=cache,budget=50)
            self.assertTrue(changed["weightsReused"])
            self.assertFalse(changed["cornersReused"])
            self.assertNotEqual(changed["cornerProfile"],fast["cornerProfile"])
            self.assertEqual(self.search(weight_cache=WeightCache(jobs,"bob","revision"))["cornerFights"],768)
            with self.assertRaisesRegex(ValueError,"inputs changed"):
                self.search(mode="full",weight_cache=cache,resume=dict(checkpoint,cornerProfile="other"))

    def test_free_swaps_do_not_evict_paid_efficiency_or_exhaust_the_beam(self):
        items = [dict(id=i,name=str(i),type=11,unique=True,
                      scalingOptions={"0":{"stats":{0:20-i}}}) for i in range(1,11)]
        catalog = MarketCatalog(items,[])
        player = PlayerGear(self.profile,catalog)
        book = Buyouts([dict(id=i,item={"id":i},quantity=1,buyout=2 if i>=9 else 100)
                        for i in range(7,11)],catalog.resolve)
        for i in range(1,7):
            book.drops[Worn(i).variant] = [dict(boss="fixture")]
        # The last two rings have identical prices. The stronger one must
        # survive both orders even when each slot has six stronger free drops.
        for slots in ((10,11),(11,10)):
            domain = {s:[Worn()]+[Worn(i) for i in catalog.items] for s in slots}
            preview = quick_baskets(player,book,domain,{0:1},100,8)
            self.assertLessEqual(len(preview),8)
            self.assertIn({1,9},[{g[10].base,g[11].base} for g in preview])
            self.assertIn({1,2},[{g[10].base,g[11].base} for g in preview])
            self.assertTrue(all(player.valid(g) for g in preview))
            free = quick_baskets(player,book,domain,{0:1},0,8)
            self.assertTrue(all(player.receipt(g,book,0)==(0,()) for g in free))
            self.assertIn({1,2},[{g[10].base,g[11].base} for g in free])

    def test_interaction_recovers_a_mix_before_the_slot_limit(self):
        # The linear top five are all pure strength. The mixed ring wins only
        # when we apply the joint estimate before reducing the slot list.
        items = [{0:n} for n in range(10,4,-1)]+[{0:3,1:3}]
        catalog = MarketCatalog([dict(id=i,name=str(i),type=11,scalingOptions={"0":{"stats":s}})
                                 for i,s in enumerate(items,1)],[])
        player = PlayerGear(self.profile,catalog)
        book = Buyouts([dict(id=i,item={"id":i},quantity=1,buyout=100)
                        for i in catalog.items],catalog.resolve)
        domain = {10:[Worn()]+[Worn(i) for i in catalog.items]}
        weights = {0:2,1:1}
        plain = quick_baskets(player,book,domain,weights,100,3)
        self.assertNotIn(Worn(7),[g[10] for g in plain])
        model = Corners(((0,0,10),(1,0,3)),(100,103,120,183))
        mixed = quick_baskets(player,book,domain,model.adjusted(weights),100,3,model=model)
        self.assertEqual(mixed[1][10],Worn(7))

    def test_cancel_does_not_cache_partial_calibration(self):
        class Cache:
            def get_weights(self,key):
                return None
            def put_weights(self,key,value):
                raise AssertionError("Partial model persisted")
        def stop(done,total):
            if done==2:
                raise InterruptedError()
        with self.assertRaises(InterruptedError):
            calibrate(self.engine,dict(self.profile,simOptions={}),((0,-2,3),(1,0,6)),
                      "a",Cache(),stop)
        self.assertEqual(len(self.engine.points),2)
