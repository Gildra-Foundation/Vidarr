"""Combat results are immutable. Rounding can affect a paired decision at the threshold."""
from unittest import TestCase,skipUnless
from random import Random
import math
import statistics
import gear_core


@skipUnless(gear_core.library(),"Build libgear.so")
class Fights(TestCase):
    def assertExact(self,row):
        mean,sd=gear_core.moments(row)
        self.assertEqual(float(statistics.mean(row)).hex(),mean.hex())
        self.assertEqual(float(statistics.stdev(row)).hex(),sd.hex(),row[:3])

    def test_scales_cancellation_ties_and_subnormals(self):
        for row in ([1,1],[1,0,1],[1.,math.nextafter(1.,2.)],[2.**55,2.,-2.**55,1.],
                    [1e-310,1e-312,5e-324],[1e300,1e-5,0.,1e150],[1e-310,-1e-310,0.],
                    [-5e-324,0.],[0.]*750):
            self.assertExact(row)

    def test_paired_32_100_750_and_calibration(self):
        rng=Random(5271201)
        for size in (2,4,8,32,48,96,100,160,750):
            for _ in range(24):
                a=[rng.random()*4000 for i in range(size)]
                b=[rng.random()*4000 for i in range(size)]
                self.assertExact(a)
                self.assertExact([(y-x)/14 for x,y in zip(a,b)])
                self.assertExact([(x+3.1)-x for x in a])

    def test_corrupt_fights(self):
        for scores in ([1.,math.inf],[math.nan,0.],[],[1.]):
            with self.assertRaises(ValueError):
                gear_core.moments(scores)

    def test_paid_and_free_round_order(self):
        from combat_batches import survivors
        from market_search import free_finalists
        rng=Random(235)
        baseline=[rng.randrange(100,300) for i in range(750)]
        for n in (32,100):
            for budget in (0,100):
                for size in (72,73,230):
                    rows=[(i,(rng.randrange(0,10) if budget else 0,())) for i in range(75)]
                    samples=[[baseline[j]+i//4-rng.randrange(9) for j in range(n)] for i,_ in rows]
                    scores=dict(enumerate(samples))
                    kept=survivors(rows,samples,baseline)
                    if n==32:
                        kept=free_finalists(kept,scores,budget,size,n)
                    actual=gear_core.screen(rows,samples,baseline,budget,size)
                    self.assertEqual(kept,actual)
                    if n==100:
                        ordered=sorted(kept,key=lambda row:-statistics.mean(scores[row[0]]))
                        expected=free_finalists(ordered,scores,budget,size)
                        self.assertEqual(expected,gear_core.finalists(kept,scores,budget,size,True))
                        self.assertEqual(free_finalists(kept,scores,budget,size),
                                         gear_core.finalists(kept,scores,budget,size,False))

    def test_paired_confidence_dual_winners_and_ties(self):
        rng=Random(2810)
        baseline=[rng.uniform(500,800) for i in range(750)]
        base=statistics.mean(baseline)
        start=(base,0,[0]*17)
        for gain,cost in [(0,1),(3,0),(2,9),(.02,1),(8,1)]:
            samples=[v+gain+rng.uniform(-50,50) for v in baseline]
            avg=statistics.mean(samples)
            error=statistics.stdev([v-b for v,b in zip(samples,baseline)])/math.sqrt(len(samples))
            value=(avg-base)*10000/cost if avg>base and cost else None
            g=[1]*17
            for old in (start,(avg,cost,[2]*17),(avg,cost,[0]*17),(avg,cost+1,g)):
                for efficient in (None,(value or 2,*old)):
                    actual=gear_core.decide(baseline,samples,base,cost,g,old,efficient)
                    dps=(-avg,cost,g)<(-old[0],old[1],old[2])
                    saves=value and (not efficient or (-value,-avg,cost,g)<(-efficient[0],-efficient[1],*efficient[2:]))
                    if not (dps or saves) or avg-base<=1.96*error:
                        self.assertIsNone(actual)
                    else:
                        self.assertEqual((dps,bool(saves),avg,avg-base,value,error),actual)

    def test_set_control_matches_reference(self):
        from unittest.mock import patch
        from collections import Counter
        from set_effects import summarize
        from test_set_effects import control
        rng=Random(501)
        def series():
            return [rng.random()*400 for _ in range(750)]
        data=(dict(gained=control(3,series()),lost=control(520,series())),series(),series(),
              Counter({520:2}),Counter({3:2}))
        with patch.object(gear_core,"library",return_value=None):
            reference=summarize(*data)
        with patch("statistics.mean",side_effect=AssertionError("Python set estimator")):
            self.assertEqual(reference,summarize(*data))
