from unittest import TestCase
from .market_shortlist import Comparison, DiverseShortlist, Shortlist, combat_key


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

    def test_representation_and_fill_are_order_independent(self):
        rows = [row(str(i)) for i in range(10)]
        rows[0]["purchases"][0][1] = 123
        rows[1]["purchases"][0][0] = "CHEST"
        for order in (range(10), reversed(range(10))):
            top = DiverseShortlist()
            for i in order:
                top.offer(rows[i], i + 1)
            top.offer(row("9", 8), 10)
            self.assertEqual(
                [x[1]["purchases"][0][2] for x in top.items], ["9", "8", "7", "1", "0"]
            )
            self.assertEqual(top.items[0][1]["total"], 8)

    def test_evicted_family_can_return_with_better_variant(self):
        top = DiverseShortlist()
        for i in range(8):
            item = row(str(i))
            item["purchases"][0][1] += i
            top.offer(item, i + 1)
        top.offer(row("new"), 9)
        self.assertEqual(
            [x[1]["purchases"][0][2] for x in top.items], ["new", "7", "6", "5", "4"]
        )
        self.assertEqual(len(top.leaders), 5)

    def test_overlap_ignores_receipt_metadata(self):
        job = dict(
            spec="balance-druid", changes=["feet=x,id=42"], expected=[("feet", 42, 161)]
        )
        self.assertEqual(combat_key(job), combat_key(dict(job, expected=[], realm=11)))
        self.assertNotEqual(
            combat_key(job), combat_key(dict(job, changes=["feet=x,id=42,bonus_id=1"]))
        )
        self.assertNotEqual(
            combat_key(job), combat_key(dict(job, spec="guardian-druid"))
        )
