import random
import unittest

from shadow_rounds import leaders, screen, verify, bill


class ShadowTests(unittest.TestCase):
    def setUp(self):
        self.base = [100.] * 750

    def test_equal_and_cheap(self):
        rows = [[120.] * 750, [105.] * 750, [120.] * 750]
        for paired in (True, False):
            self.assertEqual(leaders(self.base, rows, [500, 5, 400], paired), (2, 1))
            self.assertEqual(screen(self.base, rows, [500, 5, 400], 32, paired), [0, 1, 2])
            separated = [[170.] * 750, [122.] * 750, [101.] * 750]
            self.assertEqual(leaders(self.base, separated, [500, 5, 400], paired), (0, 1))
            self.assertEqual(screen(self.base, separated, [500, 5, 400], 32, paired), [0, 1])
            self.assertEqual(leaders(self.base, [self.base], [1], paired), (None, None))

    def test_unseen_suffix_can_win(self):
        # Same observed history, opposite answer at 750. Neither screen is a proof.
        for n in (16, 32):
            for paired in (True, False):
                for wide in (False, True):
                    for seed in range(20):
                        rng = random.Random(seed)
                        rows = [[120.] * 750, [rng.uniform(41, 45) for _ in range(n)] + [160.] * (750-n)]
                        self.assertEqual(screen(self.base, rows, [100, 1], n, paired, wide), [0])
                        self.assertEqual(leaders(self.base, rows, [100, 1], paired), (1, 1))

    def test_no_lookahead(self):
        # At 16 the gap is within the uncertainty floor. At 32 the order changes.
        for paired in (True, False):
            rows = [[105.]*750, [104.]*16 + [20.]*734]
            self.assertEqual(screen(self.base, rows, [1, 1], 16, paired), [0, 1])
            self.assertEqual(screen(self.base, rows, [1, 1], 32, paired), [0])
        self.assertEqual(leaders(self.base, [[99., 102.]*375], [1], True), (0, 0))
        self.assertEqual(leaders(self.base, [[50., 151.]*375], [1], True), (None, None))

    def test_disagreeing_blocks_widen_shadow_only(self):
        rows = [[80.]*8 + [100.]*8]
        self.assertEqual(screen(self.base, rows, [1], 16, True), [])
        self.assertEqual(screen(self.base, rows, [1], 16, True, True), [0])

    def test_rng_and_length(self):
        verify([1, 2], [1, 2, 3], 2)
        for early in ([2, 1], [1], [1, 2, 3]):
            with self.assertRaises(ValueError):
                verify(early, [1, 2, 3], 2)

    def test_restart_counts(self):
        rounds = [(16, 5), (32, 4), (100, 3), (750, 2)]
        self.assertEqual(bill(rounds, True), 80+64+204+1300)
        self.assertEqual(bill(rounds, False), 80+128+300+1500)
