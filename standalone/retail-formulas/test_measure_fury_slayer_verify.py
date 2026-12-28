"""Verify the cold shortlist audit using synthetic rows only."""

import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import measure_fury_slayer_horizon as horizon
import measure_fury_slayer_verify as study


def payload(labels, seed, count, top, unhinged=False, haste=False):
    data = bytearray(study.UNHINGED_HEADER if unhinged or haste else study.HEADER)
    controls = (
        study.HASTE_CONTROLS
        if haste
        else study.UNHINGED_CONTROLS if unhinged else study.CONTROLS
    )
    for i, label in enumerate(labels):
        # The equipped baseline is last. Keep gains fixed across shortlists.
        gain = controls.index(label)
        rank = len(labels) if not i else len(labels) - i
        dps = 100 + gain
        entries = (75 if haste else 70 if unhinged else 68) - (
            len(study.ids(label)) if label != "0" else 0
        )
        contender = int(rank <= top)
        reap = 0 if label in ("117406", "117385") else 1
        extra = ""
        if unhinged or haste:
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

        self.check_round_trip(controls, "unhinged", 32768)

    def test_haste_schedule_preserves_each_omission_and_the_joint_control(self):
        controls = study.HASTE_CONTROLS
        self.assertEqual(
            controls,
            (
                *study.UNHINGED_CONTROLS,
                "112224",
                "112267",
                "112275",
                "136076",
                "136449",
                "112224,112267,112275,136076,136449",
            ),
        )
        long = list(study.schedule(haste=True))
        self.assertEqual(
            [x.trial for x in long if x.profile == "MID1"],
            ["1", "2", "3", "serial", "reference"],
        )
        self.assertEqual(len(list(study.schedule(matched=True, haste=True))), 6)
        self.check_round_trip(controls, "haste", 16384)
        ref = long[-1]
        data = payload(controls, ref.seed, 16384, 1, haste=True)
        for malformed in (
            data.replace(b"0\t75\t", b"0\t70\t", 1),
            data.replace(b"\t70\t", b"\t74\t"),
            payload(controls, ref.seed, 32768, 1, haste=True),
        ):
            with self.assertRaises(ValueError):
                study.validate(ref, [malformed], haste=True)

    def check_round_trip(self, controls, flag, reference):
        mode = {flag: True}

        def fake_measure(cmd):
            _, _, seed, _, dest, *suffix = cmd
            self.assertEqual(suffix.pop(), flag)
            seed = int(seed)
            dest.mkdir()
            if suffix:
                [stage] = suffix
                count = {"reference": reference, "full": 4096}[stage]
                (dest / f"{stage}.tsv").write_bytes(
                    payload(controls, seed, count, 1, **mode)
                )
            else:
                (dest / "screen.tsv").write_bytes(
                    payload(controls, seed, 512, 5, **mode)
                )
                selected = ("0", *controls[-5:])
                (dest / "verify.tsv").write_bytes(
                    payload(selected, study.following_seed(seed, 512), 4096, 1, **mode)
                )
            return b"", dict.fromkeys(study.PARAMS, 1)

        with TemporaryDirectory() as tmp, patch.object(
            study, "measure", fake_measure
        ), redirect_stdout(StringIO()):
            folder = Path(tmp) / "results"
            study.run(Path(__file__), folder, **mode)
            with self.assertRaises(ValueError):
                study.run(Path(__file__), folder, matched=True)
            study.run(Path(__file__), folder, matched=True, **mode)
            study.check(folder, **mode)
            rows, _ = study.load(folder, **mode)
            ref = rows[self.trial.profile, "reference"]
            self.assertEqual(ref["136074"]["unhinged_rage"], 0)
            self.assertEqual(ref["123770"]["unhinged_bt"], 1.5)

    def test_variable_horizon_uses_actual_odd_contacts_and_all_75_entries(self):
        c = next(horizon.cases(haste=True))
        self.assertEqual((c.mode, c.budget, c.seed), ("exact", 150000, 0))
        active = sorted(horizon.BLADE_REQUIRED | horizon.BLADE_EXCLUDED)
        active = list(range(1, 76 - len(active))) + active
        fields = horizon.CONTACT_FIELDS
        row = dict.fromkeys(fields, 0)
        row.update(zip(fields[:8], (*c.args, 50000, 0, 75)))
        row.update(
            included=",".join(map(str, active)),
            omitted="",
            omnium="",
            status="ok",
            dps=5000,
            reck_casts=1,
            reck_seconds=4,
            decisions=5,
            work=123,
            bladestorm_casts=1,
            bladestorm_ticks=5.5,
            bladestorm_rage=41.25,
            bladestorm_dps=500,
            unhinged_dps=100,
            unhinged_bb=2.5,
            unhinged_crits=1.5,
            unhinged_rage=25,
            gushing_applications=1.5,
        )

        def parse(**changes):
            data = (
                "\t".join(fields)
                + "\n"
                + "\t".join(map(str, (row | changes).values()))
                + "\n"
            ).encode()
            return horizon.validate(c, data, {}, haste=True)

        self.assertEqual(parse()[0]["unhinged_bb"], 2.5)
        for bad in (
            dict(unhinged_bb=3.0),
            dict(unhinged_bb=1.0),
            dict(omitted="112267"),
            dict(entries=70),
            dict(unhinged_crits=2),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(**bad)
