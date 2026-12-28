from pathlib import Path
import tempfile
import unittest

import measure_fury_storm_reck as bench

BUNDLE = (
    Path(__file__).resolve().parents[2]
    / "docs/gildra-engine/fury-rotation/hybrid/storm-reck"
)


class StormReck(unittest.TestCase):
    def test_comparison_preserves_limits_and_the_paired_budget(self):
        rows, _ = bench.check(BUNDLE)
        for hp in bench.HP:
            matrix = rows["prior", "matrix", "lattice", hp]
            expanded = rows["cache", "check", "lattice", hp]
            for a, b in zip(matrix, expanded):
                for value, se in (
                    ("dps", "se"),
                    ("gain_pct", "gain_se_pp"),
                    ("bath_bleed", "bath_bleed_se"),
                ):
                    self.assertLessEqual(
                        abs(float(a[value]) - float(b[value])), 5 * float(b[se]) + 1e-8
                    )
            self.assertEqual(
                rows["prior", "matrix", "extended", hp][0]["error"],
                "UnsupportedTalent(136451)",
            )
            self.assertEqual(
                rows["prior", "matrix", "proc", hp][0]["error"], "Chain(TooManyStates)"
            )
            for profile in bench.PROFILES[1:]:
                confirm = rows["cache", "adaptive", profile, hp]
                ref = rows["cache", "independent", profile, hp]
                self.assertNotEqual(confirm[0]["seed"], ref[0]["seed"])
                self.assertLess(int(confirm[0]["groups"]), int(ref[0]["groups"]))
        self.assertEqual(
            bench.command(dict(cache="bin"), ("cache", "adaptive", "extended", "15")),
            "bin extended 15 adaptive 4 913403 32 4 64 24".split(),
        )

    def test_inconsistent_rows_fail_even_if_their_digest_matches(self):
        rows, perf = bench.check(BUNDLE)

        def replay(case):
            output = [bench.HEADERS[bench.table(case)]]
            for row in rows[case]:
                changed = row.copy()
                if (
                    case == ("cache", "adaptive", "extended", "15")
                    and row["variant"] == "abandon"
                ):
                    changed[field] = value
                output.append(",".join(changed.values()))
            return ("\n".join(output) + "\n").encode(), {
                k: perf[case][k] for k in bench.PARAMS
            }

        for field, value in (
            ("overlap", "1"),
            ("grant_per_s", "0"),
            ("bath_ticks_per_s", "0"),
            ("wounds_carry_per_s", "2"),
            ("groups", "4"),
            ("seed", "913403"),
            ("gain_pct", "0"),
        ):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as work:
                folder = Path(work) / "data"
                bench.save(folder, replay)
                with self.assertRaises(ValueError):
                    bench.check(folder)
