import math
import unittest

from audit_effect_disagreements import combine, samples
from calibrate import paired
from verify_effect_disagreements import COUNT


class EffectDisagreements(unittest.TestCase):
    def test_pooled_matches_raw_samples(self):
        groups = [[x%7 + offset for x in range(COUNT)] for offset in (-4,2,7,-8)]
        full = sum(groups,[])
        actual = combine([paired([0]*COUNT,g,1) for g in groups])
        expected = paired([0]*len(full),full,1)
        self.assertAlmostEqual(actual["delta"],expected["dpsPerUnit"])
        self.assertAlmostEqual(actual["se"],expected["standardError"])
        self.assertEqual(actual["pairs"],3000)

    def test_contradictory_series(self):
        self.assertTrue(combine([dict(dpsPerUnit=x,standardError=0) for x in [-1,1]])["includesZero"])

    def test_inconsistent_samples(self):
        sample = dict(full="a",stripped="a",identicalFights=COUNT,dpsPerUnit=0,standardError=0)
        self.assertFalse(samples(sample,COUNT))
        for change in (dict(identicalFights=COUNT-1),dict(stripped="b"),dict(dpsPerUnit=1),
                       dict(standardError=-1),dict(standardError=math.nan)):
            with self.assertRaises(ValueError):
                samples(sample|change,COUNT)
