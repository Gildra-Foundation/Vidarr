"""Artificial predictions and reference totals. No simulator is invoked."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_check_rotation_report import pair, write
from test_verify_fury_rotation import report
import verify_fury_rotation as base
import verify_fury_sudden as sudden


def fixture(cost=30):
    r = report()
    s = r["sim"]
    s["targets"][0]["name"] = "execute_target_100"
    player = s["players"][0]
    player["talents"] = sudden.CONTROL.talents
    player["buffs"].append(
        dict(
            name="sudden_death", spell=52437, uptime=25, start_count=27, refresh_count=4
        )
    )
    player["collected_data"]["dps"]["mean"] = 7
    player["collected_data"]["resource_lost"] = {"rage": {"mean": 12 * 80 + cost * 30}}
    for action in player["stats"]:
        if action["name"] == "rampage":
            action["resource_gain"] = {"rage": {"actual": 12 * 80, "count": 12}}
    player["stats"].append(
        dict(
            name="execute",
            id=5308,
            num_executes={"mean": 30},
            compound_amount=1200,
            resource_gain={"rage": {"actual": 30 * cost, "count": 30}},
            children=[
                dict(name="execute_mainhand", id=280849, compound_amount=800),
                dict(name="execute_offhand", id=163558, compound_amount=400),
            ],
        )
    )
    return r


def predicted(grid):
    rows = []
    for p, b in base.CASES:
        row, _ = pair(p, b, False, grid, 5 if grid == "Five" else 1, execute=True)
        row.update(
            execute_phase=0,
            sd_per_s=0.11,
            sd_consumed_per_s=0.1,
            sd_uptime=0.25,
            sd_tries_per_s=0.36,
        )
        rows.append(row)
    return rows


class SuddenDeath(unittest.TestCase):
    def test_isolated_spec_and_health(self):
        for p, b in base.CASES:
            actor = sudden.actor(p, b)
            self.assertIn("/112301:1\n", actor)
            self.assertIn(
                "enemy=execute_target_100\nenemy_fixed_health_percentage=100\n", actor
            )
            self.assertEqual(
                actor.replace("/112301:1\n", "\n")
                .replace("target_100", "target_15")
                .replace("percentage=100", "percentage=15"),
                base.actor(p, b, execute=True),
            )
        with self.assertRaises(ValueError):
            base.actor("low", "slayer", control=sudden.CONTROL)
        with self.assertRaises(ValueError):
            base.actor(
                "low", "slayer", heroes=True, execute=True, control=sudden.CONTROL
            )

    def test_frozen_inputs_and_cost(self):
        with TemporaryDirectory() as work:
            paths = [Path(work) / f"{grid}.csv" for grid in ("Five", "One")]
            for path in paths:
                write(path, predicted(path.stem))
            data = sudden.predictions(paths)
            self.assertEqual(set(data), {"Five", "One"})
            self.assertEqual(data["Five"]["high", "slayer"]["execute_cost"], 20)
            self.assertEqual(data["One"]["low", "thane"]["execute_cost"], 40)
            self.assertEqual(
                data["One"]["low", "thane"]["prediction_sha256"],
                sha256(paths[1].read_bytes()).hexdigest(),
            )
            self.assertEqual(sudden.predictions(paths[:1])["Five"], data["Five"])
            with self.assertRaisesRegex(ValueError, "duplicate grid"):
                sudden.predictions(paths + paths[:1])
            with paths[0].open() as stream, self.assertRaisesRegex(
                ValueError, "Sudden Death"
            ):
                base.predictions(stream)
            for change in (
                dict(heroes=1),
                dict(execute_phase=1),
                dict(branch="other"),
                dict(sd_per_s=0.09),
                dict(sd_consumed_per_s=0.05),
                dict(sd_tries_per_s=0.02),
                dict(sd_uptime="nan"),
                dict(sd_uptime=1.1),
                dict(execute_dps=0),
                dict(execute_spend=0),
                dict(grid="Two"),
            ):
                rows = predicted("One")
                rows[0].update(change)
                write(paths[1], rows)
                with self.subTest(change=change), self.assertRaises(ValueError):
                    sudden.predictions(paths)

    def test_proc_counts_include_refreshes_and_cost_is_independent(self):
        for cost in (0, 20, 30, 40):
            result = sudden.reference(fixture(cost), "low", "slayer", 300, 1200)
            self.assertAlmostEqual(result["simc_execute_cost"], cost)
            self.assertAlmostEqual(result["simc_execute_spend"], cost * 30 / 1200)
            self.assertAlmostEqual(result["simc_spent"], (12 * 80 + cost * 30) / 1200)
            self.assertEqual(result["simc_sd_per_s"], 31 / 1200)
            self.assertEqual(result["simc_sd_consumed_per_s"], 30 / 1200)
            self.assertEqual(result["simc_sd_uptime"], 0.25)
            self.assertNotIn("simc_sd_tries_per_s", result)

    def test_direct_cost_includes_one_warmup(self):
        r = fixture()
        player = r["sim"]["players"][0]
        all_casts = 30 * 300 + 11
        all_spent = 30 * 30 * 300 + 11 * 26
        player["stats"][-1]["resource_gain"]["rage"].update(
            count=all_casts / 301, actual=all_spent / 301
        )
        result = sudden.reference(r, "low", "slayer", 300, 1200)
        self.assertAlmostEqual(result["simc_execute_cost"], 30)
        self.assertAlmostEqual(
            result["simc_execute_cost_with_warmup"], all_spent / all_casts
        )

    def test_mismatched_spell_build_and_rage_rejected(self):
        for edit in (
            lambda p: p.update(talents=base.TALENTS),
            lambda p: p["buffs"][-1].update(spell=1),
            lambda p: p["buffs"][-1].update(start_count=1),
            lambda p: p["stats"][-1]["resource_gain"]["rage"].update(actual=0),
            lambda p: p["collected_data"]["resource_lost"]["rage"].update(mean=959),
        ):
            r = fixture()
            edit(r["sim"]["players"][0])
            with self.assertRaises(ValueError):
                sudden.reference(r, "low", "slayer", 300, 1200)
