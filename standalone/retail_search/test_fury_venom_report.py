import csv
from itertools import islice
from pathlib import Path
from unittest import TestCase

from .fury_venom_reference import controls
from .fury_venom_report import compare, inputs

DOCS = Path(__file__).resolve().parents[2] / "docs/gildra-engine"


class VenomReport(TestCase):
    def setUp(self):
        with (DOCS / "fury-venom-simc-m75.csv").open() as f:
            self.rows = {r["case"]: r for r in csv.DictReader(f)}
        self.jobs = list(islice(controls(None), 4))
        self.native = [self.rows[name] for name, *_ in self.jobs]

    def test_driver_controls_keep_gear(self):
        samples = list(
            inputs(lambda changes: str(len(changes)), self.jobs, reversed(self.native))
        )
        self.assertEqual(len({tuple(line.split()[:-2]) for _, line, _ in samples}), 1)
        self.assertEqual(
            [line.split()[-2:] for _, line, _ in samples],
            [["0", "0"], ["344", "0"], ["0", "344"], ["344", "344"]],
        )
        self.assertTrue(all(line.startswith("0 ") for _, line, _ in samples))

    def test_auction_removes_matching_driver(self):
        name = "eu_neck_swap"
        row = self.rows[name]
        key = row["neck_key"]
        job = (
            name,
            dict(
                realm=1403,
                cost=3559700,
                parts=[("NECK", key, 1293103326, 3559700, 240952)],
            ),
            [],
            (),
        )

        def encode(changes):
            self.assertEqual(changes, [("NECK", key)])
            return "1"

        ((_, line, _),) = inputs(encode, [job], [row])
        self.assertEqual(line.split()[-2:], ["344", "0"])
        for field in ("cost_copper", "neck_auction", "neck_active", "neck_pct", "seed"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                list(inputs(encode, [job], [dict(row, **{field: "1"})]))

    def test_missing_or_duplicate_case(self):
        for rows in (self.native[1:], self.native + self.native[:1]):
            with self.assertRaises(ValueError):
                list(inputs(lambda changes: "0", self.jobs, rows))

    def test_gains_use_equipped_as_denominator(self):
        report = list(compare([("base_off", "", 95), ("base", "", 100)], [90, 120]))
        self.assertEqual(report[0]["rust_gain_pct"], -25)
        self.assertEqual(report[0]["simc_gain_pct"], -5)
        self.assertEqual(report[0]["gain_error_pp"], -20)
        self.assertEqual(report[1]["gain_error_pp"], 0)
        self.assertEqual(report[1]["dps_error_pct"], 20)
