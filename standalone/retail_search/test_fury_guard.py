import unittest
from .fury_guard import merge, route


class NativeGuard(unittest.TestCase):
    def test_only_clean_commands_reach_the_model(self):
        rows = [
            ("plain", [1, "a", None, "HEAD"]),
            ("proc", [1, "b", None, "NECK"]),
            ("unknown", [2, "c", None, "BACK"]),
        ]
        reasons = {
            "plain": (),
            "proc": ("native_handler",),
            "unknown": ("unknown_metadata",),
        }
        calls = []

        def encode(changes):
            calls.append(changes)
            return "0"

        model, fallback = route(rows, reasons, encode)
        self.assertEqual(calls, [[], [("HEAD", "a")]])
        self.assertEqual(set(fallback), {"proc", "unknown"})
        checks = {("proc",): (104.0, 100.0, 1.0), ("unknown",): (99.0, 100.0, 1.0)}
        scores = merge(model, [200.0, 206.0], fallback, checks)
        self.assertEqual(scores["proc"], (104.0, 100.0))
        self.assertEqual(scores["plain"], (206.0, 200.0))
        self.assertEqual(max(scores, key=lambda c: scores[c][0] / scores[c][1]), "proc")
        with self.assertRaises(ValueError):
            route(rows, {"plain": ()}, encode)
        with self.assertRaises(ValueError):
            merge(model, [200.0, 206.0], fallback, {})
        checks["unknown",] = (99.0, 105.0, 1.0)
        with self.assertRaises(ValueError):
            merge(model, [200.0, 206.0], fallback, checks)

    def test_no_fallback_still_uses_equipped(self):
        self.assertEqual(
            merge({"": "base", "a": "one"}, [10, 12], {}, {}), {"a": (12, 10)}
        )

    def test_worker_limit_and_distinct_depths(self):
        from pathlib import Path
        from unittest.mock import patch
        from .fury_guard import compute

        for workers in (1, 6):
            with patch(
                "retail_search.fury_guard.score", return_value=[100, 102]
            ) as rust, patch("retail_search.fury_guard.screen") as simc, patch(
                "retail_search.fury_guard.results", return_value={("p",): (105, 100, 1)}
            ):
                values = compute(
                    Path("."),
                    "exe",
                    "actor",
                    Path("out"),
                    {"": "a", "x": "b"},
                    {"p": ("native_spell",)},
                    workers,
                    10,
                    20,
                    3,
                )
                self.assertEqual(values["p"], (105, 100))
                self.assertEqual(rust.call_args.args[3:5], (10, max(1, workers - 3)))
                self.assertEqual(
                    simc.call_args.args[4:7], (20, 207121, min(3, workers))
                )

    def test_trial_budget_does_not_override_an_archive(self):
        from .fury_picker import main

        for kwargs in (
            {"adaptive": True},
            {"adaptive": 1},
            {"adaptive": 7, "m76": True},
        ):
            with self.assertRaises(ValueError):
                main(None, None, None, 1, **kwargs)
