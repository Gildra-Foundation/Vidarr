from unittest import TestCase
from .market_shortlist import Comparison, Shortlist


def row(key, price=10, slot="HEAD"):
    return {"total": price, "purchases": [[slot, 42, key, 7, price]]}


class RankingTests(TestCase):
    def test_equal_price_and_alternate_slot_survive(self):
        top = Shortlist()
        for i in range(10):
            top.offer(row(str(i)), i + 1)
        top.offer(row("9", slot="CHEST"), 10)
        self.assertEqual(len(top.items), 5)
        self.assertEqual(
            [x[1]["purchases"][0][2] for x in top.items], ["9", "9", "8", "7", "6"]
        )

    def test_same_variant_is_not_a_second_candidate(self):
        top = Shortlist()
        top.offer(row("a"), 1)
        top.offer(row("a", 8), 1)
        self.assertEqual(len(top.items), 1)
        self.assertEqual(top.items[0][1]["total"], 8)
        with self.assertRaises(ValueError):
            top.offer(row("a"), 2)

    def test_unscored_cannot_vanish(self):
        for v in [0, -1, float("inf"), float("nan")]:
            with self.assertRaises(ValueError):
                Shortlist().offer(row("a"), v)

    def test_full_control_never_changes_the_five(self):
        compare = Comparison()
        for i in range(6):
            compare.add(row(str(i)), 1 - i * 0.1, 110 if i == 5 else 80, 100)
        seen = []

        def verify(r):
            seen.append(r["purchases"][0][2])
            return 80

        result = compare.evaluate(100, verify)
        self.assertEqual(result[:4], [6, 0, 0, 10])
        self.assertEqual(seen, ["0", "1", "2", "3", "4"])

    def test_keep_baseline_outside_shortlist(self):
        compare = Comparison()
        for i in range(6):
            compare.add(row(str(i)), 1 - i * 0.1, 90 if i == 5 else 80, 100)
        self.assertEqual(compare.evaluate(100, lambda _: 80)[:4], [6, 0, 1, 0])
