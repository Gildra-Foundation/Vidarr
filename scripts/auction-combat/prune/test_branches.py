import random
import unittest
from branches import Row, certify


class Dominance(unittest.TestCase):
    def row(self, cost, state="a", **kw):
        return Row(state, "root", cost, [1.], **kw)

    def test_obligations(self):
        for other in (self.row(12, None), self.row(10), self.row(12, "b"),
                      self.row(12, display=True), self.row(12, available=False)):
            self.assertFalse(certify([self.row(10), other]))
        self.assertFalse(certify([self.row(10, available=False), self.row(12)]))
        self.assertFalse(certify([self.row(0), self.row(12)]))
        self.assertFalse(certify([self.row(12), self.row(10)]))
        self.assertEqual(certify([self.row(10), self.row(11)]), {1: 0})
        self.assertFalse(certify([self.row(10, None), self.row(11, None)]))

    def test_equivalent_sample_conflict(self):
        with self.assertRaises(ValueError):
            certify([self.row(1), Row("a", "branch", 2, [1.1])])

    def test_random(self):
        rng = random.Random(8921)
        for _ in range(500):
            rows = [self.row(rng.randrange(20), rng.choice("abc"), display=rng.random()<.2,
                             available=rng.random()<.9) for _ in range(25)]
            expected = {
                i for i, x in enumerate(rows)
                if x.available and not x.display and any(
                    y.available and y.state == x.state and 0 < y.cost < x.cost for y in rows[:i])
            }
            self.assertEqual(expected, set(certify(rows)))
