from types import SimpleNamespace
from unittest import TestCase

from .fury90_joint_union import consistent, merge, result_rows
from .fury90_outfits import Outfit
from .test_fury90_picker import pick

S = ("EU", 12)


def plan(i, cost):
    return Outfit((pick("HEAD", i, cost),), (("HEAD", str(i), i, cost),))


def scores(keys):
    return {k: dict(dps=100 + n) for n, k in enumerate([(), *keys])}


class Crosscheck(TestCase):
    def test_require_matching_stock_and_repeatable_streams(self):
        a, b = plan(1, 2), plan(2, 1)
        left = {S: {a.commands: a}}
        right = {S: {b.commands: b}}
        union = merge(left, right)
        self.assertEqual(len(union[S]), 2)
        with self.assertRaises(ValueError):
            merge(left, {S: {a.commands: plan(1, 3)}})
        consistent(scores([a.commands]), scores([b.commands]))
        with self.assertRaises(ValueError):
            consistent(scores([a.commands]), scores([b.commands, a.commands]))
        with self.assertRaises(ValueError):
            consistent(scores([a.commands]), {a.commands: dict(dps=101)})

    def test_separate_candidate_loss_from_wrong_final_choice(self):
        group = {p.commands: p for p in (plan(i, i) for i in range(1, 8))}
        keys = list(group)

        def search(selected):
            pools = {S: {k: group[k] for k in selected}}
            return SimpleNamespace(
                groups=pools,
                refined=pools,
                finalists=pools,
                final=scores(selected),
                winners={S: selected[-1]},
                extra={},
                additional={S: set()},
            )

        native, hybrid, union = search(keys[2:]), search(keys[:5]), search(keys[1:6])
        union.groups = {S: group}
        observed = scores([keys[i] for i in (0, 1, 3, 4, 5, 2, 6)])
        (row,) = result_rows(union, native, hybrid, {S: group}, observed)
        self.assertFalse(row["native_in_five"])
        self.assertFalse(row["long_in_five"])
        self.assertAlmostEqual(row["long_shortlist_loss_pp"], 1)
        self.assertAlmostEqual(row["long_chosen_loss_pp"], 3)
