import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import verify_fury_reports as audit
from verify_fury_reports import (
    MUTANTS,
    REPORTS,
    intake_mutations,
    mutation_counts,
    parallel_controls,
)


class AuditArchive(unittest.TestCase):
    def test_intake_inventory_requires_failed_assertions_and_a_clean_restore(self):
        self.assertEqual(intake_mutations(), 38)
        with (REPORTS / "tree-hash/mutations.csv").open() as src:
            rows = list(csv.reader(src))
        with (
            tempfile.TemporaryDirectory() as work,
            patch("verify_fury_reports.REPORTS", Path(work)),
        ):
            f = Path(work) / "tree-hash/mutations.csv"
            f.parent.mkdir()
            for row, field, new in [
                (1, 5, "killed"),
                (2, 7, ""),
                (2, 4, "0"),
                (2, 5, "survived"),
                (-1, 4, "101"),
            ]:
                changed = [r.copy() for r in rows]
                changed[row][field] = new
                with f.open("w", newline="") as out:
                    csv.writer(out).writerows(changed)
                with self.assertRaises(ValueError):
                    intake_mutations()

    def test_worker_replays_match_the_market_outputs(self):
        self.assertEqual(parallel_controls(), 8)

    def test_mutation_inventory_requires_baseline_failure_and_restore_evidence(self):
        src = MUTANTS / "after.csv"
        self.assertEqual(mutation_counts(src, "fury"), (19, 19))
        with src.open() as stream:
            rows = list(csv.reader(stream))
        with tempfile.TemporaryDirectory() as work:
            modified = Path(work) / "corrupted.csv"
            for bad in [rows[:-1], rows[1:], rows + [rows[-1]]]:
                with modified.open("w", newline="") as out:
                    csv.writer(out).writerows(bad)
                with self.assertRaises(ValueError):
                    mutation_counts(modified, "fury")
            for row, field, new in [
                (1, 5, "killed"),
                (2, 1, "other.rs"),
                (2, 4, "0"),
                (2, 7, ""),
                (2, 7, "unrelated::test"),
                (-1, 6, "0"),
            ]:
                with self.subTest(row=row, field=field):
                    bad = [r.copy() for r in rows]
                    bad[row][field] = new
                    with modified.open("w", newline="") as out:
                        csv.writer(out).writerows(bad)
                    with self.assertRaises(ValueError):
                        mutation_counts(modified, "fury")


class RacialMigration(unittest.TestCase):
    def test_only_the_original_racial_edit_is_accepted_in_each_archive(self):
        with tempfile.TemporaryDirectory() as work:
            copy = Path(work) / "copy.csv"
            for name, count in (("before", 10), ("after", 19)):
                report = MUTANTS / f"{name}.csv"
                self.assertEqual(mutation_counts(report, "fury"), (count, 19))
                with report.open() as stream:
                    rows = list(csv.reader(stream))
                idx = next(i for i, v in enumerate(rows) if v[0] == "race_crit")
                for field, value in enumerate(
                    ("renamed", "fury/equipped.rs", *audit.BOUND_RACE[2:])
                ):
                    bad = [r.copy() for r in rows]
                    bad[idx][field] = value
                    with copy.open("w", newline="") as out:
                        csv.writer(out).writerows(bad)
                    with (
                        self.subTest(name=name, field=field),
                        self.assertRaises(ValueError),
                    ):
                        mutation_counts(copy, "fury")
            filters, edits = audit.SUITES["fury"]
            for change in ([], [audit.ARCHIVED_RACE], [audit.BOUND_RACE] * 2):
                bad = [c for c in edits if c[0] != "race_crit"] + change
                with patch.dict(audit.SUITES, fury=(filters, bad)):
                    with self.assertRaisesRegex(ValueError, "race_crit"):
                        mutation_counts(report, "fury")

    def test_replay_translates_only_the_racial_edit_and_preserves_every_result(self):
        archive = MUTANTS / "after.csv"
        with archive.open() as stream:
            rows = list(csv.reader(stream))
        with (REPORTS / "racial-paths/mutations.csv").open() as stream:
            live = next(row for row in csv.reader(stream) if row[0] == "race_crit")
        self.assertEqual(tuple(live[:4]), audit.BOUND_RACE)
        row = next(v for v in rows if v[0] == "race_crit")
        self.assertEqual(live[4:6] + live[7:], row[4:6] + row[7:])
        row[:4] = live[:4]
        with tempfile.TemporaryDirectory() as work:
            replay = Path(work) / "current.csv"
            with replay.open("w", newline="") as out:
                csv.writer(out, lineterminator="\n").writerows(rows)
            audit.check_replay(replay, archive, "fury")
            data = replay.read_bytes()
            for bad in (
                archive.read_bytes(),
                data.replace(live[3].encode(), b"Default::default()"),
                data.replace(live[7].encode(), b"fury::static_priority::tests::other"),
                data + b"\n",
            ):
                self.assertNotEqual(data, bad)
                replay.write_bytes(bad)
                with self.assertRaises(ValueError):
                    audit.check_replay(replay, archive, "fury")
            gear = MUTANTS / "gear/after.csv"
            audit.check_replay(gear, gear, "gear")
            replay.write_bytes(gear.read_bytes() + b"\n")
            with self.assertRaises(ValueError):
                audit.check_replay(replay, gear, "gear")

    def test_migrated_sites_must_exist_exactly_once_in_production(self):
        read = Path.read_text
        sites = [(audit.BOUND_RACE[1], audit.BOUND_RACE[2])]
        sites.extend(
            ("fury/profile.rs", current[0])
            for _, current in audit.PROFILE_BINDINGS.values()
        )
        for source, site in sites:
            for replacement in ("", site + site):

                def altered(path, *args, **kwargs):
                    text = read(path, *args, **kwargs)
                    return (
                        text.replace(site, replacement)
                        if path == audit.ROOT / source
                        else text
                    )

                with self.subTest(site=site, replacement=replacement):
                    with patch.object(Path, "read_text", altered):
                        with self.assertRaisesRegex(
                            ValueError, "unique production site"
                        ):
                            if source == "fury/profile.rs":
                                intake_mutations()
                            else:
                                mutation_counts(MUTANTS / "after.csv", "fury")

    def test_profile_edits_must_match_before_mapping_to_new_gear_checks(self):
        with (REPORTS / "profile/mutations.csv").open() as stream:
            rows = list(csv.reader(stream))
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for name in (
                "tree-hash",
                "bound-verification",
                "preflight",
                "stream",
                "combined",
                "pairs",
            ):
                (root / name).symlink_to(REPORTS / name, target_is_directory=True)
            copy = root / "profile/mutations.csv"
            copy.parent.mkdir()
            for name, (_, live) in audit.PROFILE_BINDINGS.items():
                idx = next(i for i, v in enumerate(rows) if v[0] == name)
                for field, value in enumerate(("renamed", "fury/equipped.rs", *live)):
                    bad = [r.copy() for r in rows]
                    bad[idx][field] = value
                    with copy.open("w", newline="") as out:
                        csv.writer(out).writerows(bad)
                    with (
                        self.subTest(name=name, field=field),
                        patch.object(audit, "REPORTS", root),
                    ):
                        with self.assertRaises(ValueError):
                            intake_mutations()
