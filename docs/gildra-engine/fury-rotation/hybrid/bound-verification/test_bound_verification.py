"""Refuse stale edits, ambiguous production sites and incomplete replay evidence."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verify_fury_reports as audit


class TreePinEvidence(unittest.TestCase):
    def test_only_the_recorded_candidate_site_migrates(self):
        self.assertEqual(audit.pin_mutations(), (4, 6))
        with TemporaryDirectory() as work:
            archived = Path(work) / "tree-hash/mutations.csv"
            current = Path(work) / "bound-verification/mutations.csv"
            for report in (archived, current):
                report.parent.mkdir()
                source = audit.REPORTS / report.relative_to(work)
                report.write_bytes(source.read_bytes())
            with patch.object(audit, "REPORTS", Path(work)):
                for path, row, field, value in [
                    (archived, 4, 2, audit.BOUND_PADDING[2]),
                    (archived, 4, 3, "parse(h, true)"),
                    (current, 4, 2, audit.ARCHIVED_PADDING[2]),
                    (current, 4, 3, "parse_bound(h, true, limit)"),
                    (current, 5, 5, "survived"),
                    (current, 6, 7, "other::test"),
                    (current, -1, 4, "101"),
                ]:
                    original = path.read_bytes()
                    with path.open() as src:
                        rows = list(csv.reader(src))
                    rows[row][field] = value
                    with path.open("w", newline="") as out:
                        csv.writer(out).writerows(rows)
                    with self.subTest(path=path, row=row, field=field):
                        with self.assertRaises(ValueError):
                            audit.pin_mutations()
                    path.write_bytes(original)

    def test_missing_and_duplicate_live_sites_fail(self):
        source = (audit.ROOT / "loadout.rs").read_text()
        site = audit.BOUND_PADDING[2]
        with TemporaryDirectory() as work, patch.object(audit, "ROOT", Path(work)):
            for replacement in [audit.ARCHIVED_PADDING[2], site + site]:
                (audit.ROOT / "loadout.rs").write_text(
                    source.replace(site, replacement)
                )
                with self.assertRaisesRegex(ValueError, "unique production site"):
                    audit.pin_mutations()


if __name__ == "__main__":
    unittest.main()
