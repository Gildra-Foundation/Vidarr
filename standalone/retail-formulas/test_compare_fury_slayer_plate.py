import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

import compare_fury_slayer_plate as audit


class PlateAudit(unittest.TestCase):
    def test_six_frozen_predictions_and_three_independent_pairs(self):
        out = io.StringIO()
        with redirect_stdout(out):
            audit.compare(audit.REPORT)
        self.assertIn("same winner 3 of 3", out.getvalue())

    def test_wrong_armor_and_changed_forecast_are_rejected(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            frozen = (audit.REPORT / "plate.csv").read_bytes()
            ref = (audit.REPORT / "plate-reference.csv").read_bytes()
            (folder / "plate.csv").write_bytes(frozen)
            (folder / "plate-reference.csv").write_bytes(
                ref.replace(b"2217.93", b"2218.93", 1)
            )
            with self.assertRaisesRegex(ValueError, "armor"):
                audit.compare(folder)
            (folder / "plate-reference.csv").write_bytes(ref)
            (folder / "plate.csv").write_bytes(frozen + b"\n")
            with self.assertRaisesRegex(ValueError, "frozen"):
                audit.compare(folder)
