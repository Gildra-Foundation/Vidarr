import csv
from pathlib import Path
import tempfile
import unittest

import measure_fury_storm_joint as bench

BUNDLE = (
    Path(__file__).resolve().parents[2]
    / "docs/gildra-engine/fury-rotation/hybrid/elkardia"
)


class StormJoint(unittest.TestCase):
    def test_reference_is_not_a_sample_or_a_silent_fallback(self):
        rows, _ = bench.check(BUNDLE)
        for health in ("100", "15"):
            self.assertEqual(
                rows["matrix", "extended", health][0]["error"], "TooManyStates"
            )
            self.assertGreater(int(rows["matrix", "compact", health][0]["states"]), 0)
            ref = rows["exact48", "extended", health]
            for series in ("pilot", "fast", "exact24"):
                comparison = rows[series, "extended", health]
                self.assertNotEqual(ref[0]["seed"], comparison[0]["seed"])
                self.assertGreater(
                    int(ref[0]["batches"]), int(comparison[0]["batches"])
                )

    def test_replay_preserves_limits_and_the_exact_rage_options(self):
        self.assertEqual(
            bench.command(("unshared", "compact", "15"), "new", "previous"),
            ["previous", "compact", "15", "sample", "4", "908173", "32", "4", "64"],
        )
        self.assertEqual(
            bench.command(("matrix", "extended", "15"), "new", "previous"),
            ["new", "extended", "15", "matrix"],
        )
        self.assertEqual(
            bench.command(("fast", "extended", "100"), "new", "previous"),
            [
                "new",
                "extended",
                "100",
                "sample",
                "4",
                "908173",
                "32",
                "4",
                "64",
                "exact",
                "24",
            ],
        )

    def test_edited_values_changed_budget_and_missing_cases_fail(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for original in BUNDLE.glob("*.csv"):
                (folder / original.name).write_bytes(original.read_bytes())
            for name, col, text in [
                ("samples", "dps", "0"),
                ("samples", "batches", "2"),
                ("measurements", "workers", "3"),
                ("matrix", "states", ""),
                ("limits", "error", None),
            ]:
                with self.subTest(field=col):
                    p = folder / f"{name}.csv"
                    source = p.read_bytes()
                    with p.open() as f:
                        rows = list(csv.DictReader(f))
                    if text is None:
                        rows.pop()
                    else:
                        rows[0][col] = text
                    with p.open("w") as f:
                        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
                        writer.writeheader()
                        writer.writerows(rows)
                    with self.assertRaises(ValueError):
                        bench.check(folder)
                    p.write_bytes(source)
