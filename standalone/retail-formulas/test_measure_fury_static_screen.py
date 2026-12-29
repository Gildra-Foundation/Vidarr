import unittest
from measure_fury_static_screen import (
    FIXTURE,
    US,
    eligible,
    fixed_purchases,
    jobs,
    purchase_predictions,
    read,
    thresholds,
)


class StaticScreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.carts = eligible()
        cls.data = (FIXTURE.parent / "pick1.tsv").read_bytes()

    def test_us_uses_separate_seeds_and_carts(self):
        def seeds(trials):
            return {x[3] for x in trials if x[3] is not None}

        self.assertTrue(seeds(jobs()).isdisjoint(seeds(jobs(US))))
        carts = eligible(US)
        data = (FIXTURE.parent / "us-3676/pick1.tsv").read_bytes()
        self.assertEqual(len(read(data, carts, US)["static"]), 5)
        with self.assertRaises(ValueError):
            read(data, self.carts)
        with self.assertRaises(ValueError):
            read(self.data, carts, US)

    def test_controls_cannot_be_substituted_for_predictions(self):
        phases = read(self.data, self.carts)
        self.assertEqual(list(phases), ["static", "pick"])
        self.assertEqual(len(phases["static"]), 5)
        self.assertEqual(set(phases["pick"]), set(phases["static"]) | {0})
        lines = self.data.decode().splitlines()
        for i, k, replacement in [
            (2, 7, "500"),
            (2, 6, "nan"),
            (2, 4, "0"),
            (2, 5, "1"),
            (7, 9, "-300"),
            (7, 10, "100"),
            (7, 11, "0"),
            (7, 6, "3"),
        ]:
            fields = lines[i].split("\t")
            fields[k] = replacement
            bad = lines.copy()
            bad[i] = "\t".join(fields)
            with self.subTest(row=i, field=k), self.assertRaises(ValueError):
                read("\n".join(bad).encode(), self.carts)

    def test_coverage_cannot_be_inflated_by_repeated_lots(self):
        lines = self.data.splitlines(keepends=True)
        for bad in [
            self.data + lines[-1],
            b"".join(lines[:3] + lines[4:]),
            self.data.replace(b"10537", b"18648", 1),
        ]:
            with self.assertRaises(ValueError):
                read(bad, self.carts)

    def test_fixed_purchase_uses_all_pairs_but_counts_each_choice_set_once(self):
        # The same six possible totals under two fixed lots. The equipped
        # row and a second more expensive copy of the sixth total are inert.
        pairs = [((100 + i, h, i + 1), i) for h in (8, 9) for i in range(6)]
        pairs += [((200, 8, 7), 5), ((0, 0, 0), 6), ((20, 8, 0), 6)]
        priority = {i: {"priority": 7 - i} for i in range(7)}
        full = {i: {"gain_pct": i} for i in range(7)}
        self.assertEqual(
            fixed_purchases(pairs, "head", priority, full), (1, 0, 0, 6, 5, 1)
        )
        self.assertEqual(
            fixed_purchases(pairs, "chest", priority, full), (0, 0, 0, 0, 0, 0)
        )

    def test_tied_prices_enter_at_once_and_a_missed_winner_is_counted(self):
        carts = [(price, 0, i) for i, price in enumerate([0, 5, 5, 10, 10, 10, 11])]

        def ranking(order):
            return {k: {"rank": i + 1} for i, k in enumerate(order)}

        formula = ranking([1, 2, 3, 4, 0, 5, 6])
        full = ranking([6, 2, 1, 3, 4, 0, 5])
        self.assertEqual(
            thresholds(carts, formula, full),
            (4, 3, 1, [(0, 0, 0), (5, 1, 2), (11, 1, 6)]),
        )

    def test_equipped_is_always_checked_and_never_uses_a_purchase_slot(self):
        carts = [(0, 0, 0)] + [(10, 0, i) for i in range(1, 7)]

        def ranking(order):
            return {k: {"rank": str(i + 1)} for i, k in enumerate(order)}

        baseline_first = ranking([0, 1, 2, 3, 4, 5, 6])
        fifth_wins = ranking([5, 4, 3, 2, 1, 0, 6])
        baseline_last = ranking([1, 2, 3, 4, 5, 6, 0])
        self.assertEqual(purchase_predictions(baseline_first), ranking([1, 2, 3, 4, 5]))
        self.assertEqual(purchase_predictions(ranking([2, 0, 1])), ranking([2, 1]))
        self.assertEqual(purchase_predictions(ranking([0])), {})
        self.assertEqual(
            thresholds(carts, baseline_first, fifth_wins),
            (2, 2, 1, [(0, 0, 0), (10, 0, 5)]),
        )
        self.assertEqual(
            thresholds(carts, baseline_last, baseline_first),
            (2, 2, 1, [(0, 0, 0), (10, 1, 0)]),
        )
