import unittest
from pathlib import Path

import measure_fury_thane_verify as bench

ROOT = (
    Path(__file__).resolve().parents[2]
    / "docs/gildra-engine/fury-rotation/hybrid/thane-selection/verify"
)


class Shortlist(unittest.TestCase):
    def test_paired_contrasts_and_identity_are_checked(self):
        job, _, args = next(x for x in bench.jobs() if x[0] == "paired-1")
        data = (ROOT / (job + ".tsv")).read_bytes()
        pilot, checked, paired = bench.validate(data, args)
        self.assertIn(0, checked)
        self.assertEqual(list(checked), list(paired))
        lines = data.decode().splitlines()
        first = next(i for i, s in enumerate(lines) if s.startswith("verify\t"))
        for index, column, value in [
            (first, 1, "42"),
            (first, 2, str(bench.SEEDS[0])),
            (first, 3, "512"),
            (first, 4, "inf"),
            (first - 1, 8, "0"),
            (-1, 0, "99"),
            (-1, 2, "1"),
            (-1, 3, "-1"),
            (-1, 4, "0"),
        ]:
            with self.subTest(index=index, column=column):
                modified = lines.copy()
                fields = modified[index].split("\t")
                fields[column] = value
                modified[index] = "\t".join(fields)
                with self.assertRaises(ValueError):
                    bench.validate("\n".join(modified).encode(), args)

    def test_distant_rows_do_not_replace_plausible_winners(self):
        def row(mask, pct, error, rank, keep):
            return [
                "screen",
                str(mask),
                "1",
                "16",
                str(100 + pct),
                "2",
                str(pct),
                str(error),
                str(rank),
                str(keep),
                "1",
                "2",
                "1" if mask & 4 else "0",
                "0",
            ]

        # A wide band can reach first from outside the guaranteed five.
        rows = (
            [row(0, 0, 0, 7, 0)]
            + [row(i, 11 - i, 1, i, 1) for i in range(1, 6)]
            + [row(6, 5, 2, 6, 1)]
        )
        got = bench.ranking(iter(rows), "screen", range(7), 1, 16, 1, True)
        self.assertTrue(got[6]["contender"])
        rows[-1][9] = "0"
        with self.assertRaises(ValueError):
            bench.ranking(iter(rows), "screen", range(7), 1, 16, 1, True)
