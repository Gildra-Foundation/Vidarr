from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import fury90_mixed_report as report

S = ("us", 1)
A, B, C = ("a",), ("b",), ("c",)


def search(winner, contender):
    group = {k: SimpleNamespace(cost=i) for i, k in enumerate([A, B, C], 1)}
    return SimpleNamespace(
        groups={S: group},
        refined={S: group},
        finalists={S: {winner: group[winner], contender: group[contender]}},
        winners={S: winner},
        final={
            (): dict(dps=100),
            winner: dict(dps=110 if winner == A else 105),
            contender: dict(dps=101),
        },
    )


class MixedAudit(unittest.TestCase):
    def test_native_leader_loss_and_incoming(self):
        a, b = search(A, C), search(B, C)
        (r,) = report.decisions(a, b, {S: {A}}, {S: {B}})
        self.assertEqual(
            (r["native_in_five"], r["same"], r["hybrid_loss_pp"]), (0, 0, 5)
        )
        self.assertEqual(
            (r["shared5"], r["incoming_shared"], r["hybrid_incoming_win"]), (1, 0, 1)
        )
        b.final[C]["dps"] = 103
        with self.assertRaises(ValueError):
            list(report.decisions(a, b, {S: {A}}, {S: {B}}))

    @patch.object(report, "ratios")
    def test_missing_long_measurement_is_never_zero_regret(self, unused):
        a, b = search(A, C), search(B, C)
        groups = {S: {k: a.groups[S][k] for k in (A, C)}}
        means = {(): dict(dps=100), A: dict(dps=102), C: dict(dps=105)}
        rows, _ = report.long_results(groups, means, means, a, b)
        self.assertEqual(rows[0]["selected_loss_pp"], 3)
        self.assertEqual(rows[1]["selected_loss_pp"], "")
        self.assertEqual(rows[1]["shortlist_loss_pp"], "")
        self.assertEqual(rows[1]["leader_in_five"], 1)

    def test_each_gain_uses_its_own_baseline(self):
        rows = report.errors(
            {(): 100, A: 105}, {(): dict(dps=200), A: dict(dps=210)}, {(): dict(dps=99)}
        )
        self.assertEqual(rows[1]["short_delta_error_pp"], 0)
        self.assertEqual(rows[1]["short_error_pct"], 100)
        self.assertEqual(rows[1]["refined_delta_error_pp"], "")
