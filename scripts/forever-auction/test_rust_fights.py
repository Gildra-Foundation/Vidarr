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
