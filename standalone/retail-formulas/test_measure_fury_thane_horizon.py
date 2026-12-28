import unittest

import measure_fury_thane_horizon as bench


def cases():
    rows = []
    for name in bench.THUNDER:
        charged = name not in ("base", "clap", "crash")
        full = name in bench.MANUAL_WITH_CRASH
        bleed = name == "crash" or (full and name != "no-rend")
        row = dict.fromkeys(bench.EXTRA, 0)
        row.update(
            variant=name,
            avatar_seconds=50,
            avatar_casts=int(full or name == "manual-only"),
            clap_casts=int(name != "base"),
            blast_casts=int(charged),
            rend_dps=int(bleed),
            dps=100 + int(bleed),
            rampages=15,
            executes=6,
            lightning=10,
        )
        row["clap_dps"] = row["clap_casts"]
        row["blast_dps"] = row["blast_casts"]
        row["rend_applications"] = (row["clap_casts"] + row["blast_casts"]) * bleed
        rows.append(row)
    return rows


class Thunder(unittest.TestCase):
    def test_require_charge_sources_and_a_single_reward_for_rend(self):
        bench.check_thunder(cases())
        for variant, field, value in [
            ("base", "avatar_casts", 1),
            ("snap-only", "blast_casts", 0),
            ("manual-only", "blast_dps", 0),
            ("clap", "blast_dps", 1),
            ("crash", "rend_applications", 2),
            ("flash", "dps", 102),
            ("no-rend", "rend_dps", -1),
            ("no-rend", "rampages", 16),
        ]:
            with self.subTest(variant=variant, field=field):
                rows = cases()
                rows[bench.THUNDER.index(variant)][field] = value
                with self.assertRaises(ValueError):
                    bench.check_thunder(rows)

    def test_new_runs_always_include_the_joint_controls(self):
        jobs = {name for name, _, _ in bench.jobs()}
        old = {name for name, _, _ in bench.jobs(legacy=True)}
        extra = {
            f"{variant}-{mode}"
            for variant in ("snap", "flash", "haste")
            for mode in ("exact-8", "sample-8", "exact-120")
        }
        self.assertEqual(jobs, old | extra | {"thunder"})
        self.assertTrue(old.isdisjoint(extra | {"thunder"}))
