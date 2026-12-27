import unittest

from .fury_refine import refine
from .fury_union import evaluate


def offer(item, price):
    return dict(
        parts=[["BACK", str(item), item, price, item]], commands=[str(item)], cost=price
    )


class SecondPass(unittest.TestCase):
    def test_equal_combat_inputs_still_have_distinct_receipts(self):
        rows = [offer(n, n) for n in range(1, 8)]
        selected, count = refine(rows, lambda changes: str(int(changes[0][1]) // 3), 3)
        self.assertEqual(count, 2)
        self.assertEqual([r["cost"] for r in selected.values()], [1, 3, 6])
        self.assertEqual(len(rows), 7)

    def test_native_variants_never_merge_with_stat_twins(self):
        from .fury_guard_refine import distinct

        rows = [offer(n, n * 100) for n in range(1, 7)]
        model = {"1": "a", "2": "a", "5": "b", "6": "c"}
        native = {"3": ("native_handler",), "4": ("native_spell",)}
        picked = distinct(rows, model, native, 5)
        self.assertEqual([x["cost"] for x in picked], [100, 300, 400, 500, 600])
        with self.assertRaises(ValueError):
            distinct(rows, model, native, 6)

    def test_equal_dps_is_not_an_exact_hit(self):
        arms = {"native": {1: [offer(2, 20)]}, "hybrid": {1: [offer(3, 10)]}}
        checks = {
            (): dict(dps=100),
            ("2",): dict(dps=90, se=1),
            ("3",): dict(dps=90, se=1),
        }
        ref, rust = list(evaluate(arms, checks))
        self.assertEqual((ref["hit"], rust["hit"]), (0, 1))
        self.assertEqual((ref["tied_dps"], ref["loss_pp"]), (1, 0))
        self.assertEqual(rust["gain_pp"], -10)
