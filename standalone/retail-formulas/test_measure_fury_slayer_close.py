"""Synthetic audits of the optional third round. No Rust process is started."""

import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import measure_fury_slayer_close as close
import measure_fury_slayer_verify as v
from test_measure_fury_slayer_verify import payload


def fake(cmd):
    _, _, seed, _, dest, *suffix = cmd
    seed = int(seed)
    assert dest.is_absolute()
    dest.mkdir()
    controls = v.HASTE_CONTROLS

    def save(stage, labels, offset, count, top=1):
        data = payload(labels, v.following_seed(seed, offset), count, top, haste=True)
        if stage == "verify" and seed == v.SEEDS[0]:
            # Lower the winner's lower bound enough to admit the runner-up.
            lines = data.splitlines()
            row = lines[-1].split(b"\t")
            row[5] = row[7] = b"0.6"
            lines[-1] = b"\t".join(row)
            lines[-2] = lines[-2].replace(b"\t2\t0\t1\t", b"\t2\t1\t1\t")
            data = b"\n".join(lines) + b"\n"
        (dest / f"{stage}.tsv").write_bytes(data)

    if suffix == ["reference", "haste"]:
        save("reference", controls, 0, 16384)
    else:
        save("screen", controls, 0, 512, 5)
        save("verify", ("0", *controls[-5:]), 512, 4096)
        if suffix == ["refine", "haste"] and seed == v.SEEDS[0]:
            save("refine", ("0", *controls[-2:]), 4608, 16384)
    return b"", dict.fromkeys(v.PARAMS, 1)


class Close(unittest.TestCase):
    def test_round_trip_and_exact_prior(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            prior, folder = Path(tmp) / "prior", Path(tmp) / "results"
            with patch.object(v, "measure", fake):
                v.run(Path(__file__), prior, haste=True)
            with patch.object(close, "measure", side_effect=fake) as measure:
                close.run(Path(__file__), folder)
                self.assertEqual(measure.call_count, 6)
            close.check(folder, prior)
            self.assertEqual(len(list(folder.glob("*/refine.tsv"))), 2)
            with self.assertRaises(FileExistsError):
                close.run(Path(__file__), folder)
            for stage in ("refine", "screen"):
                path = folder / "MID1-1" / f"{stage}.tsv"
                data = path.read_bytes()
                path.write_bytes(data.replace(b"\t100\t", b"\t100.0\t", 1))
                with self.assertRaises(ValueError):
                    close.check(folder, prior)
                path.write_bytes(data)

    def test_reject_wrong_subset_seed_or_count(self):
        with TemporaryDirectory() as tmp:
            c = close.TRIALS[0]
            dest = Path(tmp) / "results"
            fake([None, c.profile, c.seed, c.workers, dest, "refine", "haste"])
            seed = v.following_seed(c.seed, 4608)
            labels = ("0", *v.HASTE_CONTROLS[-2:])
            for subset, s, n in (
                (labels[:-1], seed, 16384),
                (labels, c.seed, 16384),
                (labels, seed, 4096),
            ):
                (dest / "refine.tsv").write_bytes(payload(subset, s, n, 1, haste=True))
                with self.assertRaises(ValueError):
                    close.validate(c, dest)
