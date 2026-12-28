"""Integrity checks for the independent, matched M70 controls."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_rotation_report import DEFAULT
import check_fury_strike_reuse as reuse
import measure_fury_strike_passives as study
import verify_fury_rotation as base
import verify_fury_strike_passives as verify

FOLDER = DEFAULT / "strike-passives"


class StrikePassives(unittest.TestCase):
    def test_reuse_requires_all_alternating_trials_and_exact_outputs(self):
        path = FOLDER / "reuse/measurements.csv"
        for times, peak in reuse.audit(FOLDER, path).values():
            self.assertEqual(len(times), 4)
            self.assertGreater(peak, 0)
        lines = path.read_text().splitlines()
        with TemporaryDirectory() as work:
            copy = Path(work) / "measurements.csv"
            for modified in (
                lines[:-1],
                [lines[0], lines[2], lines[1], *lines[3:]],
                [*lines[:-1], lines[-1][:-1]],
            ):
                copy.write_text("\n".join(modified) + "\n")
                with self.assertRaises(ValueError):
                    reuse.audit(FOLDER, copy)

    def test_paired_coverage_and_actor_isolation(self):
        _, data = study.audit(FOLDER)
        expected = {
            (h, pair, mode)
            for h in verify.PHASES
            for pair in base.CASES
            for mode in verify.TALENTS
        }
        self.assertEqual(len(data), len(expected))
        self.assertEqual({(r["health"], r["pair"], r["flags"]) for r in data}, expected)
        for h, (p, b), mode in expected:
            actor = verify.Control(b, h, mode).actor(p)
            empty = verify.Control(b, h, (0, 0)).actor(p)
            for entry, flag in zip((112209, 134226), mode, strict=True):
                key = f"/{entry}:1"
                self.assertEqual(actor.count(key), flag)
                actor = actor.replace(key, "")
            self.assertEqual(actor, empty)
        with (FOLDER / study.FORECAST[100]).open() as source, self.assertRaises(
            ValueError
        ):
            base.predictions(source, True)

    def test_reject_modified_identities_and_frequencies_before_scoring(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.csv"
            for reference, file, columns in [
                (
                    True,
                    study.REFERENCE[15],
                    ("actor_sha256", "simc_bloodthirst_per_s", "seed"),
                ),
                (
                    False,
                    study.FORECAST[15],
                    ("rb_per_s", "barbaric_training", "crushing_force", "enrage"),
                ),
            ]:
                with (FOLDER / file).open() as f:
                    data = list(csv.DictReader(f))
                for key in columns:
                    with path.open("w") as stream:
                        writer = csv.DictWriter(stream, fieldnames=data[0])
                        writer.writeheader()
                        writer.writerows([dict(data[0], **{key: "1"}), *data[1:]])
                    with self.subTest(key=key), self.assertRaises(ValueError):
                        verify.groups(path, 15, reference)

    def test_flat_crit_modifier_cannot_masquerade_as_a_multiplier(self):
        block = verify.groups(FOLDER / study.FORECAST[100], 100)
        pair = base.CASES[0]
        changed = block[0, 1][pair]
        changed["parts"]["bt"] *= 1.005
        with self.assertRaises(ValueError):
            study.validate_effects(block, pair, (0, 1), block[0, 0][pair], changed)


if __name__ == "__main__":
    unittest.main()
