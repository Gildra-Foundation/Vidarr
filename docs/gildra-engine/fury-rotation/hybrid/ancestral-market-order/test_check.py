"""Reject corrupted receipts without touching the source data."""

import csv
from pathlib import Path
import tempfile
from unittest import TestCase, main

import check


class Corruption(TestCase):
    def expect_failure(self, table, column, value, index=0):
        with tempfile.TemporaryDirectory() as work:
            target = Path(work)
            for name in ("markets", "pairs"):
                source = check.HERE / f"{name}.csv"
                copy = target / source.name
                if name != table:
                    copy.symlink_to(source)
                    continue
                rows = check.read(source)
                self.assertNotEqual(rows[index][column], value)
                rows[index][column] = value
                with copy.open("w") as stream:
                    writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
                    writer.writeheader()
                    writer.writerows(rows)
            saved = check.DATA
            try:
                check.DATA = target
                with self.assertRaises(ValueError):
                    check.check()
            finally:
                check.DATA = saved

    def test_tied_pair_and_priority(self):
        pair = check.read(check.HERE / "pairs.csv")[0]
        self.expect_failure("pairs", "second", pair["third"])
        self.expect_failure("pairs", "actual", pair["other"])
        self.expect_failure("pairs", "local", "0")

    def test_stalled_or_duplicate_shortlist(self):
        self.expect_failure("markets", "unique", "0")
        self.expect_failure("markets", "top5", "1 2 3 4 4")
        self.expect_failure("markets", "max_relative_error", "nan")
        self.expect_failure("markets", "in_top5", "6")


if __name__ == "__main__":
    main()
