import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .fury81_combat import SEED
from .fury81_picker_report import compare, errors, read_scores


class PairAudit(unittest.TestCase):
    def test_shortlist_miss_and_regret_use_native_equipped_dps(self):
        a, b = ("neck=1",), ("feet=2",)
        market = dict(snapshot="test", realm=1, rows=[{}, {}])
        first = {(): dict(cost=0), a: dict(cost=2)}
        second = {(): dict(cost=0), b: dict(cost=3)}
        controls = {(): dict(dps=100), a: dict(dps=105), b: dict(dps=104)}
        (row,) = compare(
            [(market, first, [b, a])], [(market, second, [b, a])], controls
        )
        self.assertEqual((row["overlap"], row["union"], row["rank"]), (0, 2, 2))
        self.assertEqual(row["native_wins"], 1)
        self.assertEqual(row["hybrid_wins"], 0)
        self.assertEqual(row["hybrid_loss_pp"], 1)
        controls[()]["dps"] = 106
        (row,) = compare(
            [(market, first, [a, b])], [(market, second, [b, a])], controls
        )
        self.assertEqual((row["receipt"], row["hybrid_wins"]), ("owned", 1))

    def test_unscored_fallback_excluded_from_model_errors(self):
        a, b = ("neck=1",), ("feet=2",)
        controls = {
            (): dict(dps=100, se=1),
            a: dict(dps=110, se=1),
            b: dict(dps=120, se=1),
        }

        def score(dps):
            return dict(dps=dps, se=2, n=20, procs=2, active_ms=20000)

        _, row = errors(controls, {(): score(200), a: score(222)})
        self.assertEqual(row["gain_error_pp"], 1.0)

    def test_no_missing_or_duplicate_finalists(self):
        with TemporaryDirectory() as d:
            target = Path(d) / "report.jsonl"
            sample = (
                json.dumps(dict(commands=[], n=2000, seed=SEED, dps=100, se=2)) + "\n"
            )
            target.write_text(sample * 2)
            with self.assertRaises(ValueError):
                read_scores(target, {()}, 2000, SEED)
            target.write_text(sample)
            with self.assertRaises(ValueError):
                read_scores(target, {(), ("feet=x",)}, 2000, SEED)
            with self.assertRaises(ValueError):
                read_scores(target, {()}, 2000, SEED + 1)
