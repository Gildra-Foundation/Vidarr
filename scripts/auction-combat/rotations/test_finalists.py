import itertools
import math
import random
import statistics
import unittest

from finalists import group, paired_loss, must_measure


class TestProof(unittest.TestCase):
    def test_receipts(self):
        # Same fight can have different price, availability, presentation and tie keys.
        rows = list(itertools.product((0,1), (0,1), (0,1), (0,1), (0,7,9,10,11)))
        keys = [bytes(row[:3]) for row in rows]
        unique, slots = group(keys)
        self.assertEqual(len(unique),8)
        self.assertEqual([unique[i] for i in slots],keys)
        for budget in (6,7,10):
            def leaders(source):
                candidates = [(int.from_bytes(key,'big')+1,row[-1],i)
                              for i,(row,key) in enumerate(zip(rows,source,strict=True))
                              if row[3] and 0<row[-1]<=budget]
                if not candidates:
                    return None,None
                return (max(candidates,key=lambda x:(x[0],-x[1],-x[2])),
                        max(candidates,key=lambda x:(x[0]/x[1],x[0],-x[1],-x[2])))
            self.assertEqual(leaders(keys),leaders([unique[i] for i in slots]))
        with self.assertRaises(ValueError):
            group([b'a',None])

    def test_horizon(self):
        base=[100.]*750
        self.assertFalse(paired_loss(base,[99.]*100))
        self.assertFalse(paired_loss(base,[99.]*746))
        self.assertFalse(paired_loss(base,[100.]*747))
        self.assertFalse(paired_loss(base,[99.]*746+[math.nan]))
        self.assertFalse(paired_loss(base,[99.]*747,display=True))
        self.assertTrue(paired_loss(base,[99.]*747))
        self.assertTrue(must_measure('retail',base,[99.]*747,False))
        self.assertTrue(must_measure('forever',base,[99.]*747,True))
        self.assertFalse(must_measure('forever',base,[99.]*747,False))
        # Even four extremely large remaining samples can still win.
        self.assertTrue(winner(base,[99.]*746+[1e7]*4))

    def test_extreme_completions(self):
        rng=random.Random(497)
        for i in range(120):
            n=747+i%3
            base=[rng.uniform(10,1000) for _ in range(750)]
            a=[v-rng.random() for v in base[:n]]
            self.assertTrue(paired_loss(base,a))
            for x in (0,1000,1e8,1e90):
                self.assertFalse(winner(base,a+[x]*(750-n)))


def winner(base,scores):
    gain=statistics.mean(scores)-statistics.mean(base)
    delta=[a-b for a,b in zip(scores,base,strict=True)]
    return gain>1.96*statistics.stdev(delta)/math.sqrt(len(delta))
