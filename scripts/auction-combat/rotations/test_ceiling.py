import random
import unittest
from finalists import below_both
from test_finalists import winner


class TestCeiling(unittest.TestCase):
    def test_paid(self):
        base=[100.]*750
        prefix=[101.]*749
        self.assertTrue(below_both(base,prefix,10000,105,4))
        for cost,peak,value in [(1,105,4),(10000,101,4),(10000,105,None),(10000,105,1)]:
            self.assertFalse(below_both(base,prefix,cost,peak,value))
        self.assertFalse(below_both(base,prefix,10000,105,4,display=True))
        self.assertFalse(below_both(base,prefix[:746],10000,105,4))
        self.assertFalse(below_both(base,[float('nan')]*749,10000,105,4))
        self.assertFalse(below_both(base,[101.]*749,0,101,None))

    def test_adversarial(self):
        rng=random.Random(9217)
        for missing in (1,2,3):
            base=[100.]*750
            prefix=[101.]*(750-missing)
            for gain in [1,1.01,2,2.1,3,4,6,9,10,20]:
                for price in [1,20,10000]:
                    if not below_both(base,prefix,price,100+gain,gain):
                        continue
                    for tail in (0,100,500,850,5000,1e15,rng.uniform(100,3000)):
                        samples=prefix+[tail]*missing
                        if winner(base,samples):
                            actual=sum(samples)/750-100
                            self.assertLess(actual,gain)
                            self.assertLess(actual*10000/price,gain)
