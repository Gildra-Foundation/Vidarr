"""Both shortlists must independently compete with the equipped character."""

import csv
from statistics import mean
import unittest

from . import fury81_thane_union as m


def table(suffix):
    with (m.SOURCE.parent / f"{m.NAME}-{suffix}.csv").open() as f:
        return list(csv.DictReader(f))


class ThaneUnion(unittest.TestCase):
    def test_winner_external_to_each_shortlist_and_owned_tie(self):
        rows = [
            dict(parts=[dict(slot="head", change=dict(itemId=i))], cost=20)
            for i in range(1, 8)
        ]
        alternative = dict(rows[-1], cost=10)
        group = dict(rows=rows + [alternative], snapshot="test", realm=1)
        short = {m.commands(row): dict(dps=i) for i, row in enumerate(rows)}
        pools = list(m.pools([(group, rows[:5])], short))
        _, prior, current, union, ordered = pools[0]
        self.assertEqual(len(prior & current), 3)
        self.assertEqual(len(union), 8)
        self.assertEqual(union[ordered[0]], alternative)
        scores = {key: dict(dps=100, se=1) for key in union}
        (tied,) = m.compare_winners(pools, scores, scores)
        self.assertEqual(tied["receipt"], "owned")
        self.assertEqual(tied["copper"], 0)
        for winner, expected in [(ordered[0], (0, 1)), (ordered[-1], (1, 0))]:
            data = dict(scores)
            data[winner] = dict(dps=105, se=1)
            (result,) = m.compare_winners(pools, data, data)
            self.assertEqual((result["winner_m81"], result["winner_hybrid"]), expected)
            self.assertEqual(result["loss_hybrid_pp"] + result["loss_m81_pp"], 5)
            self.assertEqual(result["winner_long"], 1)

    def test_mix_short_purchases_only_with_long_equipped(self):
        key = ("neck=1",)

        def model(base, purchase):
            return {(): dict(dps=base, se=1), key: dict(dps=purchase, se=1)}

        base, pick = m.metrics(model(100, 110), model(90, 108), model(100, 111), {()})
        self.assertEqual(base["error_with_long_base_pp"], 0)
        self.assertEqual(pick["short_gain_error_pp"], 10)
        self.assertEqual(pick["error_with_long_base_pp"], -2)
        self.assertEqual(pick["long_gain_error_pp"], 1)
        self.assertEqual(pick["source"], "M97")

    def test_complete_comparison_with_archived_controls(self):
        data = table("union")
        with (m.SOURCE.parent / (m.STEM + "-finalists.csv")).open() as f:
            archived = list(csv.DictReader(f))
        for row, expected in zip(data[: len(archived)], archived, strict=True):
            self.assertEqual({k: row[k] for k in expected}, expected)
        self.assertEqual(len({r["command_sha256"] for r in data}), len(data))
        self.assertEqual(sum(r["source"] == "M81" for r in data), 45)
        base, *picks = data
        self.assertEqual(base["source"], "M97")
        for r in picks:
            estimate = 100 * (float(r["short"]) / float(base["long"]) - 1)
            self.assertAlmostEqual(
                estimate - float(r["simc_gain"]),
                float(r["error_with_long_base_pp"]),
                delta=0.000002,
            )

        def mae(k):
            return mean(abs(float(row[k])) for row in picks)

        self.assertLess(mae("error_with_long_base_pp"), mae("short_gain_error_pp"))
        self.assertLess(mae("long_gain_error_pp"), mae("error_with_long_base_pp"))

    def test_all_published_market_pools(self):
        markets = table("markets")
        with (m.SOURCE.parent / (m.STEM + "-ranking.csv")).open() as f:
            for row, previous in zip(markets, csv.DictReader(f), strict=True):
                for key in ("snapshot", "realm"):
                    self.assertEqual(row[key], previous[key])
                self.assertEqual(row["overlap"], previous["checked_in_short_top5"])
                self.assertEqual(int(row["overlap"]) + int(row["purchases"]), 10)
                self.assertEqual(int(row["winner_hybrid"]), int(row["rank_short"]) <= 5)
                for mode in ("hybrid", "m81", "long"):
                    if int(row["winner_" + mode]):
                        self.assertEqual(float(row["loss_" + mode + "_pp"]), 0)
