from unittest import TestCase
import paired_search as p
from paired_confirm import BLOCKS, report


class TestMatchedSearch(TestCase):
    def test_layout(self):
        seen = set()
        for b in p.BASES:
            rows = p.grid(b)
            self.assertEqual(len(set(tuple(x) for x in rows)), 20)
            self.assertEqual(set(x[2] for x in rows), {p.BASES[b][1]})
            self.assertTrue(all(sum(x[1:]) == 2400 for x in rows))
            for method in p.METHODS:
                start = p.seed(b, method)
                seeds = range(start, start + len(rows) + max(p.LOOKS) // p.BLOCK)
                self.assertTrue(seen.isdisjoint(seeds))
                seen.update(seeds)

    def test_holdout(self):
        meta = dict(keys=[1, 2, 3])
        data = dict(
            seconds=1,
            meta=meta,
            blocks=[
                [100 + i, 100 + i + (i % 2 - 0.5), 80 + 2 * i / 3]
                for i in range(BLOCKS)
            ],
        )
        result = report(meta, data)
        self.assertEqual([k for k, v in result.items() if v[1] == 0], [1, 2])
        self.assertGreater(result[3][1], 10)
        data["blocks"][0].pop()
        with self.assertRaises(ValueError):
            report(meta, data)
