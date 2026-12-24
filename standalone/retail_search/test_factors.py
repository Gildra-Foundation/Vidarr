"""Reproduce the shortlist without access to the exhaustive control stream."""

import json
from statistics import mean
import unittest
from .depth import SEEDS
from .factor_rank import inputs, top
from .mixed import ROOT
from .final import Sample
from .test_depth import read


def errors(rows, scores, excluded):
    ref = [r["reference"]["dps"] for r in rows]
    best = ref.index(max(ref))
    holdout = set(range(len(rows))) - excluded
    absolute = [100 * abs(scores[i] / ref[i] - 1) for i in holdout]
    gain = [100 * abs(scores[i] / scores[0] - ref[i] / ref[0]) for i in holdout]
    return dict(
        n=len(holdout),
        mae=mean(absolute),
        maximum=max(absolute),
        gain=mean(gain),
        hit=best in top(rows, scores),
        best=best,
        regret=100 * (1 - max(ref[i] for i in top(rows, scores)) / ref[best]),
    )


def load(name):
    return json.loads(read(name=name)), json.loads(
        (ROOT / f"rank_{name}.json").read_bytes()
    )


class FactorsTest(unittest.TestCase):
    def test_blind_ranking(self):
        for name, seed in SEEDS.items():
            with self.subTest(name=name):
                data, report = load(name)
                rows = data["rows"]
                for r in rows:
                    del r["screen"], r["reference"]
                ref, groups = inputs(data, report, name)
                scores = [l * (g / ref) * (e / ref) for l, g, e in groups]
                self.assertEqual(len(report["probes"]), 16)
                self.assertEqual(report["scores"], scores)
                final = report["final"]
                self.assertEqual(final["shortlist"], top(rows, scores))
                self.assertEqual(final["baseline"], 0)
                keys = [*final["shortlist"], 0]
                previous = 0
                for j, round_ in enumerate(final["rounds"]):
                    self.assertEqual(round_["limit"], [750, 2000][j])
                    self.assertEqual(
                        [b["key"] for b in round_["batches"]],
                        keys if not j else final["rounds"][j - 1]["remaining"],
                    )
                    for b in round_["batches"]:
                        self.assertEqual(
                            b["seed"], seed + 5000000 + 6 * j + keys.index(b["key"])
                        )
                        self.assertEqual(b["n"], round_["limit"] - previous)
                        Sample(b["n"], b["dps"], b["se"])
                    previous = round_["limit"]
                self.assertEqual(previous, 2000)
                self.assertEqual(final["remaining"], final["rounds"][-1]["remaining"])
                self.assertIn(final["winner"], final["remaining"])
                self.assertEqual(final["resolved"], len(final["remaining"]) == 1)
                report["probes"].pop()
                with self.assertRaises(ValueError):
                    inputs(data, report, name)


if __name__ == "__main__":
    for name in SEEDS:
        data, report = load(name)
        print(
            name,
            errors(data["rows"], report["scores"], {p["i"] for p in report["probes"]}),
            report["final"]["seconds"],
        )
