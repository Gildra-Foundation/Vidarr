import random
import unittest
from rounds import cutoff, STEPS


class Stages(unittest.TestCase):
    def test_strict_and_card(self):
        for strict, card in [(True, False), (False, True)]:
            self.assertEqual(cutoff([-3.]*750, 0, 0, 1, strict, card), 750)
        self.assertEqual(cutoff([-3.]*750, 0, 0, 1, False, False), 100)
        self.assertEqual(STEPS, (100, 200, 350, 500, 750))

    def test_price_and_peak(self):
        d = [2.]*750
        self.assertEqual(cutoff(d, 3, 1, 1, False, False), 750)
        self.assertEqual(cutoff(d, 1, 3, 1, False, False), 750)
        self.assertEqual(cutoff(d, 2, 1, 4, False, False), 750)
        self.assertEqual(cutoff(d, 3, 1, 4, False, False), 100)

    def test_reversals(self):
        rng = random.Random(731)
        for _ in range(100):
            n = rng.choice(STEPS[:-1])
            delta = [-rng.uniform(1, 1.1) for _ in range(n)]+[10.]*(750-n)
            self.assertGreater(sum(delta), 0)
            self.assertEqual(cutoff(delta, 0, 0, 1, True, False), 750)
            self.assertEqual(cutoff(delta, 0, 0, 1, False, False), 100)
