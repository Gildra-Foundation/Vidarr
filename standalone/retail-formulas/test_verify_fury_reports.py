import csv
from pathlib import Path
import tempfile
import unittest

from verify_fury_reports import MUTANTS, mutation_counts, parallel_controls


class AuditArchive(unittest.TestCase):
    def test_worker_replays_match_the_market_outputs(self):
        self.assertEqual(parallel_controls(), 8)

    def test_mutation_inventory_requires_baseline_failure_and_restore_evidence(self):
        src = MUTANTS / "after.csv"
        self.assertEqual(mutation_counts(src, "fury"), (19, 19))
        with src.open() as stream:
            rows = list(csv.reader(stream))
        with tempfile.TemporaryDirectory() as work:
            modified = Path(work) / "corrupted.csv"
            for bad in [rows[:-1], rows[1:], rows + [rows[-1]]]:
                with modified.open("w", newline="") as out:
                    csv.writer(out).writerows(bad)
                with self.assertRaises(ValueError):
                    mutation_counts(modified, "fury")
            for row, field, new in [
                (1, 5, "killed"),
                (2, 1, "other.rs"),
                (2, 4, "0"),
                (2, 7, ""),
                (2, 7, "unrelated::test"),
                (-1, 6, "0"),
            ]:
                with self.subTest(row=row, field=field):
                    bad = [r.copy() for r in rows]
                    bad[row][field] = new
                    with modified.open("w", newline="") as out:
                        csv.writer(out).writerows(bad)
                    with self.assertRaises(ValueError):
                        mutation_counts(modified, "fury")
