"""Synthetic adaptive trials. No Rust process or previous report is used."""

import csv
import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import measure_fury_slayer_horizon as horizon
import measure_fury_storm_precision as study


def output(command, retry_count=256):
    _, bins, _, seed, groups, mode, mid, blade = command
    assert (bins, mid, blade) == ("1", "MID1", "blade")
    seed, groups = int(seed), int(groups)
    sample = mode == "fixed"
    confirm = seed if sample else study.following_seed(seed, groups)
    data = StringIO()
    writer = csv.writer(data, lineterminator="\n")
    writer.writerow(study.FIELDS.split(","))
    for i, omit in enumerate(horizon.BLADE_OMIT):
        # The first paired omission retries independently. The final
        # paired omission wins, exercising CSV quoting at both ends.
        retry = not sample and i == 1
        count = retry_count if retry else groups
        stream = study.following_seed(confirm, 4096) if retry else confirm
        pilot = "" if sample else (0.065 if omit else 0)
        dps = 1000 + 10 * i
        writer.writerow(
            [
                omit,
                bins,
                mode,
                seed,
                groups,
                stream,
                count,
                dps,
                1,
                1000,
                i,
                0.01 if omit else 0,
                pilot,
                count * 20,
                dps,
                7 - i,
                int(i >= 2),
            ]
        )
    return data.getvalue().encode(), dict.fromkeys(study.PARAMS, 1)


class Precision(unittest.TestCase):
    def test_blade_schedule_uses_five_seeds_and_one_serial_check(self):
        self.assertEqual(len(list(study.schedule(False))), 22)
        self.assertEqual(len(list(study.schedule(True, "MID1"))), 27)
        for mid in ("MID1", "MID2"):
            trials = list(study.schedule(True, mid, True))
            self.assertEqual(len(trials), 11)
            for mode in ("fast", "checked"):
                self.assertEqual(len({t[4] for t in trials if t[0] == mode}), 5)
            self.assertEqual(trials[-1], ("serial", 0, 1, 1, 511307, 128, "checked"))
        with self.assertRaises(ValueError):
            list(study.schedule(True, None, True))

    def test_pairs_checked_retry_and_saved_reference(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as log:
            folder = Path(tmp)
            with patch.object(study, "measure", side_effect=output):
                study.run(Path("unused"), folder, True, "MID1", True)
            # The runner has completed all trials before the reference exists.
            c = study.reference_case("MID1")
            ref = folder / c.file
            ref.write_bytes(b"fixture")
            with (folder / "measurements.csv").open("w") as stream:
                writer = csv.writer(stream)
                writer.writerow(horizon.META)
                writer.writerow(
                    [c.file, 1, 4, 1, 1, 1, 1, sha256(b"fixture").hexdigest()]
                )
            rows = {
                omit: dict(dps=1000 + 10 * i, gain_pct=i)
                for i, omit in enumerate(horizon.BLADE_OMIT)
            }
            with patch.object(horizon, "validate", return_value=rows) as validate:
                study.check(folder, True, "MID1", True)
                validate.assert_called_once_with(c, b"fixture", {}, True)
                self.assertIn(
                    "checked reference winner first / top 5 / contenders 5 5 5 of 5",
                    log.getvalue(),
                )
                ref.write_bytes(b"altered")
                with self.assertRaisesRegex(ValueError, c.file):
                    study.check(folder, True, "MID1", True)

    def test_rejects_replacement_without_an_increased_budget(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            folder = Path(tmp)
            with patch.object(
                study, "measure", side_effect=lambda cmd: output(cmd, 128)
            ):
                study.run(Path("unused"), folder, True, "MID1", True)
            with self.assertRaisesRegex(ValueError, "checked"):
                study.check(folder, True, "MID1", True)


if __name__ == "__main__":
    unittest.main()
