"""Fresh substitute processes and offline checks for the hybrid benchmark."""

from contextlib import redirect_stdout, redirect_stderr
import builtins
import csv
from io import StringIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_hybrid_scaling as study
from check_fury_hybrid import CASES
from test_fury_hybrid import sample, write


def forecast(batches):
    rows = [
        dict(sample(key), seed=908173, batches=batches, warmup=4, cycles=64)
        for key in CASES
    ]
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


class Scaling(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = self.root / "substitute"
        self.folder = self.root / "study"

    def substitute(self, batches):
        lines = forecast(batches).splitlines(keepends=True)
        self.binary.write_text(
            "#!/bin/sh\nset -eu\n"
            'case "$1" in 1|2|4|8) ;; *) exit 4 ;; esac\n'
            f'[ "$2 $3 $4 $5" = "908173 {batches} 4 64" ]\n'
            'if [ "$#" = 6 ] && [ "$6" = "--case=5" ]; then\n'
            f"printf '%s' '{lines[0]+lines[6]}'\n"
            'else\n[ "$#" = 5 ]\n'
            f"""printf '%s' '{"".join(lines)}'\nfi\n"""
        )
        self.binary.chmod(0o700)

    def test_fresh_commands_and_offline_recheck(self):
        self.substitute(5)
        with redirect_stdout(StringIO()) as live:
            study.main(
                [str(self.binary), str(self.folder), "--repeats", "2", "--batches", "5"]
            )
        batches, groups = study.audit(self.folder)
        self.assertEqual(batches, 5)
        self.assertEqual(len(groups), 8)
        self.assertEqual(
            {p.name for p in self.folder.iterdir()},
            {"measurements.csv", "batch.csv", "single.csv"},
        )
        for values in groups.values():
            self.assertEqual(len(values), 2)
            for wall, user, system, rss in values:
                self.assertTrue(wall > 0 and min(user, system) >= 0 and rss > 0)
        with patch(
            "subprocess.Popen", side_effect=AssertionError("not offline")
        ), redirect_stdout(StringIO()) as offline:
            study.main(["--check", str(self.folder)])
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                study.main(["--check", str(self.folder), "--repeats", "2"])
        self.assertEqual(offline.getvalue(), live.getvalue())
        with self.assertRaises(FileExistsError):
            study.run(self.binary, self.folder)

    def test_defaults_and_reference_are_checked_after_measurement(self):
        self.substitute(32)
        saved = self.root / "saved.csv"
        saved.write_text(forecast(32))
        original = builtins.__import__

        def imports(name, *args, **kwargs):
            if name in {"check_fury_hybrid", "check_rotation_report"}:
                self.assertTrue((self.folder / "measurements.csv").is_file())
            return original(name, *args, **kwargs)

        with patch.object(study, "ARCHIVE", saved), patch(
            "builtins.__import__", imports
        ):
            study.run(self.binary, self.folder)
            batches, groups = study.audit(self.folder)
            self.assertEqual(batches, 32)
            self.assertEqual(sum(map(len, groups.values())), 24)
            saved.write_bytes(b"other forecast")
            with self.assertRaisesRegex(ValueError, "archived"):
                study.audit(self.folder)

    def test_extended_budget_uses_the_matching_archive(self):
        self.substitute(128)
        saved = self.root / "extended.csv"
        saved.write_text(forecast(128))
        study.run(self.binary, self.folder, 1, 128)
        with patch.object(study, "EXTENDED", saved):
            self.assertEqual(study.audit(self.folder)[0], 128)
            saved.write_text(forecast(32))
            with self.assertRaisesRegex(ValueError, "archived"):
                study.audit(self.folder)

    def test_offline_manifest_and_matching_row_checks(self):
        self.substitute(5)
        study.run(self.binary, self.folder, 1, 5)
        path = self.folder / "measurements.csv"
        with path.open() as stream:
            records = list(csv.DictReader(stream))
        for key, value in [
            ("workers", 3),
            ("repeats", 8),
            ("repeat", 0),
            ("batches", 2),
            ("wall_s", 0),
            ("sys_s", "nan"),
            ("user_s", -1),
            ("max_rss_kib", 0),
            ("sha256", "bad"),
        ]:
            with self.subTest(key=key):
                write(path, [*records[:-1], {**records[-1], key: value}])
                with self.assertRaises(ValueError):
                    study.audit(self.folder)
        write(path, records[:-1])
        with self.assertRaises(ValueError):
            study.audit(self.folder)
        write(path, records)
        single = self.folder / "single.csv"
        single.write_text(single.read_text().replace(",1100,", ",1101,"))
        with self.assertRaisesRegex(ValueError, "case 5"):
            study.audit(self.folder)
        single.write_text(single.read_text().replace(",steps", ",extra"))
        with self.assertRaisesRegex(ValueError, "columns"):
            study.audit(self.folder)

    def test_inconsistent_outputs_fail_before_manifest(self):
        self.substitute(5)
        original = study.measure

        def changed(cmd):
            data, record = original(cmd)
            if cmd[1] == "2":
                data = data.replace(b",1100,", b",1101,")
            return data, record

        with patch.object(study, "measure", changed), self.assertRaisesRegex(
            ValueError, "changed"
        ):
            study.run(self.binary, self.folder, 1, 5)
        self.assertFalse((self.folder / "measurements.csv").exists())
        with self.assertRaises(subprocess.CalledProcessError):
            study.run(self.binary, self.root / "failure", 1, 7)
        for repeats, batches in ((0, 32), (3, 1)):
            with self.assertRaises(ValueError):
                study.run(self.binary, self.root / "unused", repeats, batches)

    def test_median_wall_speedup_uses_independent_mode_baselines(self):
        groups = {
            (name, n): [(x * scale / n, 0.2, 0.1, 100) for x in (4.0, 2.0, 3.0)]
            for name, scale in (("single.csv", 1), ("batch.csv", 8))
            for n in study.WORKERS
        }
        with redirect_stdout(StringIO()) as out:
            study.show(5, groups)
        self.assertEqual(out.getvalue().count("8.000x"), 2)
        self.assertIn("2.000000/3.000000/4.000000", out.getvalue())


if __name__ == "__main__":
    unittest.main()
