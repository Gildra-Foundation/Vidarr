"""Synthetic fixtures for the two-phase Ragedrinker and Scent study."""

import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_rotation_report as report
from check_fury_blood_uncertainty import gain_interval, interval
import measure_fury_blood as study
import verify_fury_blood as verify
import verify_fury_rotation as base


def sample(health, pair, flags, reference=False):
    """Use simple test numbers, with different unrelated damage in M70 rows."""
    p, b = pair
    rage, scent = flags
    slayer = b == "slayer"
    execute = health == 15
    values = dict(
        auto=100,
        bt=100 + 4 * scent,
        rb=100 + 2 * rage,
        rampage=100,
        ww=100 * slayer,
        tc=100 * (not slayer),
        lightning=100 * (not slayer),
        slayer=100 * slayer,
    )
    sources = report.COMPONENTS.copy()
    if execute:
        values["execute"] = 100
        sources.update(
            execute=("execute",),
            lightning=(*sources["lightning"], base.EXECUTE_LIGHTNING),
        )
    row = dict(
        profile=p,
        branch=b,
        heroes=1,
        dps=sum(values.values()),
        ragedrinker=rage,
        scent_of_blood=scent,
    )
    if execute:
        row["execute_phase"] = 1
    if reference:
        actor = verify.Control(b, health, flags).actor(p)
        values["auto"] += 0.1 * rage
        values["rb"] -= 0.2 * rage
        values["bt"] += 0.3 * scent
        row.update(
            simc_enrage_fraction=0.5,
            simc_executioner_fraction=0.5 * slayer,
            simc_dps=sum(values.values()),
            simc_se=1,
            seed=base.SEED,
            n=verify.N,
            seconds=verify.SECONDS,
            actor_sha256=sha256(actor.encode()).hexdigest(),
        )
        row["error_pct"] = 100 * (row["dps"] / row["simc_dps"] - 1)
        if execute:
            row["simc_executioner_mean_stacks"] = int(slayer)
        for key, names in sources.items():
            for name in names:
                row[f"simc_{name}_per_s"] = 0.1 if values[key] else 0
                row[f"simc_{name}_dps"] = values[key] / len(names)
    else:
        spend = 8 + 2 * execute
        row.update(
            grid="Five",
            states=100,
            links=300,
            residual=1e-14,
            enrage=0.5,
            idle=0,
            generated=spend - 0.16,
            refunded=0.16,
            spent=spend,
            wasted=0,
        )
        if execute:
            row["execute_spend"] = 2
            row.update(
                {
                    f"executioner_{k}": v * slayer
                    for k, v in zip(report.EXECUTIONER, (0.5, 1, 1, 10, 0), strict=True)
                }
            )
        for key, amount in values.items():
            row[f"{key}_dps"] = amount
            if key != "auto":
                row[f"{key}_per_s"] = 0.1 if amount else 0
    return row


def write(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


class BloodIntervals(unittest.TestCase):
    def test_sample_error_is_already_standard_error_of_the_mean(self):
        row = dict(n=300, simc_dps=1000, simc_se=10)
        self.assertEqual(interval(row), (980.32, 1019.68))
        self.assertEqual(interval(dict(row, simc_se=0)), (1000, 1000))
        for bad in [dict(n=5), dict(simc_se=-1), dict(simc_dps=0)]:
            with self.assertRaises(ValueError):
                interval({**row, **bad})

    def test_bound_on_gain_uses_both_ends_of_the_denominator(self):
        a = dict(n=300, simc_dps=1000, simc_se=2)
        b = dict(n=300, simc_dps=1010, simc_se=1)
        lo, hi = gain_interval(a, b)
        self.assertAlmostEqual(lo, 100 * (1007.746 / 1004.508 - 1))
        self.assertAlmostEqual(hi, 100 * (1012.254 / 995.492 - 1))
        self.assertLess(lo, 1)
        self.assertGreater(hi, 1)


class BloodStudy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_hash_and_actor_contain_only_selected_full_ranks(self):
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

        def bits(text):
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        for health in verify.PHASES:
            for p, b in base.CASES:
                for flags in verify.TALENTS:
                    control = verify.Control(b, health, flags)
                    actor = control.actor(p)
                    data = bits(base.HERO_TALENTS[b])
                    offsets = (383, 390) if b == "slayer" else (394, 401)
                    for n, key, on in reversed(
                        list(zip(offsets, (136447, 136454), flags, strict=True))
                    ):
                        token = f"/{key}:1"
                        self.assertEqual(actor.count(token), on)
                        actor = actor.replace(token, "")
                        if on:
                            self.assertEqual(data[n], "0")
                            data = data[:n] + "1100" + data[n + 1 :]
                    self.assertEqual(actor, verify.Control(b, health, (0, 0)).actor(p))
                    self.assertEqual(
                        bits(control.talents).rstrip("0"), data.rstrip("0")
                    )

    @staticmethod
    def rows(health, reference=False):
        return [
            sample(health, pair, mode, reference)
            for pair in base.CASES
            for mode in verify.TALENTS
        ]

    def test_verify_requires_two_complete_forecasts_before_native(self):
        write(self.folder / verify.FORECAST[100], self.rows(100))
        write(self.folder / verify.FORECAST[15], self.rows(15)[:-1])
        with patch.object(base, "native") as native, self.assertRaises(ValueError):
            next(verify.compare(self.folder, 100, None))
        native.assert_not_called()

    def test_reject_cross_effects_and_bad_control_metadata(self):
        path = self.folder / "example.csv"
        for key, value, ref in [
            ("bt_dps", 101, False),
            ("rb_dps", 100, False),
            ("rb_dps", 111, False),
            ("rb_per_s", 0.100001, False),
            ("actor_sha256", "other", True),
            ("seed", 1, True),
            ("scent_of_blood", 1, False),
        ]:
            with self.subTest(key=key):
                rows = self.rows(15, ref)
                changed = rows[1]  # Ragedrinker alone
                if key.endswith("_dps"):
                    changed["dps"] += value - changed[key]
                changed[key] = value
                write(path, rows)
                with self.assertRaises(ValueError):
                    verify.groups(path, 15, ref)

    def test_offline_audit_reconciles_source_contributions_and_order(self):
        records = []
        for ref, files in ((False, verify.FORECAST), (True, verify.REFERENCE)):
            for health, name in files.items():
                path = self.folder / name
                write(path, self.rows(health, ref))
                records.append(
                    dict(
                        file=name,
                        seconds=1,
                        max_rss_kib=1,
                        sha256=sha256(path.read_bytes()).hexdigest(),
                    )
                )
        manifest = self.folder / "measurements.csv"
        write(manifest, records)
        _, totals = study.audit(self.folder)
        self.assertEqual(len(totals), 32)
        for row in totals:
            rage, scent = row["flags"]
            total = 600 + 100 * (row["health"] == 15)
            self.assertAlmostEqual(row["bt_error_pp"], -30 * scent / total)
            self.assertAlmostEqual(row["rb_error_pp"], 20 * rage / total)
            self.assertAlmostEqual(row["other_error_pp"], -10 * rage / total)
            self.assertAlmostEqual(
                row["gain_error_pp"], (-30 * scent + 10 * rage) / total
            )
        records[1], records[2] = records[2], records[1]
        write(manifest, records)
        with self.assertRaises(ValueError):
            study.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
