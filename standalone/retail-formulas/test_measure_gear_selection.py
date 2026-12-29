import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from measure_gear_selection import MARKETS, cases, check, eligible, full_leader, rounds


class GearSelectionReport(unittest.TestCase):
    def setUp(self):
        self.name, _, self.realm, _, self.trial, self.seed = next(
            row for row in cases() if row[3] == "confirm"
        )
        self.folder = MARKETS[self.realm][0].parent.parent / "gear-selection/runs"
        self.data = (self.folder / self.name).read_bytes()
        self.carts = eligible(self.realm)

    def verify(self, data, mode="confirm"):
        return rounds(data, self.realm, self.seed, self.trial, mode, self.carts)

    def test_confirm_requires_the_same_six_inputs_in_independent_groups(self):
        stage, rows = self.verify(self.data)
        self.assertEqual(stage, "refined")
        self.assertEqual(len(rows), 6)
        lines = self.data.decode().splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith("refined\t"))
        for bad in (lines[:start], lines[:-1], lines + lines[-1:], lines[::-1]):
            with self.assertRaises(ValueError):
                self.verify("\n".join(bad).encode())
        for row, col, value in [
            (start, -2, str(self.seed)),
            (start, -1, "4096"),
            (start, 7, "nan"),
            (start, 3, "999999"),
            (start, 11, "0"),
            (2, 6, "0"),
            (2, -2, str(self.seed)),
            (start - 1, -2, "0"),
        ]:
            fields = lines[row].split("\t")
            fields[col] = value
            bad = lines.copy()
            bad[row] = "\t".join(fields)
            with self.subTest(row=row, col=col), self.assertRaises(ValueError):
                self.verify("\n".join(bad).encode())

    def test_adaptive_checks_exactly_when_pilot_bands_overlap(self):
        for name, _, realm, mode, trial, seed in cases():
            if mode != "adaptive":
                continue
            with self.subTest(realm=realm, trial=trial):
                data = (self.folder / name).read_bytes()
                carts = eligible(realm)
                stage, result = rounds(data, realm, seed, trial, mode, carts)
                self.assertEqual(len(result), 6)
                if stage == "refined":
                    bad = data.split(b"refined\t", 1)[0]
                else:
                    bad = (
                        self.folder / name.replace("adaptive", "confirm")
                    ).read_bytes()
                with self.assertRaises(ValueError):
                    rounds(bad, realm, seed, trial, mode, carts)

    def test_full_control_needs_both_archived_hash_and_every_cart(self):
        archive = MARKETS[self.realm][0].parent
        data = (archive / "full.tsv").read_bytes()
        manifest = (archive / "runs.csv").read_text()
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            runs = folder / "runs.csv"
            full = folder / "full.tsv"
            runs.write_text(manifest)
            # Parsing still gives the same rows. Only the digest can detect this.
            full.write_bytes(data.replace(b"\n", b"\r\n"))
            with self.assertRaisesRegex(ValueError, "unverified source"):
                full_leader(folder, self.carts, self.realm)
            # Keep the baseline and leaders but drop one losing purchase.
            truncated = b"".join(data.splitlines(keepends=True)[:-1])
            full.write_bytes(truncated)
            runs.write_text(
                manifest.replace(
                    sha256(data).hexdigest(), sha256(truncated).hexdigest()
                )
            )
            with self.assertRaisesRegex(ValueError, "full coverage"):
                full_leader(folder, self.carts, self.realm)

    def test_every_mode_reports_a_different_or_missing_control_winner(self):
        # A control win by the baseline is a hit but not a match in these
        # reports. Also test a real cart outside the two frozen shortlists.
        for control, hit in [(0, True), (1, False)]:
            output = StringIO()
            with patch(
                "measure_gear_selection.full_leader", return_value=control
            ), redirect_stdout(output):
                check(self.folder)
            rows = [line for line in output.getvalue().splitlines() if ".tsv " in line]
            self.assertEqual(
                [line.split()[0] for line in rows], [case[0] for case in cases()]
            )
            self.assertTrue(any(" pick " in line for line in rows))
            self.assertTrue(any(" refined " in line for line in rows))
            for line in rows:
                self.assertIn(
                    f"control {control} in_finalists {hit} same_winner False", line
                )
