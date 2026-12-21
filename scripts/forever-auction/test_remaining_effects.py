import unittest

from audit_remaining_effects import samples


class EffectSampleTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(identicalFights=32,full="same",stripped="same",dpsPerUnit=0,standardError=0)

    def test_exact_replay(self):
        self.assertFalse(samples(self.row,32))

    def test_offsetting_changes(self):
        # A zero mean need not imply identical paired samples.
        self.assertTrue(samples(self.row | dict(identicalFights=30,stripped="different",standardError=0.1),32))

    def test_inconsistent_counts(self):
        for count in (31,33,-1,True,32.0):
            with self.subTest(count=count),self.assertRaises(ValueError):
                samples(self.row | dict(identicalFights=count),32)

    def test_invalid_estimates(self):
        for key,value in (("dpsPerUnit",float("nan")),("standardError",-1),("dpsPerUnit",0.1),
                          ("standardError",float("inf")),("standardError",0.1),("stripped","changed")):
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                samples(self.row | {key:value},32)
