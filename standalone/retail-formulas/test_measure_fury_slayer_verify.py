"""Verify the cold shortlist audit using synthetic rows only."""

import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import measure_fury_slayer_verify as study


def payload(labels, seed, count, top, unhinged=False):
    data = bytearray(study.UNHINGED_HEADER if unhinged else study.HEADER)
    for i, label in enumerate(labels):
        # The equipped baseline is last. Keep gains fixed across shortlists.
        gain = (study.UNHINGED_CONTROLS if unhinged else study.CONTROLS).index(label)
        rank = len(labels) if not i else len(labels) - i
        dps = 100 + gain
        entries = (70 if unhinged else 68) - (
            len(study.ids(label)) if label != "0" else 0
        )
        contender = int(rank <= top)
        reap = 0 if label in ("117406", "117385") else 1
        extra = ""
        if unhinged:
            values = (
                (0,) * 5 if label in ("112284,117383", "136074") else (5, 1.5, 3, 2, 20)
            )
            extra = "".join(f"\t{v}" for v in values)
        data.extend(
            f"{label}\t{entries}\t{seed}\t{count}\t{dps}\t0\t{gain}\t0\t{dps}\t{rank}\t{contender}\t{reap}{extra}\n".encode()
        )
    return bytes(data)


class Verify(unittest.TestCase):
    def setUp(self):
        self.trial = next(study.schedule())
        self.first = payload(study.CONTROLS, self.trial.seed, 512, 5)
        self.seed = study.following_seed(self.trial.seed, 512)
        self.selected = (study.CONTROLS[0], *study.CONTROLS[3:])
        self.second = payload(self.selected, self.seed, 4096, 1)

    def test_equipped_baseline_is_kept_when_it_loses(self):
        screen, verified = study.validate(self.trial, [self.first, self.second])
        self.assertFalse(screen["0"]["contender"])
        self.assertEqual(list(verified), list(self.selected))
        with self.assertRaises(ValueError):
            study.validate(
                self.trial, [self.first, payload(self.selected[1:], self.seed, 4096, 1)]
            )

    def test_no_reused_confirmation_or_partial_budget(self):
        for seed, count in [(self.trial.seed, 4096), (self.seed, 512)]:
            with self.assertRaises(ValueError):
                study.validate(
                    self.trial, [self.first, payload(self.selected, seed, count, 1)]
                )

    def test_a_full_sweep_must_retain_every_outsider(self):
        full = next(study.schedule(True))
        self.assertEqual(full.seed, self.seed)
        with self.assertRaises(ValueError):
            study.validate(full, [self.second], True)
        rows = study.validate(full, [payload(study.CONTROLS, self.seed, 4096, 1)], True)
        self.assertEqual(len(rows), 8)

    def test_unhinged_omissions_must_suppress_casts_damage_and_rage(self):
        trial = next(study.schedule(True))
        data = payload(study.UNHINGED_CONTROLS, trial.seed, 4096, 1, True)
        with self.assertRaises(ValueError):
            study.validate(trial, [data], matched=True)
        cases = {
            "112284,117383": (1, 0, 0, 0, 0),
            "136074": (0, 0, 1, 0, 0),
            "123770": (2, 1, 2, 4, 10),
            "0": (1, 1, 1, 1, -1),
        }
        for label, metrics in cases.items():
            lines = data.decode().splitlines()
            i = study.UNHINGED_CONTROLS.index(label) + 1
            lines[i] = "\t".join([lines[i].rsplit("\t", 5)[0], *map(str, metrics)])
            with self.subTest(label=label), self.assertRaises(ValueError):
                study.validate(
                    trial, ["\n".join(lines).encode()], matched=True, unhinged=True
                )

    def test_unhinged_run_reference_and_match_round_trip(self):
        controls = study.UNHINGED_CONTROLS
        self.assertEqual(controls, (*study.CONTROLS, "136074", "123770"))

        def fake_measure(cmd):
            _, _, seed, _, dest, *suffix = cmd
            self.assertEqual(suffix.pop(), "unhinged")
            seed = int(seed)
            dest.mkdir()
            if suffix:
                [stage] = suffix
                count = {"reference": 32768, "full": 4096}[stage]
                (dest / f"{stage}.tsv").write_bytes(
                    payload(controls, seed, count, 1, True)
                )
            else:
                (dest / "screen.tsv").write_bytes(payload(controls, seed, 512, 5, True))
                selected = ("0", *controls[-5:])
                (dest / "verify.tsv").write_bytes(
                    payload(selected, study.following_seed(seed, 512), 4096, 1, True)
                )
            return b"", dict.fromkeys(study.PARAMS, 1)

        with TemporaryDirectory() as tmp, patch.object(
            study, "measure", fake_measure
        ), redirect_stdout(StringIO()):
            folder = Path(tmp) / "results"
            study.run(Path(__file__), folder, unhinged=True)
            with self.assertRaises(ValueError):
                study.run(Path(__file__), folder, matched=True)
            study.run(Path(__file__), folder, matched=True, unhinged=True)
            study.check(folder, unhinged=True)
            rows, _ = study.load(folder, unhinged=True)
            ref = rows[self.trial.profile, "reference"]
            self.assertEqual(ref["136074"]["unhinged_rage"], 0)
            self.assertEqual(ref["123770"]["unhinged_bt"], 1.5)
