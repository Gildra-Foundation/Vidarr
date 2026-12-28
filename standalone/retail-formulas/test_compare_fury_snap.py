"""Verify solver parity and damaged reports using only synthetic CSVs."""

from contextlib import redirect_stdout
from decimal import Decimal
from hashlib import sha256
import io
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import compare_fury_snap as audit
import test_measure_fury_snap as fixtures
from test_check_rotation_report import write
from test_measure_fury_sudden import read


class CompareSnap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        full = fixtures.SnapStudy()
        full.folder = cls.bundle = Path(tmp.name) / "synthetic"
        full.bundle()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.legacy, self.reach, self.final = (
            root / n for n in ("legacy", "reach", "final")
        )
        copytree(self.bundle, self.reach)
        copytree(self.reach, self.legacy)
        (self.legacy / "snap-reference.csv").unlink()
        write(
            self.legacy / "measurements.csv", read(self.reach / "measurements.csv")[:2]
        )

    def replace(self, entries):
        forecast = self.legacy / "snap-15.csv"
        write(forecast, entries)
        path = self.legacy / "measurements.csv"
        records = read(path)
        records[1]["sha256"] = sha256(forecast.read_bytes()).hexdigest()
        write(path, records)

    def test_graph_changes_and_last_decimal_are_allowed(self):
        entries = fixtures.forecasts(15)
        entries[0].update(
            states=19,
            links=37,
            residual="1e-10",
            dps="945.000001",
            execute_dps="100.000001",
            crushing_blow_dps="80.000000001",
            idle="1e-8",
        )
        self.replace(entries[::-1])
        a = audit.load(self.legacy, reference=False)
        b = audit.load(self.reach, reference=True)
        count, changes = audit.compare(a, b)
        self.assertEqual(count, 522)
        self.assertEqual(
            {name: delta for _, name, delta in changes},
            {
                name: -audit.UNIT[name]
                for name in ("dps", "execute_dps", "crushing_blow_dps", "idle")
            },
        )
        self.assertEqual((a.states, a.links, a.residual), (239, 499, Decimal("1e-10")))

    def test_reject_two_units_for_each_report_precision(self):
        before = audit.load(self.reach, reference=True)
        for field in ("dps", "bt_dps", "idle", "blast_uptime", "bloodbath_dot_dps"):
            entries = fixtures.forecasts(15)
            entries[0][field] = Decimal(str(entries[0][field])) + 2 * audit.UNIT[field]
            self.replace(entries)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                audit.compare(before, audit.load(self.legacy, reference=False))

    def test_invalid_predictions_and_fingerprints(self):
        for change in (
            dict(profile="other"),
            dict(residual=1.1e-10),
            dict(residual=-1e-11),
            dict(states=0),
            dict(links=1),
            dict(extra_field=1),
        ):
            entries = fixtures.forecasts(15)
            entries[0].update(change)
            self.replace(entries)
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.load(self.legacy, reference=False)
        self.replace(fixtures.forecasts(15)[:-1])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            audit.load(self.legacy, reference=False)
        for path, reference in ((self.legacy, False), (self.reach, True)):
            file = "snap-reference.csv" if reference else "snap-100.csv"
            (path / file).write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "SHA256"):
                audit.load(path, reference=reference)

    def test_all_pairs_with_and_without_third_reference(self):
        path = self.reach / "measurements.csv"
        records = read(path)
        records[-1].update(seconds=80, max_rss_kib=8192)
        write(path, records)
        copytree(self.legacy, self.final)
        with patch("subprocess.Popen", side_effect=AssertionError):
            run = audit.load(self.reach, reference=True)
            self.assertEqual((run.seconds, run.rss), (Decimal("0.2"), 100))
            for third, pairs in ((None, 1), (self.final, 3), (self.reach, 3)):
                with redirect_stdout(io.StringIO()) as output:
                    audit.show(self.legacy, self.reach, third)
                self.assertEqual(output.getvalue().count("проверено 522"), pairs)


if __name__ == "__main__":
    unittest.main()
