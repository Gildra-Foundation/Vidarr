import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .fury90_audit import reference
from .fury90_results import compare, measure, summary


class Controls(unittest.TestCase):
    def test_denominators(self):
        static = {(): dict(base=100, dps=100), ("a",): dict(base=100, dps=110)}
        native = {(): dict(base=200, dps=200), ("a",): dict(base=200, dps=220)}
        self.assertEqual(measure(static[("a",)], native[("a",)]), (-50, 0))
        values = summary("one", static, native)
        self.assertEqual(values["gain_mae_pp"], 0)
        self.assertEqual(values["n"], 1)
        self.assertEqual(values["dps_mae_pct"], 50)

    def test_held_out_winner(self):
        a, b, c = ("a",), ("b",), ("c",)
        pools = {
            ("eu", 15): {k: dict(total=i, parts=[]) for i, k in enumerate([a, b, c], 1)}
        }

        def choices(keys, winner):
            return {
                ("eu", 15): {
                    k: dict(rank=i, selected=k == winner, dps=100 + i, base=100)
                    for i, k in enumerate(keys)
                }
            }

        h = choices([(), a, b], b)
        r = choices([(), a], a)
        long = {
            k: dict(dps=d, base=100)
            for k, d in [((), 100), (a, 102), (b, 101), (c, 103)]
        }
        (row,) = compare(pools, h, r, long)
        self.assertEqual(row["ref_rank_in_hybrid"], 1)
        self.assertEqual(row["same_750"], 0)
        self.assertEqual(row["long_rank_in_hybrid"], "")
        self.assertEqual(row["hybrid_loss_pp"], 2)
        self.assertEqual(row["hybrid_pool_loss_pp"], 1)
        del long[b]
        with self.assertRaises(ValueError):
            list(compare(pools, h, r, long))

    def test_split_must_be_disjoint_and_repeat_equipped(self):
        with TemporaryDirectory() as d:
            folder = Path(d)

            def dump(name, baseline, k):
                p = folder / name
                p.mkdir(parents=True, exist_ok=True)
                (p / "scores.jsonl").write_text(
                    "".join(
                        json.dumps(dict(commands=x, dps=baseline, base=baseline)) + "\n"
                        for x in [[], [k]]
                    )
                )

            dump("bare", 100, "a")
            dump("reference/extra", 110, "b")
            with self.assertRaises(ValueError):
                reference(folder)
            dump("reference/extra", 100, "a")
            with self.assertRaises(ValueError):
                reference(folder)
            dump("reference/extra", 100, "b")
            self.assertEqual(set(reference(folder)), {(), ("a",), ("b",)})

    def test_second_seed_keeps_both_old_choices_and_every_close_call(self):
        from .fury90_close import select

        a, b, c, d, e = map(tuple, "abcde")
        prices = {k: dict(total=1) for k in (a, b, c, d, e)}
        long = {
            k: dict(base=100, dps=v)
            for k, v in zip([(), a, b, c, d, e], [100, 103, 102.9, 100.1, 100.2, 101])
        }
        h = {c: dict(selected=True)}
        r = {d: dict(selected=True)}
        self.assertEqual(select(prices, long, h, r), {(), a, b, c, d})
