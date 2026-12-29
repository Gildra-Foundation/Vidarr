"""Corrupt one part of a saved measurement at a time."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

import compare


class ReuseReport(unittest.TestCase):
    def setUp(self):
        self.raw = (compare.HERE / "runs.jsonl").read_text().splitlines()

    def changed(self, edit, reason):
        rows = [json.loads(line) for line in self.raw]
        edit(rows)
        with tempfile.TemporaryDirectory() as work, redirect_stdout(io.StringIO()):
            target = Path(work) / "bad"
            target.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with self.assertRaisesRegex(ValueError, reason):
                compare.check(target)

    def test_decisions_and_timing(self):
        self.changed(lambda a: a.pop(), "schedule")
        self.changed(lambda a: a[1].update(digest="copied"), "decisions")
        self.changed(
            lambda a: a[3]["complete"]["jobs"][1].update(leader=999), "decisions"
        )
        self.changed(lambda a: a[0]["timing"].update(wall_s="nan"), "measurement")
        self.changed(lambda a: a[5]["timing"].update(max_rss_kib=0), "timing")

    def test_batch_membership_and_capacity(self):
        for key, value, reason in (
            ("jobs", [1, 4, 7, 10, 13, 16], "jobs"),
            ("candidates", 11, "batch membership"),
            ("before", 6, "sharing"),
            ("workers", 5, "verification grants"),
            ("reserved_bytes", 1, "scratch"),
        ):
            with self.subTest(key=key):
                self.changed(
                    lambda a: a[0]["resources"]["verification_batches"][0].update(
                        {key: value}
                    ),
                    reason,
                )
        self.changed(lambda a: a[1]["resources"]["workers"].pop(), "grants")
        self.changed(
            lambda a: a[2]["resources"].update(refinement_workers=[0] * 42),
            "refinement_workers",
        )


if __name__ == "__main__":
    unittest.main()
