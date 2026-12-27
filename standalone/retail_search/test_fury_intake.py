import csv
import unittest

from .fury_intake import REPORTS, controls, reconcile


def unpack(text):
    return {k: int(v) for k, v in (pair.split("=") for pair in text.split("|") if pair)}


class FuryIntakeTest(unittest.TestCase):
    def setUp(self):
        with (REPORTS / "fury-intake-m66.csv").open(newline="") as src:
            self.rows = [
                {k: int(v) if v.isdigit() else v for k, v in row.items()}
                for row in csv.DictReader(src)
            ]
        for row in self.rows:
            for field in ("exclusions", "gaps"):
                row[field] = unpack(row[field])

    def replay(self):
        return list(
            reconcile(
                self.rows,
                controls("market-role-m42.csv"),
                controls("market-trials-m57.csv"),
            )
        )

    def test_coverage(self):
        result = self.replay()
        self.assertEqual(len(result), 7)
        self.assertEqual(sum(r["total"] for r in result), 223001)
        self.assertEqual(sum(r["usable"] for r in result), 16424)
        self.assertEqual(sum(r["slot_variants"] for r in result), 17421)
        self.assertEqual(
            sum(r["gem_choices"] + r["enchant_choices"] for r in result), 1104728
        )

    def test_unknown_reason(self):
        self.rows[0]["exclusions"]["unknown"] = 1
        with self.assertRaisesRegex(ValueError, "lot imbalance"):
            self.replay()

    def test_duplicate_market(self):
        self.rows.append(self.rows[0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.replay()

    def test_missing_market(self):
        self.rows.pop()
        with self.assertRaisesRegex(ValueError, "missing markets"):
            self.replay()

    def test_missing_slot(self):
        self.rows[0]["slots"] = 15
        with self.assertRaisesRegex(ValueError, "slot coverage"):
            self.replay()

    def test_impossible_gem_count(self):
        self.rows[0]["gem_choices"] = 0
        with self.assertRaisesRegex(ValueError, "gem coverage"):
            self.replay()
