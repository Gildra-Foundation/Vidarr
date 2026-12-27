"""Generate small artificial reports. No stored results or simulation needed."""

import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_rotation_report import audit, cases
from verify_fury_rotation import actor

RUNS = [
    ("base-exact.csv", "Exact", 0),
    ("base-1.csv", "One", 1),
    ("base-5.csv", "Five", 5),
    ("base-2.csv", "Two", 2),
    ("heroes-5.csv", "Five", 5),
]


def pair(profile, branch, hero, grid, step, execute=False):
    """Four 100 DPS sources plus WW, TC or procs where applicable."""
    slayer = branch == "slayer"
    parts = dict(
        auto=100,
        bt=100,
        rb=100,
        rampage=100,
        ww=100 if slayer else 0,
        slayer=100 if hero and slayer else 0,
        tc=100 if hero and not slayer else 0,
        lightning=100 if hero and not slayer else 0,
    )
    if execute:
        parts["execute"] = 100
    total = sum(parts.values())
    diff = step if profile == "low" else -step
    # Change BT damage only. A positive or negative error should survive.
    pred = dict(
        profile=profile,
        branch=branch,
        dps=total + diff,
        grid=grid,
        heroes=int(hero),
        states=20,
        links=42,
        residual=0.0,
        enrage=0.5,
        idle=0.0,
        generated=8.0,
        refunded=0.16,
        spent=8.0,
        wasted=0.16,
    )
    if execute:
        # A cast every ten seconds at the minimum or maximum rage cost.
        cost = 2 if slayer else 4
        pred.update(
            execute_phase=1, execute_spend=cost, spent=8 + cost, generated=8 + cost
        )
    for name, value in parts.items():
        pred[f"{name}_dps"] = value + (diff if name == "bt" else 0.0)
        if name != "auto":
            pred[f"{name}_per_s"] = 0.1 if value else 0.0
    ref = dict(
        profile=profile,
        branch=branch,
        dps=total + diff,
        simc_dps=total,
        simc_se=0.1,
        error_pct=100 * diff / total,
        n=300,
        seconds=1200,
        seed=301901,
        simc_enrage_fraction=0.5,
        actor_sha256=sha256(actor(profile, branch, hero, execute).encode()).hexdigest(),
    )
    sources = dict(
        auto_attack_mh=60,
        auto_attack_oh=40,
        bloodthirst=100,
        raging_blow=100,
        rampage=100,
        whirlwind=parts["ww"],
    )
    if hero:
        ref.update(heroes=1, simc_executioner_fraction=0.5 if slayer else 0.0)
        sources.update(
            slayers_strike=parts["slayer"],
            thunder_clap=parts["tc"],
            lightning_strike_raging_blow=parts["lightning"] * 0.6,
            lightning_strike_thunder_clap=parts["lightning"] * 0.4,
        )
    if execute:
        ref.update(execute_phase=1)
        sources["execute"] = 100
    if execute and hero:
        sources["lightning_strike_raging_blow"] = parts["lightning"] * 0.3
        sources["lightning_strike_execute"] = parts["lightning"] * 0.3
        pred.update(
            executioner_uptime=0.6 if slayer else 0,
            executioner_mean_stacks=1.5 if slayer else 0,
            executioner_at_execute=1.6 if slayer else 0,
            executioner_bonus_dps=4.5 if slayer else 0,
            executioner_overflow_bound=0.004 if slayer else 0,
        )
        ref["simc_executioner_mean_stacks"] = 1.25 if slayer else 0
    for name, value in sources.items():
        ref[f"simc_{name}_dps"] = value
        ref[f"simc_{name}_per_s"] = 0.1 if value else 0.0
    return pred, ref


