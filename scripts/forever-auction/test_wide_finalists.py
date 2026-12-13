import unittest
from market_search import free_finalists


class WideFinalists(unittest.TestCase):
    def test_only_large_free_searches_use_screen(self):
        rows = [(i, (0, [])) for i in range(20)]
        scores = {i: [i]*100 + [-i]*650 for i,_ in rows}
        self.assertEqual(free_finalists(rows, scores, 0, 73), rows[::-1][:8])
        self.assertEqual(free_finalists(rows, scores, 0, 72), rows)
        self.assertEqual(free_finalists(rows, scores, 1, 100000), rows)

    def test_ranking_fields_cover_every_instance_and_keep_canonical_order(self):
        from market_search import FIELDS, ranking_fields
        class Gear:
            def ranking_stats(self, worn):
                return {"equipped": {0: 1}, "suffix": {4: -3}, "enchanted": {3: 7, 5: 0}}[worn]
        options = {1:["enchanted", "equipped"], 2:["suffix"]}
        self.assertEqual(ranking_fields(Gear(), options), [r for r in FIELDS if r[1] in (0,3,4)])
        self.assertEqual(ranking_fields(Gear(), {}), [])

    def test_first_round_uses_only_the_paired_prefix_and_preserves_paid_choices(self):
        rows = [(i,(0,[])) for i in range(72)]
        scores = {i:[i]*32+[-i]*718 for i,_ in rows}
        self.assertEqual(free_finalists(rows,scores,0,1000,32), rows[::-1][:24])
        self.assertEqual(free_finalists(rows,scores,1,1000,32), rows)
        self.assertEqual(free_finalists(rows,scores,0,72,32), rows)
