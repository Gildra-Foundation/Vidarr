"""Synthetic, independent controls for Cold Steel and Bloodborne."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import measure_fury_cold as study
from test_fury_blood import sample as hero_sample, write
import verify_fury_cold as verify
import verify_fury_rotation as base


def sample(health, pair, flags, reference=False):
    """Cold Steel also changes non-bleed attacks. M70 need not match Rust."""
    row = hero_sample(health, pair, (0, 0), reference)
    del row["ragedrinker"], row["scent_of_blood"]
    cold, blood = flags
    row.update(cold_steel=cold, bloodborne=blood)
    damage = cold * (10 + 2 * blood)
    row["dps"] += damage + 2 * cold
    prefix = "simc_" if reference else ""
    if reference:
        actor = verify.Control(pair[1], health, flags).actor(pair[0])
        damage += 0.1 * cold
        row["simc_bloodthirst_per_s"] += 0.002 * cold
        row["simc_bloodthirst_dps"] += 1.8 * cold
        row["simc_dps"] += damage + 1.8 * cold
        row["error_pct"] = 100 * (row["dps"] / row["simc_dps"] - 1)
        row["actor_sha256"] = sha256(actor.encode()).hexdigest()
    else:
        row["bt_per_s"] += 0.002 * cold
        row["bt_dps"] += 2 * cold
    row.update(
        {
            prefix + "gushing_dps": damage,
            prefix + "gushing_per_s": 0.02 * cold,
            prefix + "gushing_effective_ticks_per_s": 0.055 * cold,
            prefix + "gushing_uptime": 0.11 * cold,
        }
    )
    return row


class ColdSteelStudy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    @staticmethod
    def rows(health, reference=False):
        return [
            sample(health, pair, flags, reference)
            for pair in base.CASES
            for flags in verify.TALENTS
        ]

    def test_hash_and_actor_change_exactly_two_nodes(self):
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

        def bits(text):
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        for health in verify.PHASES:
            for p, b in base.CASES:
                for flags in verify.TALENTS:
                    control = verify.Control(b, health, flags)
                    actor = control.actor(p)
                    data = bits(base.HERO_TALENTS[b])
                    offsets = (263, 262) if b == "slayer" else (266, 265)
                    for n, key, on in zip(
                        offsets, (112271, 112270), flags, strict=True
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

    def test_both_frozen_forecasts_required_before_native(self):
        write(self.folder / verify.FORECAST[100], self.rows(100))
        write(self.folder / verify.FORECAST[15], self.rows(15)[:-1])
        with patch.object(base, "verify_binary") as binary, patch.object(
            base, "native"
        ) as native, self.assertRaises(ValueError):
            next(verify.compare(self.folder, 100, None))
        native.assert_not_called()
        binary.assert_not_called()

    def test_bloodborne_scope_damage_balance_and_metadata(self):
        path = self.folder / "example.csv"
        for index, key, value, ref in [
            (0, "gushing_uptime", 0.01, False),
            (1, "gushing_per_s", 0.11, False),
            (1, "gushing_effective_ticks_per_s", 0.06, False),
            (1, "gushing_dps", "nan", False),
            (1, "dps", 700, False),
            (1, "bloodborne", 1, False),
            (2, "bt_per_s", 0.102, False),
            (3, "gushing_dps", 13, False),
            (3, "bt_dps", 105, False),
            (3, "seed", 3, True),
            (3, "actor_sha256", "other", True),
            (3, "simc_gushing_uptime", 0.2, True),
            (3, "simc_gushing_dps", 0, True),
        ]:
            with self.subTest(key=key):
                rows = self.rows(15, ref)
                changed = rows[index]
                if not ref and key.endswith("_dps"):
                    changed["dps"] += float(value) - changed[key]
                changed[key] = value
                write(path, rows)
                with self.assertRaises(ValueError):
                    verify.groups(path, 15, ref)

    def test_refined_controls_require_both_resource_and_phase_resolution(self):
        path = self.folder / "cold-2-2-15.csv"
        data = self.rows(15)
        for row in data:
            row.update(grid="Two", weapon_bins=2)
        write(path, data)
        verify.groups(path, 15, refined=True)
        for name, value in (("grid", "Five"), ("weapon_bins", 1)):
            broken = [dict(row) for row in data]
            broken[0][name] = value
            write(path, broken)
            with self.assertRaises(ValueError):
                verify.groups(path, 15, refined=True)
        with self.assertRaises(ValueError):
            verify.groups(path, 15, reference=True, refined=True)

    def test_native_aggregate_uses_partial_ticks_and_conditional_grants(self):
        control = verify.Control("slayer", 100, (1, 1))
        wound = dict(
            name="gushing_wound",
            id=385042,
            school="physical",
            type="damage",
            num_executes=dict(count=2, sum=4),
            num_ticks=dict(mean=6),
            total_tick_time=dict(count=2, mean=11.2),
        )
        bt = dict(
            name="bloodthirst", direct_results={"crit": {"count": dict(count=2, sum=4)}}
        )
        gain = dict(actual=7, overflow=1, count=2)
        player = dict(
            buffs=[dict(name="bloodborne", spell=1265406, uptime=73)],
            stats=[wound, bt],
            gains=[dict(name="cold_steel_hot_blood", rage=gain)],
        )
        data = {"sim": {"players": [player]}}

        def reference():
            observed = dict(
                simc_gushing_wound_dps=20,
                simc_gushing_wound_per_s=0.02,
                simc_bloodthirst_dps=150,
                simc_bloodthirst_per_s=0.1,
            )
            with patch.object(base, "reference", return_value=observed):
                return verify.reference(data, "low", control, 2, 100)

        result = reference()
        self.assertAlmostEqual(result["simc_gushing_effective_ticks_per_s"], 0.056)
        self.assertAlmostEqual(result["simc_gushing_uptime"], 0.112)
        for obj, key, value in [
            (gain, "actual", 6),
            (wound["num_executes"], "sum", 3),
            (wound, "id", 1),
        ]:
            with patch.dict(obj, {key: value}), self.assertRaises(ValueError):
                reference()

    def test_offline_audit_attributes_gains_and_rejects_modified_file(self):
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
        write(self.folder / "measurements.csv", records)
        _, totals = study.audit(self.folder)
        self.assertEqual(len(totals), 32)
        for row in totals:
            cold, blood = row["flags"]
            total = 600 + 100 * (row["health"] == 15)
            self.assertAlmostEqual(row["gushing_error_pp"], -10 * cold / total)
            self.assertAlmostEqual(row["other_error_pp"], 20 * cold / total)
            self.assertAlmostEqual(row["gain_error_pp"], 10 * cold / total)
            self.assertAlmostEqual(
                row["gain_pct"], 100 * cold * (12 + 2 * blood) / total
            )
            self.assertLess(row["simc_lo"], row["simc_dps"])
            self.assertGreater(row["simc_hi"], row["simc_dps"])
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
            study.audit(self.folder)


if __name__ == "__main__":
    unittest.main()
