"""Audit synthetic bundles and the process order, without native runs."""

from contextlib import redirect_stdout
import csv
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_sudden as runner
from test_check_rotation_report import write
from test_verify_fury_sudden import fixture, predicted
import verify_fury_sudden as sudden


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def comparisons(paths):
    data = sudden.predictions(paths)
    sample = sudden.reference(fixture(), "low", "slayer", 300, 1200)
    rows = []
    for pair in reversed(runner.CASES):
        obs = sample.copy()
        if pair[1] == "thane":
            obs["simc_dps"] -= obs["simc_whirlwind_dps"]
            obs.update(simc_whirlwind_per_s=0, simc_whirlwind_dps=0)
        for group in data.values():
            expected = group[pair]
            rows.append(
                dict(
                    **expected,
                    **obs,
                    n=300,
                    seconds=1200,
                    seed=runner.SEED,
                    actor_sha256=sha256(sudden.actor(*pair).encode()).hexdigest(),
                    error_pct=100 * (float(expected["dps"]) / obs["simc_dps"] - 1)
                )
            )
    return rows


class Bundle(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "bundle"
        self.manifest = self.folder / runner.MANIFEST
        self.control = self.folder / runner.REFERENCE

    def bundle(self, coarse=False):
        commands = []

        def fake(command, path):
            commands.append(command)
            if command[0] == "model":
                write(path, predicted({"5": "Five", "1": "One"}[command[1]]))
            else:
                write(path, comparisons(command[5:]))
            return dict(
                file=path.name,
                seconds=0.25,
                max_rss_kib=120,
                sha256=sha256(path.read_bytes()).hexdigest(),
            )

        with patch.object(runner, "measure", side_effect=fake):
            runner.run("model", self.folder, "simc", coarse)
            with self.assertRaises(FileExistsError):
                runner.run("model", self.folder, "simc", coarse)
        return commands

    def test_both_grids_frozen_before_one_reference(self):
        commands = self.bundle()
        self.assertEqual(
            commands[:-1], [["model", "5", "--sudden"], ["model", "1", "--sudden"]]
        )
        self.assertEqual(
            commands[-1][3:],
            [
                "--simc",
                "simc",
                self.folder / "sudden-5.csv",
                self.folder / "sudden-1.csv",
            ],
        )
        records, cases = runner.audit(self.folder)
        self.assertEqual(len(records), 3)
        self.assertEqual(cases["Five"]["low", "slayer"]["simc_execute_cost"], 30)
        self.assertEqual(cases["One"]["high", "thane"]["execute_cost"], 40)
        out = io.StringIO()
        with redirect_stdout(out):
            runner.show(records, cases)
        self.assertIn("DPS шага 5 относительно шага 1", out.getvalue())
        with self.assertRaisesRegex(ValueError, "measurements"):
            runner.audit(self.folder, True)

    def test_coarse_only_excludes_unexpected_csv(self):
        commands = self.bundle(True)
        self.assertEqual(len(commands), 2)
        with self.assertRaisesRegex(ValueError, "measurements"):
            runner.audit(self.folder)
        (self.folder / "README.md").write_text("Notes")
        records, cases = runner.audit(self.folder, True)
        self.assertEqual(set(cases), {"Five"})
        out = io.StringIO()
        with redirect_stdout(out):
            runner.show(records, cases)
        self.assertNotIn("шага 1", out.getvalue())
        (self.folder / "sudden-1.csv").touch()
        with self.assertRaisesRegex(ValueError, "CSV files"):
            runner.audit(self.folder, True)

    def test_digests_and_order(self):
        self.bundle()
        entries = read(self.manifest)
        for row in entries:
            path = self.folder / row["file"]
            original = path.read_bytes()
            path.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "SHA256"):
                runner.audit(self.folder)
            path.write_bytes(original)
        for bad in [
            entries[::-1],
            entries[:-1],
            entries + entries[:1],
            [dict(entries[0], file="../other.csv"), *entries[1:]],
            [dict(entries[0], seconds="nan"), *entries[1:]],
            [dict(entries[0], max_rss_kib=0), *entries[1:]],
        ]:
            write(self.manifest, bad)
            with self.assertRaises(ValueError):
                runner.audit(self.folder)

    def test_rehashed_reference_is_checked_against_prediction_and_other_grid(self):
        self.bundle()
        entries = read(self.manifest)
        original = read(self.control)
        for changed, reason in [
            (original[:-1], "missing reference"),
            (original + [original[0]], "invalid reference"),
            *[
                ([dict(original[0], **fields), *original[1:]], message)
                for fields, message in [
                    (dict(seconds=42), "settings"),
                    (dict(actor_sha256="wrong"), "settings"),
                    (dict(prediction_sha256="wrong"), "frozen prediction"),
                    (dict(sd_per_s=1), "frozen prediction"),
                    (dict(simc_enrage_fraction=0.25), "shared reference"),
                    (dict(simc_dps=5), "damage"),
                    (dict(error_pct=0), "signed error"),
                    (dict(simc_sd_uptime=1.1), "Death rates"),
                    (dict(simc_execute_cost=0), "Execute rage"),
                ]
            ],
        ]:
            with self.subTest(reason=reason):
                write(self.control, changed)
                entries[-1]["sha256"] = sha256(self.control.read_bytes()).hexdigest()
                write(self.manifest, entries)
                with self.assertRaisesRegex(ValueError, reason):
                    runner.audit(self.folder)
