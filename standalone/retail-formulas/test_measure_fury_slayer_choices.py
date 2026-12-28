"""Synthetic archives only. No process runs during these tests."""

import csv
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import measure_fury_slayer_choices as study


def payload(command):
    _, _, mode, seed, _, count, *rest = command
    seed, count = int(seed), int(count)
    data = StringIO()
    writer = csv.writer(data, lineterminator="\n")
    writer.writerow(study.FIELDS)

    def stage(label, masks, origin, n):
        # The independent reference prefers the opposite order. In the
        # screen the baseline is outside the cut and masks 1 and 5 tie.
        gains = {k: (k % 4) * (-1 if seed == study.REFERENCE else 1) for k in masks}
        ordered = sorted(masks, key=lambda k: -gains[k])
        cutoff = gains[ordered[4 if label == "screen" else 0]]
        for k in masks:
            g = gains[k]
            ranking = (
                [g, 0, ordered.index(k) + 1, int(g >= cutoff)]
                if label != "separate"
                else [""] * 4
            )
            writer.writerow(
                [label, k, origin, n, 100 + g, 0, k & 1, 5, 2, 1, 1, 20, 90, *ranking]
            )

    if mode == "pick":
        stage("screen", study.MASKS, seed, count)
        stage(
            "verify",
            [0, 1, 2, 3, 5, 6, 7],
            study.following_seed(seed, count),
            int(rest[0]),
        )
    else:
        stage(mode, study.MASKS, seed, count)
    return data.getvalue().encode(), dict(zip(study.PARAMS, [1, 2, 0, 1024]))


class Choices(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "study"
        with patch.object(study, "measure", side_effect=payload), redirect_stdout(
            StringIO()
        ):
            study.run(Path("synthetic"), self.folder)
        self.meta = self.folder / "measurements.csv"
        self.job = next(study.schedule())
        self.first = (self.folder / study.name(*self.job)).read_bytes()

    def test_check_keeps_baseline_and_reports_independent_misses(self):
        output = StringIO()
        with patch.object(
            study, "measure", side_effect=AssertionError
        ), redirect_stdout(output):
            study.check(self.folder)
        self.assertIn("(0, 6, 0, 6) of 6", output.getvalue())
        self.assertIn("verified [0, 1, 2, 3, 5, 6, 7]", output.getvalue())

    def test_manifest_and_hash(self):
        data = self.meta.read_bytes()
        for bad in (
            data.replace(b"profile", b"unknown", 1),
            data.replace(b"MID1", b"MID2", 1),
            data.replace(b",1,2,0,1024,", b",1,inf,0,1024,", 1),
            data + data.splitlines(True)[1],
        ):
            self.assertNotEqual(data, bad)
            self.meta.write_bytes(bad)
            with self.assertRaises(ValueError):
                study.load(self.folder)
        self.meta.write_bytes(data)
        (self.folder / study.name(*self.job)).write_bytes(self.first + b"\n")
        with self.assertRaisesRegex(ValueError, "sha256"):
            study.load(self.folder)

    def test_corrupt_rows(self):
        rows = list(csv.reader(self.first.decode().splitlines()))
        for i, k, value in [
            (0, "mask", "id"),
            (1, "dps", "nan"),
            (2, "mask", "0"),
            (2, "brutal", "0"),
            (2, "seed", "1"),
            (2, "gain_pct", "2"),
            (2, "gain_se_pp", "0.1"),
            (2, "rank", "6"),
            (2, "contender", "0"),
            (5, "decisions", "91"),
            (9, "groups", "1"),
            (9, "seed", "510013"),
            (9, "stage", "full"),
        ]:
            with self.subTest(row=i, field=k):
                copy = [r[:] for r in rows]
                copy[i][study.FIELDS.index(k)] = value
                with self.assertRaises(ValueError):
                    study.validate(
                        self.job, "\n".join(",".join(r) for r in copy).encode()
                    )
        with self.assertRaises(ValueError):
            study.validate(self.job, b"\n".join(self.first.splitlines()[:-1]))

    def test_rehashed_mismatched_results(self):
        meta = self.meta.read_text().splitlines()
        for file, reason in (
            ("MID1-1-1-pick.csv", "workers"),
            ("MID1-1-4-separate.csv", "separate"),
            ("MID1-2-4-pick.csv", "pick"),
        ):
            path = self.folder / file
            original = path.read_bytes()
            changed = original.replace(b",20,90,", b",20,91,")
            path.write_bytes(changed)
            job = next(
                i for i, j in enumerate(study.schedule(), 1) if study.name(*j) == file
            )
            rows = meta.copy()
            rows[job] = (
                rows[job].rsplit(",", 1)[0] + "," + study.sha256(changed).hexdigest()
            )
            self.meta.write_text("\n".join(rows) + "\n")
            with self.subTest(file=file), self.assertRaisesRegex(ValueError, reason):
                study.load(self.folder)
            path.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