def write(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.manifest = self.folder / "measurements.csv"
        self.populate(RUNS)

    def populate(self, runs):
        self.tables = {}
        refs = {}
        for name, grid, step in runs:
            hero = name.startswith("heroes-")
            execute = "execute-" in name
            rows = [
                pair(p, b, hero, grid, step, execute)
                for b in ("slayer", "thane")
                for p in ("low", "high")
            ]
            self.tables[name] = [r for r, _ in rows]
            if name.endswith("-1.csv") or name == "heroes-5.csv":
                filename = name.rsplit("-", 1)[0] + "-reference.csv"
                # References may be reordered. Matching by row number would fail.
                refs[filename] = [r for _, r in reversed(rows)]
        self.tables.update(refs)

    def save(self):
        manifest = []
        for name, rows in self.tables.items():
            path = self.folder / name
            write(path, rows)
            manifest.append(
                dict(
                    file=name,
                    seconds=0.5,
                    max_rss_kib=123,
                    sha256=sha256(path.read_bytes()).hexdigest(),
                )
            )
        write(self.manifest, manifest)
        return manifest

    def test_summary_and_differences(self):
        self.save()
        out = audit(self.folder)
        self.assertAlmostEqual(out["controls"]["base-1.csv"]["mae_pct"], 0.225)
        self.assertAlmostEqual(out["overall"]["peak_pct"], 500 / 600)
        self.assertEqual(out["overall"]["mae_dps"], 3.0)
        case = out["controls"]["heroes-5.csv"]["cases"]["high/thane"]
        self.assertEqual(case["components"]["bt"], -5.0)
        self.assertEqual(case["components"]["auto"], 0.0)
        self.assertEqual(case["components"]["lightning"], 0.0)
        self.assertEqual(out["base_vs_exact"]["base-2.csv"]["mae_dps"], 2.0)
        self.assertEqual(out["measurements"]["base-reference.csv"]["max_rss_kib"], 123)
        self.assertEqual(out["measurements"]["heroes-5.csv"]["seconds"], 0.5)

    def test_manifest_order_and_scope(self):
        rows = self.save()
        for bad in [
            rows[:-1],
            rows + [rows[0]],
            rows[:4] + [rows[-1]] + rows[4:-1],
            [dict(rows[0], file="../other.csv"), *rows[1:]],
            [dict(rows[0], seconds="nan"), *rows[1:]],
            [dict(rows[0], max_rss_kib="0"), *rows[1:]],
        ]:
            write(self.manifest, bad)
            with self.assertRaises(ValueError):
                audit(self.folder)

    def test_digest_precedes_parsing(self):
        for row in self.save():
            with self.subTest(file=row["file"]):
                path = self.folder / row["file"]
                original = path.read_bytes()
                path.write_bytes(b"tampered")
                with self.assertRaisesRegex(ValueError, "SHA256"):
                    audit(self.folder)
                path.write_bytes(original)

    def test_missing_and_duplicate_pairs(self):
        rows = self.tables["heroes-reference.csv"]
        for bad in [rows[:-1], rows[:-1] + [rows[0]]]:
            self.tables["heroes-reference.csv"] = bad
            self.save()
            with self.assertRaisesRegex(ValueError, "pair"):
                audit(self.folder)

    def test_execute_controls_and_grids(self):
        self.populate([("execute-5.csv", "Five", 5), ("execute-1.csv", "One", 1)])
        rows = self.save()
        result = audit(self.folder)
        self.assertNotIn("base_vs_exact", result)
        self.assertEqual(result["overall"]["mae_dps"], 1.0)
        self.assertEqual(
            result["controls"]["execute-1.csv"]["reference"], "execute-reference.csv"
        )
        diff = result["execute_vs_one"]["execute-5.csv"]
        self.assertEqual(diff["mae_dps"], 4.0)
        self.assertEqual(diff["cases"]["low/slayer"]["components"]["execute"], 0.0)
        self.assertAlmostEqual(diff["peak_pct"], 400 / 499)
        for bad in [
            rows[1:],
            [rows[0], rows[2], rows[1]],
            rows + [dict(rows[0], file="base-1.csv")],
        ]:
            write(self.manifest, bad)
            with self.assertRaises(ValueError):
                audit(self.folder)

    def test_combined_hero_execute_comparison(self):
        self.populate(
            [("heroes-execute-5.csv", "Five", 5), ("heroes-execute-1.csv", "One", 1)]
        )
        manifest = self.save()
        result = audit(self.folder)
        controls = result["controls"]["heroes-execute-1.csv"]
        self.assertEqual(controls["reference"], "heroes-execute-reference.csv")
        diff = controls["cases"]["low/slayer"]["executioner"]
        self.assertAlmostEqual(diff["delta"]["uptime"], 0.1)
        self.assertEqual(diff["delta"]["mean_stacks"], 0.25)
        self.assertEqual(diff["model"]["bonus_dps"], 4.5)
        self.assertNotIn("bonus_dps", diff["control"])
        self.assertEqual(controls["cases"]["low/thane"]["components"]["lightning"], 0.0)
        self.assertEqual(controls["cases"]["low/thane"]["components"]["execute"], 0.0)
        self.assertEqual(result["execute_vs_one"]["heroes-execute-5.csv"]["mae_dps"], 4)
        manifest[-1]["file"] = "execute-reference.csv"
        write(self.manifest, manifest)
        with self.assertRaisesRegex(ValueError, "invalid file"):
            audit(self.folder)

    def test_combined_hero_execute_inconsistencies(self):
        first, other, ref = (
            "heroes-execute-1.csv",
            "heroes-execute-5.csv",
            "heroes-execute-reference.csv",
        )
        self.populate([(other, "Five", 5), (first, "One", 1)])
        self.reject_changes(
            [
                (first, dict(heroes=0), "hero mode"),
                (first, dict(execute_phase=0), "execute phase"),
                (other, dict(executioner_mean_stacks=0.5), "Executioner stacks"),
                (first, dict(executioner_at_execute=5.1), "Executioner prediction"),
                (first, dict(executioner_bonus_dps=200), "Executioner prediction"),
                (
                    other,
                    dict(executioner_overflow_bound=1.01),
                    "Executioner prediction",
                ),
                (ref, dict(simc_executioner_mean_stacks=1), "Executioner on Thane"),
                (ref, dict(simc_lightning_strike_execute_dps=60), "reference damage"),
                (
                    ref,
                    dict(simc_lightning_strike_execute_per_s=0.2),
                    "Execute lightning",
                ),
                (ref, dict(simc_execute_dps=130), "reference damage"),
            ]
        )

    def test_weapon_phase_metadata_and_resource_balance(self):
        self.populate([("execute-1.csv", "One", 1)])
        table = self.tables["execute-1.csv"]
        path = self.folder / "phase-3.csv"
        for row in table:
            row["weapon_bins"] = 3
        write(path, table)
        cases("execute-1.csv", path.read_bytes(), 3)
        with self.assertRaisesRegex(ValueError, "weapon bin count"):
            cases("execute-1.csv", path.read_bytes(), 2)
        table[0]["spent"] += 1
        write(path, table)
        with self.assertRaisesRegex(ValueError, "rage balance"):
            cases("execute-1.csv", path.read_bytes(), 3)

    def test_rehashed_execute_inconsistencies(self):
        self.populate([("execute-5.csv", "Five", 5), ("execute-1.csv", "One", 1)])
        self.reject_changes(
            [
                ("execute-5.csv", dict(execute_phase=0), "execute phase"),
                ("execute-1.csv", dict(execute_per_s=0.11), "execute cost"),
                ("execute-1.csv", dict(execute_per_s=0.049), "execute cost"),
                ("execute-1.csv", dict(execute_spend=2.1), "rage spend"),
                ("execute-1.csv", dict(refunded=0.2, wasted=0.2), "rage refund"),
                ("execute-5.csv", dict(wasted=0.2), "rage balance"),
                ("execute-5.csv", dict(execute_dps=110), "predicted damage"),
                (
                    "execute-reference.csv",
                    dict(simc_execute_dps=120),
                    "reference damage",
                ),
                ("execute-reference.csv", dict(simc_execute_per_s=0), "execute rate"),
                ("execute-reference.csv", dict(execute_phase=0), "execute phase"),
                ("execute-reference.csv", dict(heroes=1), "columns"),
                (
                    "execute-reference.csv",
                    dict(dps=495, error_pct=-1),
                    "does not match execute-1",
                ),
            ]
        )

    def test_rehashed_inconsistencies(self):
        self.reject_changes(
            [
                ("base-5.csv", dict(heroes=1), "hero mode"),
                ("base-exact.csv", dict(grid="One"), "grid"),
                ("base-2.csv", dict(generated=10), "rage balance"),
                ("base-1.csv", dict(tc_per_s=1), "tc rate"),
                (
                    "heroes-reference.csv",
                    dict(simc_whirlwind_per_s=1),
                    "whirlwind rate",
                ),
                ("heroes-5.csv", dict(rampage_per_s=0.2), "rage spend"),
                ("base-1.csv", dict(auto_dps=1), "predicted damage"),
                ("base-reference.csv", dict(simc_dps=10), "reference damage"),
                ("heroes-reference.csv", dict(error_pct=500 / 600), "signed error"),
                ("heroes-reference.csv", dict(actor_sha256="wrong"), "actor hash"),
                ("heroes-reference.csv", dict(simc_se="inf"), "non-finite"),
                ("base-reference.csv", dict(n=299), "settings"),
                (
                    "base-reference.csv",
                    dict(dps=395, error_pct=-1.25),
                    "does not match base-1",
                ),
                (
                    "heroes-reference.csv",
                    dict(dps=599, error_pct=-100 / 600),
                    "does not match heroes-5",
                ),
            ]
        )

    def reject_changes(self, changes):
        # Rebuild the digest table so only the internal checks can detect a change.
        for filename, change, reason in changes:
            with self.subTest(change=change):
                rows = self.tables[filename]
                original = rows[0]
                rows[0] = dict(original, **change)
                self.save()
                with self.assertRaisesRegex(ValueError, reason):
                    audit(self.folder)
                rows[0] = original
