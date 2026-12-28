"""Verify the cold shortlist audit using synthetic rows only."""

import unittest
import measure_fury_slayer_verify as study


def payload(labels, seed, count, top):
    data = bytearray(study.HEADER)
    for i, label in enumerate(labels):
        # The equipped baseline is last. The first five exclude two additional entries.
        gain = i
        rank = len(labels) if not i else len(labels) - i
        dps = 100 + gain
        entries = 68 - (len(study.ids(label)) if label != "0" else 0)
        contender = int(rank <= top)
        reap = 0 if label in ("117406", "117385") else 1
        data.extend(
            f"{label}\t{entries}\t{seed}\t{count}\t{dps}\t0\t{gain}\t0\t{dps}\t{rank}\t{contender}\t{reap}\n".encode()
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
