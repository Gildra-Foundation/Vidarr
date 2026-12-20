import random
import unittest

from triple import training, calibrate, fit, threshold, decide, replay_losses


class Tests(unittest.TestCase):
    def test_design(self):
        for size in (3,5):
            bounds = [(-10,120)]*size
            data = training(bounds)
            self.assertEqual(len(data),48)
            self.assertEqual(len(set(data)),48)
            self.assertEqual(len(set(zip(*data))),size)
            self.assertTrue(all(-10<=x<=120 for row in data for x in row))

    def test_cast_changes(self):
        self.assertEqual(threshold([(0,{"a":10.2}),(1,{"a":10.7}),(2,{"a":11.4})]),[1.5])
        self.assertEqual(threshold([(0,{"a":11.5}),(2,{"a":10.1})]),[1.])
        self.assertEqual(threshold([(0,{"a":2.}),(1,{"b":10.})]),[])

    def test_sign_and_knots(self):
        rng=random.Random(37)
        rows=[tuple(rng.uniform(-1,1) for _ in range(3)) for _ in range(120)]
        def gain(row):
            a,b,c=row
            return 15*a*b*c+4*max(0,c-.3)
        f=fit(rows,list(map(gain,rows)),[.3],2,"triple")
        self.assertLess(abs(f((1,1,1))-17.8),1.)
        self.assertLess(f((-1,1,1)),-10.)
        self.assertEqual(f((0,0,0)),0.)

    def test_interval(self):
        self.assertEqual(calibrate([1.,2.,3.,4.,5.,6.,7.,8.,9.,10.,11.,12.]),12.)
        with self.assertRaises(ValueError):
            calibrate([float("nan")]*12)
        self.assertEqual(decide([10,9],[10,1],1),[0,1])
        self.assertEqual(decide([10,2],[10,1],0),[0,1])
        self.assertEqual(decide([10,9],[1,1],float("inf")),[0,1])
        self.assertEqual(decide([10,9],[1,1],float("nan")),[0,1])


    def test_generated_coverage(self):
        rng = random.Random(675)
        for _ in range(150):
            gains = [rng.uniform(-20,100) for _ in range(36)]
            prices = [rng.randrange(1,10000) for _ in gains]
            predicted = [x+rng.uniform(-7,7) for x in gains]
            self.assertEqual(replay_losses(gains,prices,decide(predicted,prices,7)),[])
        self.assertEqual(replay_losses([5,8],[1,100],[0]),["dps"])
        self.assertEqual(replay_losses([5,8],[1,100],[1]),["value"])
        self.assertEqual(replay_losses([5,8],[1,100],[]),["dps","value"])

    def test_local_zero_and_sign(self):
        f = fit([[x,0,0] for x in range(-10,11)],list(range(-10,11)),[],2,"local")
        self.assertEqual(f((0,0,0)),0)
        self.assertLess(f((-9,0,0)),0)
        self.assertGreater(f((9,0,0)),0)
