"""Synthetic measurements only. No Rust or external verifier is started."""

from contextlib import redirect_stdout
from decimal import Decimal
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_shared as shared
import measure_fury_cooldowns as study
import verify_fury_rotation as base
from test_check_rotation_report import write
from test_measure_fury_burst_passives import forecasts as burst
from test_measure_fury_passives import forecasts as passives
from test_measure_fury_snap import forecasts as snap
from test_measure_fury_sudden import read
from test_verify_fury_blast import fixture as ordinary
from test_verify_fury_snap import fixture as cooldowns


def record(path, seconds, rss):
    return dict(
        file=path.name,
        seconds=seconds,
        max_rss_kib=rss,
        sha256=sha256(path.read_bytes()).hexdigest(),
    )


def control(folder, series, forecasts):
    folder.mkdir()
    records = []
    for health, file in series.files.items():
        write(folder / file, forecasts(health))
        records.append(record(folder / file, 1, 200))
    fixture = ordinary if series.name == "passives" else cooldowns
    adapter = series.adapter
    reports = {
        adapter.actor(p, b, adapter.Control(h, x, y)): fixture(
            p, adapter.Control(h, x, y)
        )
        for h in series.files
        for p in base.PROFILES
        for b, x, y in adapter.MODES
    }
    with patch.object(base, "verify_binary"), patch.object(
        base, "native", side_effect=lambda binary, actor, n, seconds: reports.pop(actor)
    ):
        write(folder / series.reference, list(study.compare(folder, "unused", series)))
    # These much larger external costs must not affect solver comparisons.
    records.append(record(folder / series.reference, 100, 8000))
    write(folder / study.MANIFEST, records)


class SharedStudy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def freeze(self, name, forecasts):
        series = shared.SERIES[name]
        folder = self.root / name
        commands = []

        def fake(command, path):
            commands.append(command)
            write(path, forecasts(15 if "--execute" in command else 100)[::-1])
            return record(path, 0.25, 100)

        # The control folder does not exist until both runs finish.
        with patch.object(study, "measure", side_effect=fake):
            shared.run("model", folder, series)
        first = ["model", "5", "--" + name, "--shared"]
        self.assertEqual(commands, [first, first + ["--execute"]])
        full = self.root / ("full-" + name)
        control(full, series, forecasts)
        return folder, full, series

    def test_all_series_ignore_external_cost_and_recheck_offline(self):
        for name, forecasts, cases, fields in (
            ("passives", passives, 16, 672),
            ("snap", snap, 12, 672),
            ("burst-passives", burst, 16, 928),
        ):
            with self.subTest(name=name), patch(
                "subprocess.Popen", side_effect=AssertionError
            ):
                folder, full, series = self.freeze(name, forecasts)
                result = shared.audit(folder, full, series)
                self.assertEqual((result.cases, result.fields), (cases, fields))
                self.assertEqual(result.changes, [])
                self.assertEqual(result.full, shared.Cost(Decimal(2), 200))
                self.assertEqual(result.shared, shared.Cost(Decimal("0.5"), 100))
                with redirect_stdout(io.StringIO()) as output:
                    shared.main(
                        ["--check", str(folder), "--series", name, "--full", str(full)]
                    )
                self.assertIn("4.0000×", output.getvalue())

    def test_only_damage_may_differ_by_one_last_place(self):
        folder, full, series = self.freeze("snap", snap)
        manifest = folder / study.MANIFEST
        path = folder / series.files[15]

        def replace(**changes):
            entries = snap(15)
            entries[0].update(changes)
            write(path, entries)
            write(manifest, [read(manifest)[0], record(path, 0.25, 100)])

        replace(
            dps="945.000001", execute_dps="100.000001", bloodbath_dps="70.000000001"
        )
        result = shared.audit(folder, full, series)
        self.assertEqual(len(result.changes), 3)
        for change in (
            dict(dps="945.000002"),
            dict(bloodbath_dps="70.000000002"),
            dict(residual=1e-12),
            dict(residual=2e-10),
            dict(states=21),
            dict(links=43),
            dict(enrage=0.50000001),
            dict(generated=12.01, wasted=0.17),
            dict(blast_lightning_per_s=0.013319999),
            dict(profile="other"),
            dict(grid="One"),
            dict(execute_phase=0),
        ):
            replace(**change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                shared.audit(folder, full, series)

    def test_require_two_complete_independent_manifests(self):
        folder, full, series = self.freeze("passives", passives)
        with self.assertRaises(FileExistsError):
            shared.run("unused", folder, series)
        with self.assertRaisesRegex(ValueError, "independent"):
            shared.audit(folder, folder, series)
        manifest = folder / study.MANIFEST
        records = read(manifest)
        for bad in (records[::-1], records[:1], [records[0], records[0]]):
            write(manifest, bad)
            with self.assertRaises(ValueError):
                shared.audit(folder, full, series)
        write(manifest, records)
        for path in (full / series.reference, folder / series.files[100]):
            data = path.read_bytes()
            path.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "SHA256"):
                shared.audit(folder, full, series)
            path.write_bytes(data)
        path = folder / series.files[15]
        write(path, read(path)[:-1])
        write(manifest, [records[0], record(path, 0.25, 100)])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            shared.audit(folder, full, series)
