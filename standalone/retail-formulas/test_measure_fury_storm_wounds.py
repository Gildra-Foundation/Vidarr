from pathlib import Path
import tempfile
import unittest

import measure_fury_storm_wounds as bench

BUNDLE = (
    Path(__file__).resolve().parents[2]
    / "docs/gildra-engine/fury-rotation/hybrid/storm-wounds"
)


class StormWounds(unittest.TestCase):
    def test_two_stage_budget_and_grid_controls(self):
        rows, _ = bench.check(BUNDLE)
        for hp in ("100", "15"):
            self.assertEqual(
                rows["matrix", "extended", hp][0]["error"], "TooManyStates"
            )
            confirmation = rows["adaptive", "extended", hp][1]
            self.assertNotEqual(confirmation["pilot_seed"], confirmation["seed"])
            self.assertEqual(confirmation["met"], "true")
            for series in ("same_grid", "independent"):
                control = rows[series, "extended", hp][1]
                self.assertNotEqual(control["seed"], confirmation["seed"])
                self.assertGreater(int(control["groups"]), int(confirmation["groups"]))
        self.assertGreater(
            int(rows["adaptive", "extended", "100"][1]["groups"]),
            int(rows["adaptive", "extended", "15"][1]["groups"]),
        )
        self.assertEqual(
            bench.command(("adaptive", "extended", "100"), "bin"),
            "bin extended 100 adaptive 4 90371 32 4 64 24 0.1 32 512".split(),
        )
        for profile in ("lattice", "compact"):
            matrix = rows["matrix", profile, "15"][1]
            estimate = rows["check", profile, "15"][1]
            self.assertLess(
                abs(float(matrix["gain_pct"]) - float(estimate["gain_pct"])),
                5 * float(estimate["gain_se_pp"]),
            )

    def test_holdout_has_fresh_seeds_and_a_common_accuracy_threshold(self):
        rows, perf = bench.check(BUNDLE)
        seeds = set()
        for i in (*bench.EXPLORATORY, *bench.HELD_OUT):
            case = f"reserve-{i:02}", "extended", "100"
            pilot = int(rows[case][1]["pilot_seed"])
            self.assertNotIn(pilot, seeds)
            seeds.add(pilot)
            self.assertEqual(pilot, 410700 + i)
            self.assertEqual(bench.command(case, "bin")[-3:], ["0.08", "32", "512"])
            self.assertEqual(
                rows[case][1]["seed"],
                rows[f"fixed-{i:02}", "extended", "100"][1]["seed"],
            )
        selected = bench.repeat_metrics(rows, perf, "reserve", bench.EXPLORATORY)
        # Some confirmations miss the stricter planning target of 0.08.
        # Compare all four methods to a common 0.10 pp SE threshold.
        self.assertEqual(selected["passed"], 24)
        self.assertEqual(selected["both"], 12)
        self.assertTrue(
            any(
                rows[f"reserve-{i:02}", "extended", "100"][1]["met"] == "false"
                for i in bench.EXPLORATORY
            )
        )

    def test_inconsistent_output_fails_even_with_a_new_digest(self):
        rows, perf = bench.check(BUNDLE)

        def replay(case):
            header = bench.HEADERS[bench.table(case)]
            data = [header]
            for i, original in enumerate(rows[case]):
                row = original.copy()
                if case == ("adaptive", "extended", "100") and i == 1:
                    row[field] = value
                data.append(",".join(row.values()))
            return ("\n".join(data) + "\n").encode(), {
                k: perf[case][k] for k in bench.PARAMS
            }

        for field, value in (
            ("carry_per_s", "2"),
            ("pilot_se_pp", "0"),
            ("met", "false"),
            ("groups", "32"),
            ("seed", "90371"),
            ("gain_pct", "0"),
        ):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as work:
                folder = Path(work) / "data"
                bench.save(folder, replay)
                with self.assertRaises(ValueError):
                    bench.check(folder)
