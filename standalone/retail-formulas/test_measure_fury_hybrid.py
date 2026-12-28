"""Exercise the launcher with a substitute command, without any Rust build."""

from contextlib import redirect_stdout
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_hybrid as launcher


class HybridLauncher(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "results"
        self.binary = Path(tmp.name) / "substitute"
        self.binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        self.binary.chmod(0o700)

    def test_one_process_records_only_forecast_and_manifest(self):
        params = ["8", str(2**64 - 1), "16", "1", "20"]
        with redirect_stdout(StringIO()) as text:
            launcher.main([str(self.binary), str(self.folder), *params])
        self.assertIn("workers=8", text.getvalue())
        self.assertEqual(
            {p.name for p in self.folder.iterdir()}, {"hybrid.csv", "measurements.csv"}
        )
        forecast = (self.folder / "hybrid.csv").read_bytes()
        self.assertEqual(forecast.decode().splitlines(), params)
        with (self.folder / "measurements.csv").open() as stream:
            (record,) = csv.DictReader(stream)
        self.assertEqual(record["file"], "hybrid.csv")
        self.assertEqual(record["sha256"], sha256(forecast).hexdigest())
        self.assertGreater(float(record["seconds"]), 0)
        self.assertGreater(int(record["max_rss_kib"]), 0)
        with self.assertRaises(FileExistsError):
            launcher.run(self.binary, self.folder, 1, 0, 2, 1, 1)
        self.assertEqual((self.folder / "hybrid.csv").read_bytes(), forecast)

    def test_omitted_parameters_match_example_defaults(self):
        with patch.object(
            launcher,
            "measure",
            return_value=dict(
                file="hybrid.csv", seconds=0.1, max_rss_kib=100, sha256="test"
            ),
        ) as measure, redirect_stdout(StringIO()):
            launcher.main(["local/fury_hybrid", str(self.folder)])
        measure.assert_called_once_with(
            [Path("local/fury_hybrid").resolve(), "1", "908173", "32", "4", "64"],
            self.folder / "hybrid.csv",
        )

    def test_reject_invalid_settings_before_creating_directory(self):
        with patch.object(launcher, "measure") as start:
            for index, value in [
                (0, 0),
                (0, 9),
                (1, -1),
                (1, 2**64),
                (2, 1),
                (2, 2**32),
                (3, 0),
                (4, -1),
            ]:
                args = [1, 0, 2, 1, 1]
                args[index] = value
                with self.assertRaises(ValueError):
                    launcher.run(self.binary, self.folder, *args)
            start.assert_not_called()
        self.assertFalse(self.folder.exists())

    def test_failed_process_does_not_publish_manifest(self):
        with patch.object(
            launcher, "measure", side_effect=subprocess.CalledProcessError(1, "model")
        ), self.assertRaises(subprocess.CalledProcessError):
            launcher.run(self.binary, self.folder, 1, 0, 2, 1, 1)
        self.assertFalse((self.folder / "measurements.csv").exists())


if __name__ == "__main__":
    unittest.main()
