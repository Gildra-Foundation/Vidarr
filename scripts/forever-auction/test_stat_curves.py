"""Regression, generative and metamorphic tests of the stat forecast and the search."""
from copy import deepcopy
import random
import tempfile
import unittest

from auctions import Buyouts
from market_jobs import Jobs, WeightCache, demos
from market_search import import_request, run
from player_gear import PlayerGear, Worn
from stat_corners import calibrate as corners, interactions, screen
from variants import MarketCatalog


def profile():
    req = import_request(demos()["mage-fire"])
    p = req["raid"]["parties"][0]["players"][0]
    p.pop("bonusStats",None)
    p["equipment"]["items"] = [{} for _ in range(17)]
    req["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    return req


class Samples:
    def __init__(self,response,catalog=None,noise=False):
        self.response,self.catalog,self.noise = response,catalog,noise
        self.count = 0

    def score(self, request):
        p = request["raid"]["parties"][0]["players"][0]
        values = list(p.get("bonusStats",{}).get("stats",[]))+[0]*39
        for item in p["equipment"]["items"]:
            if item:
                for i,v in self.catalog.raw_stats(Worn.from_item(item).variant).items():
                    values[i] += v
        n = request["simOptions"]["iterations"]
        self.count += n
        mean = 500+self.response(values[17],values[0],values[1])
        if self.noise:
            return [mean+(-1)**j*values[17]*100 for j in range(n)]
        return [mean]*n


def fit(engine, axes=((17,0,100),)):
    q = profile()
    model,_,_ = corners(engine,q,axes,"profile",None,lambda *a:None)
    # Also exercise the endpoint-only implementation when replaying the old commit.
    if hasattr(model,"with_curves"):
        from stat_curves import calibrate
        curves,_,_,_ = calibrate(engine,q,axes,"profile",None,lambda *a:None)
        model = model.with_curves(curves)
    return model


def market(items):
    catalog = MarketCatalog([dict(id=i,name=str(i),type=t,scalingOptions={"0":{"stats":stats}})
                             for i,(t,stats,_) in enumerate(items,1)],[])
    lots = [dict(id=i,item={"id":i},quantity=1,buyout=c) for i,(_,_,c) in enumerate(items,1)]
    return catalog,Buyouts(lots,catalog.resolve)


class Forecast(unittest.TestCase):
    def test_hit_after_observed_plateau(self):
        model = fit(Samples(lambda x,y,z:min(x,50)))
        self.assertAlmostEqual(model.interpolate({17:50}),model.interpolate({17:100}))
        self.assertAlmostEqual(model.interpolate({17:25})-model.interpolate({}),25)
        self.assertTrue(model.risky({17:50}))
        self.assertFalse(model.risky({17:0}))

    def test_removing_hit_when_the_local_weight_is_zero(self):
        model = fit(Samples(lambda x,y,z:min(0,x+30)),((17,-60,0),))
        self.assertAlmostEqual(model.interpolate({17:-20})-model.interpolate({}),0)
        self.assertAlmostEqual(model.interpolate({17:-60})-model.interpolate({}),-30)
        self.assertTrue(model.risky({17:-45}))
        self.assertTrue(model.curves[0].risky(-10))
        from stat_curves import Curve
        negative = Curve(17,((-60,-30),(-30,-30),(0,0)),("plateau","rising"))
        self.assertTrue(negative.risky(-45))
        self.assertFalse(negative.risky(-10))
        self.assertIsNone(model.curves[0].at(-61))
        self.assertIsNone(model.interpolate({17:-61}))

    def test_diminishing_slope_and_interaction_applied_once(self):
        model = fit(Samples(lambda x,y,z:2*x-.01*x*x+y+x*y*.1),((17,0,100),(0,0,10)))
        f = lambda x,y:model.interpolate({17:x,0:y})-model.interpolate({})
        self.assertGreater(f(50,0),f(100,0)-f(50,0))
        self.assertIn("diminishing",model.curves[0].segments)
        self.assertAlmostEqual(f(50,0),75)
        self.assertAlmostEqual(f(50,5),105)
        self.assertAlmostEqual(f(50,5)-f(0,5)-f(50,0),25)
        self.assertIsNone(model.interpolate({17:101}))

    def test_multislot_delta_order_and_splitting(self):
        model = fit(Samples(lambda x,y,z:min(x,50)))
        cat,_ = market([(11,{17:30},1),(2,{17:40},1),(11,{17:70},1)])
        player = PlayerGear(profile(),cat)
        weights = model.adjusted({17:1})
        correct = interactions(player,model,weights)
        pair = [(10,Worn(1)),(1,Worn(2))]
        self.assertAlmostEqual(correct(pair)+weights[17]*70,50)
        self.assertEqual(correct(pair),correct(reversed(pair)))
        self.assertEqual(correct(pair),correct([(10,Worn(3))]))

    def test_flat_mean_with_disagreeing_fights_is_noise(self):
        model = fit(Samples(lambda x,y,z:0,noise=True))
        self.assertTrue(model.risky({17:90}))
        self.assertIn("noise",model.curves[0].segments)
        self.assertNotIn("plateau",model.curves[0].segments)

    def test_generated_anchors_and_monotonicity(self):
        rng = random.Random(5691)
        for _ in range(50):
            lo,hi = -rng.randint(1,100),rng.randint(3,160)
            cap = rng.randint(lo+1,hi-1)
            model = fit(Samples(lambda x,y,z:min(x,cap)),((17,lo,hi),))
            f = lambda x:model.interpolate({17:x})-model.interpolate({})
            self.assertAlmostEqual(f(lo),lo-min(0,cap))
            self.assertAlmostEqual(f(hi),cap-min(0,cap))
            self.assertAlmostEqual(f(0),0)
            values = [f(i) for i in range(lo,hi+1)]
            self.assertTrue(all(b>=a-1e-9 for a,b in zip(values,values[1:])))
            self.assertIsNone(model.interpolate({17:hi+1}))

    def test_crossing_survives_even_against_a_dominant_prediction(self):
        cat,book = market([(11,{17:60},100),(11,{0:200},1)])
        player = PlayerGear(profile(),cat)
        model = fit(Samples(lambda x,y,z:min(x,50)+y))
        rows = []
        for i in (1,2):
            g = list(player.original)
            g[10] = Worn(i)
            rows.append(tuple(g))
        chosen,_ = screen(player,book,100,rows,{17:1,0:1},model,500,72)
        self.assertIn(rows[0],chosen)
        self.assertIn(rows[1],chosen)
        # A protected outlier must not become an infinite-DPS leader under a cap.
        capped,_ = screen(player,book,100,rows,{17:1,0:1},model,500,2)
        self.assertEqual(capped,[player.original,rows[1]])

    def test_cache_context_private_and_interruptible(self):
        from stat_curves import calibrate, MAX_FIGHTS
        engine = Samples(lambda x,y,z:min(x,50)+y)
        req = profile()
        before = deepcopy(req)
        with tempfile.TemporaryDirectory() as state:
            jobs = Jobs(state,"release")
            jobs.initialize()
            def fit_private(owner="a",context="q",end=100,progress=lambda *a:None):
                return calibrate(engine,req,((17,0,end),),context,WeightCache(jobs,owner,"release"),progress)
            def halt(done,total):
                if done==total:
                    raise InterruptedError()
            with self.assertRaises(InterruptedError):
                fit_private(progress=halt)
            initial = engine.count
            curves,key,reused,cost = fit_private()
            self.assertFalse(reused)
            self.assertEqual(cost,engine.count-initial)
            self.assertLessEqual(cost,MAX_FIGHTS)
            self.assertEqual(fit_private(),(curves,key,True,0))
            self.assertFalse(fit_private(owner="b")[2])
            self.assertNotEqual(fit_private(context="rotated")[1],key)
            self.assertNotEqual(fit_private(end=120)[1],key)
            self.assertEqual(req,before)

    def test_differential_common_budget_and_repricing(self):
        rng = random.Random(18422)
        for _ in range(6):
            rows = [(t,{17:rng.randrange(0,95),0:rng.randrange(0,20)},rng.randrange(1,70))
                    for t in (2,11) for i in range(3)]
            cat,book = market(rows)
            engine = Samples(lambda x,y,z:min(x,50)+y,cat)
            q = profile()
            def search(mode):
                return run(engine,q,cat,book,1,80,[1,10],mode)
            a,b = search("quick"),search("full")
            self.assertTrue(b["domainExhausted"])
            self.assertEqual(b["visited"],16)
            self.assertGreater(a["curveFights"],0)
            for key in ("bestDps","bestValue"):
                self.assertEqual(a[key],b[key])
                self.assertLessEqual(a[key]["copper"],80)
            self.assertEqual(a["curveProfile"],b["curveProfile"])

    def test_saturated_hit_is_probed_even_outside_the_three_largest_weights(self):
        cat,book = market([(11,{17:70},10),(11,{0:20,1:15,3:12},20),(11,{17:5,0:3},1)])
        q = profile()
        q["raid"]["parties"][0]["players"][0]["equipment"]["items"][10] = {"id":1}
        data = run(Samples(lambda x,y,z:min(x,50)+y+z,cat),q,cat,book,1,100,[10])
        self.assertIn("StatHitRating",[r["stat"] for r in data["statCurves"]])
        hit = next(r for r in data["statCurves"] if r["stat"]=="StatHitRating")
        self.assertLess(hit["knots"][0][0],0)
        self.assertIn("plateau",hit["segments"])

    def test_market_with_only_capped_hit_and_removal(self):
        cat,book = market([(11,{17:80},10),(11,{17:30},20)])
        q = profile()
        q["raid"]["parties"][0]["players"][0]["equipment"]["items"][10] = {"id":1}
        d = run(Samples(lambda x,y,z:min(x,50),cat),q,cat,book,1,100,[10])
        self.assertGreater(d["curveFights"],0)
        self.assertEqual(d["bestDps"]["changes"],[])

    def test_unknown_knee_and_no_false_plateau_for_a_linear_gain(self):
        model = fit(Samples(lambda x,y,z:min(x,39)))
        self.assertTrue(model.risky({17:40}))
        self.assertLess(abs(model.interpolate({17:40})-model.interpolate({})-39),2)
        self.assertAlmostEqual(model.interpolate({17:70}),model.interpolate({17:100}))
        linear = fit(Samples(lambda x,y,z:2*x))
        self.assertFalse(linear.risky({17:45}))
        self.assertAlmostEqual(linear.interpolate({17:45})-linear.interpolate({}),90)

    def test_curve_outside_corner_axes_and_multi_axis_interaction(self):
        from stat_curves import calibrate, MAX_FIGHTS
        q = profile()
        eng = Samples(lambda x,y,z:min(x,50)+y*z+4*y+3*z)
        model,_,_ = corners(eng,q,((0,-10,20),(1,-5,12)),"p",None,lambda *a:None)
        axes = ((0,-10,20),(1,-5,12),(17,0,100),(3,-10,20),(4,-10,20),(5,-10,20))
        curves,_,_,cost = calibrate(eng,q,axes,"p",None,lambda *a:None)
        self.assertLessEqual(cost,MAX_FIGHTS)
        model = model.with_curves(curves)
        self.assertAlmostEqual(model.interpolate({0:3,1:4,17:70})-model.interpolate({}),86)
        self.assertIsNone(model.interpolate({17:101}))
        self.assertIsNone(model.interpolate({17:-1}))
        self.assertIn(17,model.indices)
        self.assertTrue(model.risky({17:55}))
        self.assertTrue(model.risky({17:101}))

    def test_cache_seed_protocol_and_bad_measurements(self):
        from unittest.mock import patch
        from stat_curves import calibrate
        q = profile()
        def probe(e):
            return calibrate(e,q,((17,0,100),),"p",None,lambda *a:None)
        engine = Samples(lambda x,y,z:x)
        _,key,_,_ = probe(engine)
        with patch("stat_curves.SEEDS",(3001,3002)):
            self.assertNotEqual(probe(engine)[1],key)
        with self.assertRaises(ValueError):
            probe(Samples(lambda x,y,z:float("nan")))

    def test_reprice_or_reorder_lots_does_not_move_a_stat_threshold(self):
        cat,book = market([(11,{17:60},50),(11,{17:20},1)])
        _,other = market([(11,{17:60},1),(11,{17:20},80)])
        q = profile()
        engine = Samples(lambda x,y,z:min(x,50),cat)
        a,b = [run(engine,q,cat,prices,1,100,[10],"full") for prices in (book,other)]
        self.assertEqual(a["statCurves"],b["statCurves"])
        self.assertEqual(a["curveProfile"],b["curveProfile"])
        self.assertEqual(a["bestDps"]["dps"],b["bestDps"]["dps"])
        self.assertEqual(a["bestDps"]["lots"],(1,))
        self.assertEqual(a["bestValue"]["lots"],(2,))
        self.assertEqual(b["bestValue"]["lots"],(1,))

    def test_partial_removal_crosses_negative_knee(self):
        model = fit(Samples(lambda x,y,z:min(x+32,0)),((17,-100,40),))
        self.assertTrue(model.risky({17:-72}))
        self.assertAlmostEqual(model.curves[0].at(-75),-43)
        self.assertIsNone(model.curves[0].at(-101))

    def test_beam_cannot_spend_budget_twice(self):
        from market_search import quick_baskets
        cat,book = market([(11,{0:12},60),(2,{0:14},60)])
        p = PlayerGear(profile(),cat)
        candidates = quick_baskets(p,book,{1:[Worn(),Worn(2)],10:[Worn(),Worn(1)]},{0:1},80,10)
        self.assertEqual(len(candidates),3)
        self.assertTrue(all(p.receipt(g,book,80) is not None for g in candidates))

    def test_resume_rejects_replaced_curve_identity(self):
        cat,book = market([(11,{17:70},10),(11,{17:30},20)])
        e = Samples(lambda x,y,z:min(x,50),cat)
        q = profile()
        data = run(e,q,cat,book,1,100,[10],"full")
        with self.assertRaisesRegex(ValueError,"inputs changed"):
            run(e,q,cat,book,1,100,[10],"full",resume=dict(data,curveProfile="changed"))

    def test_paired_uncertainty_propagates_to_both_objectives(self):
        from stat_curves import Curve
        from stat_corners import Corners
        c = Curve(0,((0,0),(20,30)),("noise",),(0,4))
        model = Corners(((0,0,20),),(500,530),(c,))
        self.assertEqual(model.uncertainty({0:10}),6)
        self.assertEqual(model.uncertainty({}),0)
        self.assertEqual(model.uncertainty({0:20}),12)

    def test_confirm_noisy_plateau_without_mixing_fight_counts(self):
        from stat_curves import calibrate, CONFIRM_ITERATIONS, MAX_FIGHTS
        class Variable(Samples):
            def score(self,request):
                sample = super().score(request)
                point = sample[0]-500
                return [v+(-1)**i*point for i,v in enumerate(sample)]
        e = Variable(lambda x,y,z:min(50,x))
        curves,_,_,cost = calibrate(e,profile(),((17,0,100),(0,0,20)),"p",None,lambda *a:None)
        self.assertGreaterEqual(cost,CONFIRM_ITERATIONS*2*3)
        self.assertLessEqual(cost,MAX_FIGHTS)
        self.assertEqual(cost,e.count)
        self.assertAlmostEqual(curves[0].at(100),50)
        self.assertEqual(curves[1].at(20),0)

    def test_refinement_keeps_room_for_confirmation_on_both_sides(self):
        from stat_curves import calibrate, CONFIRM_ITERATIONS, CONFIRM_POINTS
        class Noisy(Samples):
            def score(self,q):
                values = super().score(q)
                return [v+(-1)**j*(v-500) for j,v in enumerate(values)]
        e = Noisy(lambda x,y,z:min(x,180)+.01*min(x,180)**2)
        curves,_,_,cost = calibrate(e,profile(),((17,-20,240),),"test",None,lambda *a:None)
        self.assertLessEqual(len(curves[0].knots),CONFIRM_POINTS)
        self.assertIn("plateau",curves[0].segments)
        self.assertGreaterEqual(cost,CONFIRM_ITERATIONS*2*5)

    def test_noise_alone_must_not_replace_a_linear_forecast(self):
        from stat_curves import Curve
        noisy = Curve(0,((0,0),(10,23),(20,40)),("noise","noise"),(0,5,8))
        linear = Curve(0,((0,0),(10,20),(20,40)),("rising","rising"),(0,0,0))
        broken = Curve(0,((0,0),(10,30),(20,40)),("rising","diminishing"),(0,.1,.3))
        self.assertFalse(noisy.material())
        self.assertFalse(linear.material())
        self.assertTrue(broken.material())
        self.assertTrue(Curve(17,noisy.knots,noisy.segments,noisy.errors).material())

    def test_large_market_reserves_a_real_probe_on_both_sides_of_plateau(self):
        items = [(11,{0:100+i},1) for i in range(80)]
        items += [(11,{17:h},100) for h in (40,49,50,51,100)]
        cat,book = market(items)
        attempted = set()
        class Observe(Samples):
            def score(self,q):
                if q["simOptions"]["iterations"]==32:
                    item = q["raid"]["parties"][0]["players"][0]["equipment"]["items"][10]
                    if item:
                        attempted.add(item["id"])
                return super().score(q)
        d = run(Observe(lambda x,y,z:min(x,50)+y,cat),profile(),cat,book,1,100,[10])
        self.assertLessEqual(d["previewCount"],72)
        self.assertTrue({82,83}.issubset(attempted),attempted)
        self.assertEqual(d["bestDps"]["lots"],(80,))
        self.assertEqual(d["bestValue"]["lots"],(80,))


class CurveReplay(unittest.TestCase):
    def test_partial_overlap_replays_only_same_owner_profile_and_revision(self):
        from stat_curves import calibrate
        with tempfile.TemporaryDirectory() as state:
            jobs=Jobs(state)
            jobs.initialize()
            cache=WeightCache(jobs,"alice","release")
            def measure(hi, store, identity="mage"):
                scorer=Samples(lambda x,y,z: x+2*y,noise=True)
                curves,_,_,cost=calibrate(scorer,profile(),((17,0,hi),(0,0,80)),identity,store,lambda *_:None)
                self.assertEqual(scorer.count,cost)
                return curves,cost
            original=measure(100,cache)
            self.assertEqual(original,measure(100,None))
            expected,total=measure(140,None)
            actual,charged=measure(140,cache)
            self.assertEqual(expected,actual)
            self.assertGreater(charged,0)
            self.assertLess(charged,total)
            self.assertEqual((expected,0),measure(140,cache))
            for owner,release,identity in (("other","release","mage"),("alice","next","mage"),("alice","release","changed")):
                self.assertEqual((expected,total),measure(140,WeightCache(jobs,owner,release),identity))

    def test_cancelled_window_reuses_only_complete_samples(self):
        from stat_curves import calibrate
        with tempfile.TemporaryDirectory() as state:
            jobs=Jobs(state)
            jobs.initialize()
            cache=WeightCache(jobs,"alice","release")
            scorer=Samples(lambda x,y,z: x-y)
            def stop(done,total):
                if done:
                    raise InterruptedError()
            args=(scorer,profile(),((17,-60,100),(0,-40,80)),"mage")
            with self.assertRaises(InterruptedError):
                calibrate(*args,cache,stop)
            done=scorer.count
            first,_,_,cost=calibrate(*args,cache,lambda *_:None)
            reference,_,_,total=calibrate(*args,None,lambda *_:None)
            self.assertGreater(done,0)
            self.assertEqual(reference,first)
            self.assertEqual(done+cost,total)

    def test_seed_order_and_incomplete_window(self):
        from stat_curves import _sample_window
        class Scorer:
            def score(self,request):
                seed=int(request["simOptions"]["randomSeed"])
                return [seed,seed+1]
        with tempfile.TemporaryDirectory() as state:
            jobs=Jobs(state)
            jobs.initialize()
            cache=WeightCache(jobs,"alice","release")
            def measure(seeds):
                trials=[dict(simOptions=dict(randomSeed=str(s),iterations=2)) for s in seeds]
                return _sample_window(Scorer(),trials,cache,"mage",2)
            self.assertEqual(measure([11,51]),([[11,12],[51,52]],4))
            self.assertEqual(measure([51,21,11]),([[51,52],[21,22],[11,12]],2))
            with jobs.connect() as db:
                db.execute("UPDATE fights SET samples=?",(bytes(8),))
            self.assertEqual(measure([11,21]),([[11,12],[21,22]],4))
