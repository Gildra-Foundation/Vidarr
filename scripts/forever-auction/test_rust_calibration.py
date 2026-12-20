"""Differential checks for paired calibration on fresh samples and cache reads."""
from unittest import TestCase,skipUnless
from unittest.mock import patch
import gear_core
import market_search
import stat_corners
from test_stat_curves import Samples,profile


@skipUnless(gear_core.library(),"Build libgear.so")
class Calibration(TestCase):
    def test_slope_samples_cache_and_rank_error(self):
        for noise in (False, True):
            def probe():
                engine=Samples(lambda hit,s,a: 1.2*min(hit,7)+s*7-a*.011,None,noise)
                return market_search.slopes(engine,profile())
            with patch.object(gear_core,'library',return_value=None):
                weights,rows=probe()
                errors=stat_corners.weight_errors(rows)
            with patch('statistics.stdev',side_effect=AssertionError("Python variance")):
                self.assertEqual((weights,rows),probe())
                self.assertEqual((weights,errors),gear_core.read_weights(rows,market_search.FIELDS,market_search.WEIGHT_STEPS))

    def test_each_weapon_hand_uses_its_own_slope(self):
        class Weapon:
            def score(self,request):
                p=request["raid"]["parties"][0]["players"][0]
                x=p.get("bonusStats",{}).get("pseudoStats",[0]*3)
                return [1.71*x[0] + x[1]*(j%3) - .31*x[2] for j in range(request["simOptions"]["iterations"])]
        def probe():
            return market_search.slopes(Weapon(),profile(),fields=market_search.WEAPON_FIELDS,add=market_search.weapon_perturb)
        with patch.object(gear_core,'library',return_value=None):
            expected=probe()
        with patch('statistics.stdev',side_effect=AssertionError("Python variance")):
            self.assertEqual(expected,probe())

    def test_curves_generate_identical_requests_and_confirmations(self):
        import stat_curves
        class Track(Samples):
            def score(self,request):
                p=request["raid"]["parties"][0]["players"][0]
                batch.append((p.get("bonusStats",{}).get("stats",[]),dict(request["simOptions"])))
                samples=super().score(request)
                if self.noise:
                    return [x+(-1)**i*(x-500) for i,x in enumerate(samples)]
                return samples
        axes=((17,-29,115),(0,-55,77),(1,-1,50),(20,-31,2),(22,-2,25),(23,-11,140))
        for noise in (True,False):
            for fn in (lambda x,y,z:1.55*min(x,37)+y*z*.3, lambda x,y,z: -x*x-3*min(y,0)+z,
                       lambda x,y,z: min(x,10)+.1*y+z*z/4, lambda x,y,z: 0):
                def run():
                    obj=Track(fn,None,noise)
                    return stat_curves.calibrate(obj,profile(),axes,'snapshot',None,lambda *a:None)
                batch=[]
                with patch.object(gear_core,'library',return_value=None):
                    expected=run()
                calls=batch
                batch=[]
                with patch.object(stat_curves,'_measure',side_effect=AssertionError("Python curve")):
                    self.assertEqual(expected,run())
                self.assertEqual(calls,batch)

    def test_surface_and_capped_rating_axes(self):
        from stat_curves import Curve, RATINGS, MAX_AXES
        from stat_corners import Corners
        from test_gear_core import market
        spans=((0,-3,19),(1,-5,25),(2,-9,10),(17,-30,25),(3,0,40),(20,0,11),(4,-4,7))
        weights={0:1.55,1:2.33,2:.3,17:0,3:.07,20:.05,4:.01}
        axes,curves=stat_corners.designs(spans,weights)
        self.assertEqual((axes,curves),gear_core.designs(spans,weights,RATINGS,MAX_AXES))
        model=Corners(axes,(2.,5.,4.,11.1,14.7,16.3,17.4,22.))
        rows=(Curve(17,((-30,-4),(0,0),(25,0)),("rising","plateau"),(.5,0,.4)),
              Curve(1,((-5,-10),(0,0),(25,50)),("rising","rising"),(0,0,0)),
              Curve(0,((-3,-3),(0,0),(19,5)),("rising","diminishing"),(0,0,0)))
        player,book,opts=market(1,100)
        with gear_core.prepare(player,book,list(opts),100) as job:
            fitted,labels=job.fit(model,rows,weights,{},{},30,RATINGS)
            self.assertEqual(model.adjusted(weights),fitted)
            self.assertEqual([(c.material(),c.boundaries()) for c in rows],labels)
            actual=job.quick(job.options,fitted,{},30,model.with_curves(rows))
            expected=market_search.quick_baskets(player,book,opts,fitted,100,30,{},model.with_curves(rows))
            self.assertEqual(expected,actual)

    def test_reserved_swaps_and_two_objective_screen(self):
        from stat_curves import Curve, RATINGS
        from stat_corners import Corners
        from test_gear_core import market
        for seed in range(8):
            player,book,opts=market(seed,70,seed%2==1)
            weights={0:1.55,1:2.33}
            errors={0:.01,1:0.}
            if seed==5:
                weights[1]=-.2
            curves=(Curve(0,((0,0),(7,5),(100,5)),("rising","plateau"),(0,.1,.4)),)
            model=Corners(((0,0,100),(1,0,150)),(100.,180.,270.,380.),curves)
            limit=24
            with gear_core.prepare(player,book,list(opts),70) as job:
                fitted,_=job.fit(model,curves,weights,errors,{},limit,RATINGS)
                pool=job.quick(job.options,weights,{},48,None)
                ranked=stat_corners.boundary_swaps(player,book,70,opts,model,limit)
                expected=stat_corners.screen(player,book,70,pool,weights,model,100.,limit,ranked,errors=errors)
                self.assertEqual(expected,job.screen(job.options,pool,100.))
