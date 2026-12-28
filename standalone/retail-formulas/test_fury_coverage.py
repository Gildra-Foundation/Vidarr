"""Compatibility of the published Fury inventory with static data and Rust."""

from collections import Counter
import csv
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from fury_coverage import DOCS, ROOT, render, tables
import fury_profile_coverage as profiles


class Inventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = tables()
        cls.talents = cls.tables["fury-coverage.csv"]
        cls.extra = cls.tables["fury-coverage-extra.csv"]
        cls.commands = {r["action"]: r for r in cls.tables["fury-coverage-apl.csv"]}

    def test_published_inventory(self):
        for name, rows in self.tables.items():
            with self.subTest(name=name):
                self.assertEqual((DOCS / name).read_bytes(), render(rows))

    def test_ranks_and_choice_boundaries(self):
        sizes = {
            "Warrior": (40, 44, 49),
            "Fury": (38, 43, 48),
            "Slayer": (14, 17, 17),
            "Mountain Thane": (14, 18, 18),
            "Hero selector": (1, 2, 2),
            "Omnium": (5, 13, 13),
        }
        rows = self.talents + self.extra
        self.assertEqual({r["tree"] for r in rows}, sizes.keys())
        for tree, expected in sizes.items():
            group = [r for r in rows if r["tree"] == tree]
            actual = (
                len({r["node"] for r in group}),
                len({r["entry"] for r in group}),
                len(group),
            )
            self.assertEqual(actual, expected, tree)
        with (ROOT / "talents.tsv").open(encoding="utf-8") as f:
            expected = {
                (int(r["Entry"]), int(r["Rank"])): (
                    r["Name"],
                    int(r["Spell"]),
                    r["Status"],
                    r["Effects"],
                )
                for r in csv.DictReader(f, delimiter="\t")
                if "72" in r["Specs"].split(",")
            }
        self.assertEqual(
            {
                (r["entry"], r["rank"]): (
                    r["name"],
                    r["spell"],
                    r["static_status"],
                    r["static_terms"],
                )
                for r in self.talents
            },
            expected,
        )
        self.assertEqual(
            [(r["entry"], r["rank"]) for r in rows if r["node"] == 110412],
            [(137004, 1), (137003, 1), (137003, 2), (137002, 1)],
        )
        self.assertEqual(
            {r["name"] for r in self.extra if not r["spell"]},
            {"Slayer", "Mountain Thane"},
        )

    def test_ability_and_selection_are_distinct(self):
        self.assertEqual(
            {a for a, r in self.commands.items() if r["two_strikes"]},
            {"bloodthirst", "raging_blow"},
        )
        self.assertEqual(self.commands["execute"]["spell"], 5308)
        self.assertEqual(self.commands["whirlwind"]["spell"], 190411)
        self.assertEqual(self.commands["thunder_blast"]["spell"], 435222)
        by_entry = {r["entry"]: r for r in self.talents}
        self.assertEqual(by_entry[117382]["spell"], 435607)
        self.assertFalse(by_entry[112261]["two_strikes_accepts"])
        self.assertFalse(by_entry[112265]["two_strikes_accepts"])
        self.assertEqual(by_entry[117411]["apl_talent_lines"], "42 43")
        self.assertEqual(by_entry[117400]["apl_talent_lines"], "44 45")
        self.assertEqual(sum(r["two_strikes_accepts"] for r in by_entry.values()), 11)
        self.assertEqual(sum(r["two_strikes_accepts"] for r in self.talents), 19)
        self.assertEqual(
            Counter(r["category"] for r in self.commands.values()),
            dict(warrior=19, racial=6, external=1, item=1, consumable=1, control=4),
        )
        self.assertEqual(sum(r["lines"] for r in self.commands.values()), 121)

    def test_priority_binding_is_distinct_from_rotation_availability(self):
        actions = self.commands
        priority = [r for r in actions.values() if r["apl_priority_evaluated"] == "yes"]
        self.assertEqual(len(priority), 14)
        self.assertEqual(sum(r["priority_lines"] for r in priority), 78)
        self.assertEqual(sum(r["priority_if_lines"] for r in priority), 34)
        for group, count in (
            ("slayer", 11),
            ("thane", 11),
            ("slayer_aoe", 12),
            ("thane_aoe", 12),
        ):
            self.assertEqual(
                sum(group in r["priority_lists"].split() for r in priority), count
            )
        self.assertEqual(
            {
                key: r["rotation_lists"]
                for key, r in actions.items()
                if r["rotation_lists"]
            },
            {
                "recklessness": "slayer thane",
                "avatar": "thane",
                "bloodthirst": "slayer thane",
                "bloodbath": "slayer thane",
                "crushing_blow": "slayer thane",
                "execute": "slayer thane",
                "raging_blow": "slayer thane",
                "rampage": "slayer thane",
                "odyns_fury": "thane",
                "whirlwind": "slayer",
                "thunder_clap": "thane",
                "thunder_blast": "thane",
            },
        )
        self.assertEqual(
            sum(len(r["rotation_action_lines"].split()) for r in priority), 37
        )
        # The Slayer guard on line 52 can now see both buffs.
        self.assertFalse(
            any(r["rotation_inactive_buff_lines"] for r in actions.values())
        )
        self.assertIn("Строка 52 доступна", actions["execute"]["rotation_note"])
        self.assertEqual(
            actions["execute"]["rotation_action_lines"], "52 56 60 61 63 99 103"
        )
        for key in ("recklessness", "avatar"):
            self.assertEqual(actions[key]["apl_priority_evaluated"], "yes")
            self.assertFalse(actions[key]["rotation_reward"])
        self.assertEqual(actions["auto_attack"]["apl_priority_evaluated"], "no")
        self.assertEqual(actions["auto_attack"]["rotation_reward"], "weapon_dps")
        self.assertIn("задержку второй руки", actions["auto_attack"]["rotation_note"])
        charge = actions["charge"]
        self.assertEqual(charge["apl_sources"], "default@29")
        self.assertFalse(charge["rotation_lists"])
        self.assertFalse(charge["rotation_reward"])
        for token in ("стартов", "Thane", "до Recklessness", "20 ярости", "126664"):
            self.assertIn(token, charge["rotation_note"])

    def test_finite_pull_scope_does_not_change_the_stationary_two_strike_control(self):
        rows = {r["entry"]: r for r in self.talents}
        self.assertIn("без первого", rows[112268]["two_strikes_scope"])
        self.assertIn("Bloodbath", rows[112268]["rotation_scope"])
        self.assertIn("35% включительно", rows[112279]["rotation_scope"])
        self.assertIn("RPPM", rows[112301]["rotation_scope"])
        for entry in (112268, 112279):
            self.assertIn("конечном интервале Thane", rows[entry]["dps_evidence"])

    def test_odyn_requires_background_avatar_and_only_enables_thane_line_101(self):
        by_entry = {r["entry"]: r for r in self.talents}
        talent = by_entry[136735]
        action = self.commands["odyns_fury"]
        self.assertEqual((talent["spell"], action["spell"]), (385059, 385059))
        self.assertEqual(talent["rotation_admission"], "thane")
        self.assertEqual(action["rotation_lists"], "thane")
        self.assertEqual(action["rotation_action_lines"], "101")
        self.assertIn("slayer", action["priority_lists"].split())
        self.assertIn("136735", by_entry[117402]["rotation_scope"])
        self.assertIn("Odyn’s Fury", by_entry[112270]["rotation_scope"])
        for token in (
            "117400",
            "117402",
            "112285",
            "112205",
            "117382",
            "45 с",
            "385060",
            "112301",
        ):
            self.assertIn(token, talent["rotation_scope"])
        for row in (talent, action):
            self.assertEqual(row["rotation_reward"], "odyn_dps odyn_dot_dps")
        self.assertIn("Rust", talent["dps_evidence"])
        self.assertIn("только для списка Thane", talent["dps_evidence"])
        self.assertNotIn("SimC", talent["dps_evidence"])

    def test_instant_cooldowns_only_modify_existing_sources(self):
        by_entry = {r["entry"]: r for r in self.talents}
        for entry, spell, action, branches, lines in (
            (112281, 1719, "recklessness", "slayer thane", "47 85"),
            (112285, 107574, "avatar", "thane", "86"),
        ):
            row, command = by_entry[entry], self.commands[action]
            self.assertEqual((row["spell"], command["spell"]), (spell, spell))
            self.assertFalse(row["two_strikes_accepts"])
            self.assertEqual(row["rotation_admission"], branches)
            self.assertEqual(command["rotation_lists"], branches)
            self.assertEqual(command["rotation_action_lines"], lines)
            self.assertFalse(row["rotation_reward"])
            for restricted in (117411, 112301, 134032):
                self.assertIn(str(restricted), row["rotation_scope"])
        for entry in (112281, 112301, 119139, 134032):
            scope = by_entry[entry]["rotation_scope"]
            for talent in (117400, 117402, 112285, 112205, 117382):
                self.assertIn(str(talent), scope)

    def test_anger_management_requires_recklessness_on_both_branches(self):
        passive = next(r for r in self.talents if r["entry"] == 134032)
        self.assertEqual(passive["spell"], 152278)
        self.assertEqual(passive["rotation_admission"], "slayer thane")
        self.assertFalse(passive["rotation_reward"])
        for token in (
            "112281",
            "117411",
            "anger_reduction_per_s",
            "anger_excess_per_s",
        ):
            self.assertIn(token, passive["rotation_scope"])
        self.assertIn("SimC", passive["dps_evidence"])

    def test_reckless_abandon_replacements_have_separate_rewards(self):
        passive = next(r for r in self.talents if r["entry"] == 119139)
        self.assertEqual(passive["spell"], 396749)
        self.assertEqual(passive["rotation_admission"], "slayer thane")
        self.assertFalse(passive["rotation_reward"])
        for field in (
            "112281",
            "117411",
            "112301",
            "activation_rage_per_s",
            "activation_waste_per_s",
        ):
            self.assertIn(field, passive["rotation_scope"])
        for action, spell, lines, rewards in (
            ("bloodbath", 335096, "57 88 91", "bloodbath_dps bloodbath_dot_dps"),
            ("crushing_blow", 335097, "54 90 94", "crushing_blow_dps"),
        ):
            row = self.commands[action]
            self.assertEqual(row["spell"], spell)
            self.assertEqual(row["rotation_action_lines"], lines)
            self.assertEqual(row["rotation_reward"], rewards)
            for token in ("112281", "119139", f"{action}_per_s"):
                self.assertIn(token, row["rotation_note"])
        for token in ("113344", "bloodbath_ticks_per_s"):
            self.assertIn(token, self.commands["bloodbath"]["rotation_note"])

    def test_thunder_blast_charges_replacements_and_lightning(self):
        by_entry = {r["entry"]: r for r in self.talents}
        talent = by_entry[117382]
        attack = self.commands["thunder_blast"]
        self.assertEqual(talent["rotation_admission"], "thane")
        self.assertEqual(talent["rotation_reward"], "blast_dps")
        self.assertEqual(attack["rotation_reward"], "blast_dps")
        self.assertEqual(attack["rotation_action_lines"], "89 93 96")
        self.assertEqual(
            self.commands["thunder_clap"]["rotation_action_lines"], "102 104"
        )
        for token in (
            "112205",
            "117400",
            "112301",
            "435615",
            "blast_uptime",
            "blast_granted_per_s",
            "blast_wasted_per_s",
            "blast_expired_per_s",
        ):
            self.assertIn(token, talent["rotation_scope"])
        for token in (
            "435615",
            "blast_per_s",
            "blast_lightning_per_s",
            "lightning_dps",
        ):
            self.assertIn(token, attack["rotation_note"])
        for entry, spell, other in ((117394, 437079, 118833), (118833, 456270, 117394)):
            row = by_entry[entry]
            self.assertEqual(
                (row["node"], row["kind"], row["spell"]), (94797, "choice", spell)
            )
            self.assertEqual(row["rotation_admission"], "thane")
            self.assertFalse(row["rotation_reward"])
            self.assertIn("117382", row["rotation_scope"])
            self.assertIn(str(other), row["rotation_scope"])
        self.assertIn("112281", by_entry[118833]["rotation_scope"])
        self.assertIn("lightning_dps", by_entry[117394]["rotation_scope"])
        surge = by_entry[136070]
        self.assertEqual(
            (surge["spell"], surge["rotation_admission"]), (275336, "thane")
        )
        self.assertFalse(surge["rotation_reward"])
        for token in ("112285", "112205", "117400", "thunder_wait_rounding"):
            self.assertIn(token, surge["rotation_scope"])
        capacitance = by_entry[136068]
        self.assertEqual(
            (capacitance["spell"], capacitance["rotation_admission"]),
            (1270724, "thane"),
        )
        self.assertFalse(capacitance["rotation_reward"])
        for token in (
            "112285",
            "112205",
            "117382",
            "117400",
            "136070",
            "avatar_extensions_per_s",
        ):
            self.assertIn(token, capacitance["rotation_scope"])
        storm = by_entry[117402]
        self.assertEqual(
            (storm["spell"], storm["rotation_admission"]), (437134, "thane")
        )
        self.assertFalse(storm["rotation_reward"])
        for token in (
            "112285",
            "112205",
            "117382",
            "117400",
            "112281",
            "112301",
            "119139",
            "134032",
            "110412",
            "136451",
            "136070",
            "136068",
            "117404",
            "avatar_procs_per_s",
            "storm_procs_per_s",
        ):
            self.assertIn(token, storm["rotation_scope"])
        for row in (storm, capacitance, surge):
            self.assertIn("без ручного Avatar", row["rotation_scope"])
        for row in (capacitance, surge):
            self.assertIn("117402", row["rotation_scope"])
            self.assertIn("не влияет на DPS", row["rotation_scope"])
        power = by_entry[117404]
        self.assertEqual(
            (power["spell"], power["rotation_admission"]), (437118, "thane")
        )
        self.assertFalse(power["rotation_reward"])
        for token in ("117400", "113344", "power_procs_per_s", "power_consumed_per_s"):
            self.assertIn(token, power["rotation_scope"])
        for name in ("bloodthirst", "bloodbath"):
            self.assertIn("117404", self.commands[name]["rotation_note"])
        self.assertIn("SimC", power["dps_evidence"])

    def test_thane_damage_and_neutral_passives_have_explicit_limits(self):
        by_entry = {r["entry"]: r for r in self.talents}
        neutral = {117397, 117414, 118835, 117395, 118836}
        for entry in neutral | {117405, 136069}:
            row = by_entry[entry]
            self.assertEqual(row["rotation_admission"], "thane")
            self.assertIn("117400", row["rotation_scope"])
            self.assertFalse(row["rotation_reward"])
            self.assertIn("Rust", row["dps_evidence"])
            self.assertEqual("нейтрален" in row["dps_evidence"], entry in neutral)
            self.assertEqual("NYI" in row["rotation_scope"], entry in {118835, 117395})
        for node, a, b in (
            (94797, 117394, 118833),
            (94798, 117395, 118836),
            (94817, 117414, 118835),
        ):
            for entry, other in ((a, b), (b, a)):
                row = by_entry[entry]
                self.assertEqual((row["node"], row["kind"]), (node, "choice"))
                self.assertIn(str(other), row["rotation_scope"])
        self.assertIn("113344", by_entry[117405]["rotation_scope"])
        self.assertIn("lightning_dps", by_entry[136069]["rotation_scope"])
        for action in ("bloodthirst", "bloodbath", "rampage"):
            self.assertIn("117405", self.commands[action]["rotation_note"])
        self.assertIn("117414", self.commands["storm_bolt"]["rotation_note"])
        self.assertNotIn("thane", self.commands["storm_bolt"]["priority_lists"])

    def test_110412_requires_recklessness_and_background_avatar_on_thane(self):
        rows = [t for t in self.talents if t["node"] == 110412]
        self.assertEqual(
            sorted((t["entry"], t["rank"]) for t in rows),
            [(137002, 1), (137003, 1), (137003, 2), (137004, 1)],
        )
        for row in rows:
            self.assertEqual(row["rotation_admission"], "slayer thane")
            self.assertFalse(row["rotation_reward"])
            self.assertIn("только для списка Slayer", row["dps_evidence"])
            for token in (
                "112281",
                "117411",
                "134032",
                "110412",
                "117400",
                "117402",
                "112285",
                "112205",
                "117382",
            ):
                self.assertIn(token, row["rotation_scope"])

    def test_deep_wounds_changes_thane_execute_and_keeps_a_separate_reward(self):
        row = next(r for r in self.talents if r["entry"] == 136451)
        self.assertEqual(row["spell"], 1261060)
        self.assertEqual(row["rotation_admission"], "slayer thane")
        self.assertEqual(row["rotation_reward"], "wounds_dps")
        for token in (
            "262115",
            "112281",
            "112285",
            "117385",
            "99",
            "фоновой Avatar of the Storm (117402)",
            "Sudden Death (112301)",
            "без Thunder Clap (112205) и Thunder Blast (117382)",
            "Матрица исключает Recklessness (112281)",
            "Гибрид с фоновой Avatar допускает Recklessness и Reckless Abandon (119139)",
        ):
            self.assertIn(token, row["rotation_scope"])
        self.assertIn("136451", self.commands["execute"]["rotation_note"])
        self.assertEqual(self.commands["execute"]["rotation_reward"], "execute_dps")

    def test_stationary_admission_does_not_count_inactive_actions_as_damage(self):
        admitted = {r["entry"]: r for r in self.talents if r["rotation_admission"]}
        neutral = {i for i, r in admitted.items() if "нейтрален" in r["dps_evidence"]}
        inactive = {i for i, r in admitted.items() if "недоступно" in r["dps_evidence"]}
        self.assertEqual(len(neutral), 32)
        self.assertEqual(
            inactive,
            {
                112183,
                112198,
                112208,
                112214,
                112215,
                112242,
                112247,
                114644,
                118850,
                136625,
            },
        )
        for i in neutral | inactive:
            self.assertFalse(admitted[i]["rotation_reward"])
        for i in (112198, 118850):
            self.assertIn("112284", admitted[i]["rotation_scope"])
        for i in (117392, 123408, 117410, 117398):
            self.assertEqual(admitted[i]["rotation_admission"], "slayer")
            self.assertIn("117411", admitted[i]["rotation_scope"])
        for i in (112209, 134226, 136447, 136454, 112271):
            self.assertIn("SimC", admitted[i]["dps_evidence"])
        self.assertIn("35%", admitted[136448]["rotation_scope"])
        self.assertIn("50%", admitted[137487]["rotation_scope"])

    def test_direct_and_conditional_rewards(self):
        admitted = [r for r in self.talents if r["rotation_admission"]]
        self.assertEqual(len(admitted), 116)
        self.assertEqual(len({r["entry"] for r in admitted}), 107)
        for branch, ranks, entries in [("slayer", 95, 86), ("thane", 108, 99)]:
            selected = [
                r["entry"]
                for r in admitted
                if branch in r["rotation_admission"].split()
            ]
            self.assertEqual(
                (len(selected), len(set(selected))), (ranks, entries), branch
            )
        self.assertTrue(all(r["rotation_scope"] for r in admitted))
        self.assertFalse(any(r["rotation_admission"] for r in self.extra))
        by_entry = {r["entry"]: r for r in self.talents}
        # Live 18428cd trait_data.inc and sc_warrior.cpp:2427–2434.
        # These effects change availability or damage of an existing
        # action and never add another damage source.
        for entry, spell, branch in (
            (112301, 29725, "slayer thane"),
            (117381, 444771, "slayer"),
            (117385, 444769, "slayer"),
            (136075, 1270718, "slayer"),
        ):
            row = by_entry[entry]
            self.assertEqual((row["spell"], row["rotation_admission"]), (spell, branch))
            self.assertFalse(row["rotation_reward"])
            if branch == "slayer":
                self.assertIn("117411", row["rotation_scope"])
        self.assertIn("112301", by_entry[117385]["rotation_scope"])
        for missing in (112284, 117406):  # Bladestorm and Reap the Storm
            self.assertFalse(by_entry[missing]["rotation_admission"])
        self.assertEqual(by_entry[112271]["rotation_reward"], "gushing_dps")
        for token in ("385042", "112281", "112285", "117385"):
            self.assertIn(token, by_entry[112271]["rotation_scope"])
        self.assertEqual(by_entry[137472]["rotation_reward"], "rend_dps")
        self.assertEqual(by_entry[117411]["rotation_reward"], "slayer_dps")
        self.assertEqual(by_entry[117400]["rotation_reward"], "lightning_dps")
        self.assertEqual(by_entry[117389]["rotation_admission"], "thane")
        self.assertFalse(by_entry[117389]["rotation_reward"])
        self.assertTrue(by_entry[112224]["two_strikes_accepts"])
        self.assertFalse(by_entry[112224]["rotation_admission"])
        fields = {
            field
            for row in [*admitted, *self.commands.values()]
            for field in row["rotation_reward"].split()
        }
        self.assertEqual(
            fields,
            {
                "weapon_dps",
                "execute_dps",
                "wounds_dps",
                "rend_dps",
                "gushing_dps",
                "bloodthirst_dps",
                "bloodbath_dps",
                "bloodbath_dot_dps",
                "crushing_blow_dps",
                "raging_blow_dps",
                "rampage_dps",
                "odyn_dps",
                "odyn_dot_dps",
                "whirlwind_dps",
                "clap_dps",
                "blast_dps",
                "lightning_dps",
                "slayer_dps",
            },
        )

    @unittest.skipUnless(
        shutil.which("cargo") and shutil.which("rustc"), "Rust toolchain required"
    )
    def test_compiled_rank_support(self):
        """Check the public API without relying on Rust source formatting."""
        cases = "\n".join(
            f"{r['entry']} {r['rank']} {int(r['two_strikes_accepts'])} "
            f"{int('slayer' in r['rotation_admission'])} {int('thane' in r['rotation_admission'])}"
            for r in self.talents + self.extra
        )
        with TemporaryDirectory() as directory:
            probe = Path(directory) / "probe"
            library = Path(directory) / "debug/libretail_formulas.rlib"
            subprocess.run(
                [
                    "cargo",
                    "build",
                    "--quiet",
                    "--lib",
                    "--locked",
                    "--offline",
                    "--target-dir",
                    directory,
                ],
                cwd=ROOT,
                check=True,
            )
            subprocess.run(
                [
                    "rustc",
                    "--edition=2021",
                    "--extern",
                    f"retail_formulas={library}",
                    "-",
                    "-o",
                    probe,
                ],
                cwd=ROOT,
                input=PROBE,
                text=True,
                check=True,
            )
            subprocess.run([probe], cwd=ROOT, input=cases, text=True, check=True)
            # Exercise the same native decoder as the three real inputs,
            # including the selector and MID2's five separate Omnium runes.
            subprocess.run(
                [
                    "rustc",
                    "--edition=2021",
                    "--extern",
                    f"retail_formulas={library}",
                    "examples/fury_profile_talents.rs",
                    "-o",
                    probe,
                ],
                cwd=ROOT,
                check=True,
            )
            active = subprocess.check_output([probe], text=True)
            records = profiles.inventory(self.tables, active)
            self.assertEqual(profiles.PATH.read_bytes(), render(records))
            counts = Counter((r["profile"], r["individual_admission"]) for r in records)
            self.assertEqual(
                counts,
                {
                    ("Elkardia", "admitted"): 70,
                    ("MID1", "admitted"): 62,
                    ("MID1", "missing"): 13,
                    ("MID2", "admitted"): 62,
                    ("MID2", "missing"): 13,
                    ("MID2", "outside"): 5,
                },
            )
            accepted = {
                r["entry"]
                for r in records
                if r["profile"] == "Elkardia" and r["selected_guard"] == "accepted"
            }
            self.assertEqual(len(accepted), 69)
            self.assertIn(136735, accepted)
            mid = {
                112271,
                112281,
                137472,
                136451,
                137002,
                137003,
                137004,
                112198,
                118850,
                134032,
            }
            for p, expected in [
                ("Elkardia", {136451}),
                ("MID1", mid),
                ("MID2", mid),
            ]:
                self.assertEqual(
                    {
                        r["entry"]
                        for r in records
                        if r["profile"] == p
                        and r["individual_admission"] == "admitted"
                        and r["selected_guard"] == "blocked"
                    },
                    expected,
                )
            for invalid in (
                "MID1 134032 17 blocked",
                "Elkardia 117411 1 accepted",
                "MID1 112261 1 accepted",
                "Elkardia 112224 1 accepted",
                "Elkardia 112224 1 outside",
            ):
                with self.assertRaises(ValueError):
                    profiles.inventory(self.tables, active + invalid + "\n")


# Each allowed entry must actually change one of the two predicted damages
# relative to the preceding rank, with any prerequisite effect held fixed.
PROBE = """
use retail_formulas::{armor::Armor, stock::Weapon, Error};
use retail_formulas::fury::{Fury, analytical::Failure, equipped::ItemStats,
                           priority::{Branch, Priority}, rotation::{Grid, RotationRates}};
use std::io::{self, BufRead};
fn main() {
    let _blast_columns = |r: &RotationRates| [
        r.blast_per_second, r.blast_dps, r.blast_uptime,
        r.blast_granted_per_second, r.blast_wasted_per_second,
        r.blast_expired_per_second, r.blast_lightning_per_second,
    ];
    let _odyn_columns = |r: &RotationRates| [
        r.odyn_per_second, r.odyn_dps, r.odyn_dot_dps,
        r.odyn_ticks_per_second, r.odyn_rage_per_second,
    ];
    for (a, b) in [(117394, 118833), (117395, 118836), (117414, 118835)] {
        for pair in [[a, b], [b, a]] {
            assert!(matches!(Fury::new(&pair.map(|id| (id, 1))), Err(Error::Choice)));
        }
    }
    for branch in [Branch::Slayer, Branch::Thane] {
        Priority::prepare(branch).unwrap(); // compiles both single and multi-target lists
    }
    // Both supported Storm configurations pass the talent guard. The
    // individual prerequisite probes below still cover partial manual builds.
    for entries in [
        &[117400, 117402][..],
        &[117400, 117402, 136735],
        &[117400, 117402, 136735, 112270],
        &[117400, 117402, 136068, 136070, 117404],
        &[117400, 117402, 117404, 136451, 112301],
        &[117400, 117402, 112281],
        &[117400, 117402, 112281, 112301],
        &[117400, 117402, 112281, 119139],
        &[117400, 117402, 112281, 112301, 119139, 117404],
        &[117400, 117402, 112281, 134032],
        &[117400, 117402, 112281, 112301, 119139, 117404, 134032],
        &[117400, 117402, 136068, 136070, 117404, 112285, 112205, 117382],
    ] {
        let selected: Vec<_> = entries.iter().map(|&id| (id, 1)).collect();
        let fury = Fury::new(&selected).unwrap();
        assert_eq!(fury.unsupported_rotation_talents(Branch::Thane).next(), None, "{entries:?}");
    }
    // The profile CSV records matrix admission. Its Deep Wounds restriction
    // must not obscure the new Recklessness and Sudden Death combination.
    for entries in [
        &[117400, 117402, 117404, 136451, 112301, 112281][..],
        &[117400, 117402, 117404, 136451, 112301, 112281, 119139],
        &[117400, 117402, 117404, 136451, 112301, 112281, 119139, 134032],
        &[117400, 117402, 117404, 136451, 112301, 112281, 119139, 134032, 136735],
        &[117400, 117402, 117404, 136451, 112285, 112205, 117382],
    ] {
        let selected: Vec<_> = entries.iter().map(|&id| (id, 1)).collect();
        let fury = Fury::new(&selected).unwrap();
        assert_eq!(fury.unsupported_rotation_talents(Branch::Thane).collect::<Vec<_>>(),
                   [136451], "{entries:?}");
    }
    let weapon = Weapon { min: 300., max: 420., speed: 3.6, dps: 100. };
    let gear = ItemStats { armor: 2000., ..Default::default() };
    // The hybrid path can carry Deep Wounds across Recklessness boundaries
    // with background Avatar. A manual Avatar does not get this exemption.
    let mut talents = [112261, 112265, 112277, 117400, 117402, 117404,
                       136451, 112301, 112281, 119139].map(|id| (id, 1)).to_vec();
    let prepare = |selected: &[(u32, u8)]| Fury::new(selected).unwrap()
        .prepare_hybrid_storm("pandaren", &[gear], true, [&weapon, &weapon], Armor::RAID_90.into(), Grid::Five);
    prepare(&talents).unwrap();
    // Check the whole decoded level-81 build through both admission paths.
    // No item or combat results are required to prepare the hybrid model.
    let text = std::fs::read_to_string("../fury-poc/hero.simc").unwrap();
    let decoded = retail_formulas::loadout::from_profile(72, &text).unwrap();
    let selected: Vec<_> = decoded.active.iter()
        .filter(|s| matches!(s.talent().tree, 1..=3))
        .map(|s| (s.talent().entry, s.rank())).collect();
    assert_eq!(selected.len(), 70);
    assert!(selected.contains(&(136735, 1)));
    let full = Fury::at_level(&selected, 81).unwrap();
    assert_eq!(full.unsupported_rotation_talents(Branch::Thane).collect::<Vec<_>>(), [136451]);
    full.prepare_hybrid_storm("blood_elf", &[gear], true, [&weapon; 2], Armor::RAID_81.into(), Grid::Five).unwrap();
    // Check each valid prefix alongside Anger Management and both bleeds.
    // Only the matrix guard should reject carrying Deep Wounds here.
    let mut ranked = talents.clone();
    ranked.push((134032, 1));
    for (entry, rank) in [(137004, 1), (137003, 1), (137003, 2), (137002, 1)] {
        if rank == 2 {
            assert_eq!(ranked.pop(), Some((entry, 1)));
        }
        ranked.push((entry, rank));
        let build = Fury::new(&ranked).unwrap();
        assert_eq!(build.unsupported_rotation_talents(Branch::Thane).collect::<Vec<_>>(), [136451]);
        prepare(&ranked).unwrap();
    }
    talents.extend([(112285, 1), (112205, 1), (117382, 1)]);
    assert!(matches!(prepare(&talents), Err(Failure::UnsupportedTalent(_))));
    for line in io::stdin().lock().lines() {
        let v: Vec<u32> = line.unwrap().split_whitespace().map(|x| x.parse().unwrap()).collect();
        let (id, rank) = (v[0], v[1] as u8);
        // Each probe omits at least two of the three mandatory actions.
        // Entries passing the input guard must reach the missing-action
        // error. The probe never solves a full rotation or claims rank DPS.
        for (i, branch) in [Branch::Slayer, Branch::Thane].into_iter().enumerate() {
            let check = |selected: &[(u32, u8)]| Fury::new(selected).unwrap()
                .rotation(branch, "pandaren", &[gear], true, [&weapon, &weapon], Armor::RAID_90, Grid::Five)
                .unwrap_err();
            let prerequisites: &[u32] = match (branch, id) {
                (_, 119139) => &[112281],
                (_, 114644) => &[112182],
                (Branch::Slayer, 134032 | 137004) => &[112281],
                (Branch::Thane, 134032 | 137004) => &[112281, 117400, 117402],
                (Branch::Thane, 136735) => &[117400, 117402],
                (Branch::Thane, 137003) => &[112281, 117400, 117402, 137004],
                (Branch::Thane, 137002) => &[112281, 117400, 117402, 137004, 137003],
                (Branch::Slayer, 137003) => &[112281, 137004],
                (Branch::Slayer, 137002) => &[112281, 137004, 137003],
                (Branch::Slayer, 117381 | 136075 | 117398 | 117392 | 123408 | 117410) => &[117411],
                (Branch::Slayer, 117385) => &[117411, 112301],
                (Branch::Thane, 117389 | 117413 | 118834 | 117404 | 117405 | 136069
                    | 117397 | 117414 | 118835 | 117395 | 118836) => &[117400],
                (Branch::Thane, 136068 | 117402) => &[117400, 112205, 112285, 117382],
                (Branch::Thane, 136070) => &[117400, 112205, 112285],
                (Branch::Thane, 117382) => &[117400, 112205],
                (Branch::Thane, 117394) => &[117382, 117400, 112205],
                (Branch::Thane, 118833) => &[117382, 117400, 112205, 112281],
                _ => &[],
            };
            let mut selected = vec![(id, rank)];
            selected.extend(prerequisites.iter().map(|&entry| (entry, if entry == 137003 {2} else {1})));
            if id == 137002 {
                let mut short = selected.clone();
                short.iter_mut().find(|t| t.0 == 137003).unwrap().1 = 1;
                assert_eq!(check(&short), Failure::UnsupportedTalent(id));
            }
            // Omit each prerequisite separately, keeping all others.
            for (j, required) in prerequisites.iter().enumerate() {
                let omitted = selected.remove(j + 1);
                // Without Lightning Strikes, the guard rejects Avatar of the
                // Storm before checking the talents that depend on its mode.
                if branch == Branch::Thane && matches!(id, 134032 | 136735 | 137002..=137004) && *required == 117400 {
                    let fury = Fury::new(&selected).unwrap();
                    assert!(fury.unsupported_rotation_talents(branch).any(|x| x == id));
                    assert_eq!(check(&selected), Failure::UnsupportedTalent(117402));
                } else {
                    assert_eq!(check(&selected), Failure::UnsupportedTalent(id),
                               "{branch:?} {id}/{rank} without {required}");
                }
                selected.insert(j + 1, omitted);
            }
            let expected = if v[3+i] == 1 { Failure::Formula(Error::Entry) }
                           else { Failure::UnsupportedTalent(id) };
            assert_eq!(check(&selected), expected, "{branch:?} {id}/{rank}");
            if branch == Branch::Thane && matches!(id, 136735 | 137002..=137004) {
                let mut manual = selected.clone();
                manual.extend([(112285, 1), (112205, 1), (117382, 1)]);
                assert_eq!(check(&manual), Failure::UnsupportedTalent(id));
            }
            if branch == Branch::Thane && matches!(id, 117382 | 117394 | 118833) {
                selected.push((112301, 1));
                let with_sd = if id == 118833 { Failure::UnsupportedTalent(112281) }
                              else { Failure::Formula(Error::Entry) };
                assert_eq!(check(&selected), with_sd, "{id} with Sudden Death");
            }
            if id == 119139 {
                for other in [112301, 117411] {
                    let combined = if branch == Branch::Slayer && other == 112301 {
                        Failure::Formula(Error::Entry)
                    } else { Failure::UnsupportedTalent(112281) };
                    assert_eq!(check(&[(112281, 1), (119139, 1), (other, 1)]),
                               combined, "{branch:?} with {other}");
                }
                if branch == Branch::Thane {
                    assert_eq!(check(&[(119139, 1), (112285, 1)]), Failure::UnsupportedTalent(id));
                    assert_eq!(check(&[(119139, 1), (112281, 1), (112285, 1)]), expected);
                }
            }
            if matches!(id, 112281 | 112285) && v[3+i] == 1 {
                for other in [112301, 117411] {
                    if branch == Branch::Thane && other == 117411 {
                        continue; // Slayer's Dominance is already excluded on Thane.
                    }
                    let combined = if branch == Branch::Slayer && id == 112281 && other == 112301 {
                        Failure::Formula(Error::Entry)
                    } else { Failure::UnsupportedTalent(id) };
                    assert_eq!(check(&[(id, rank), (other, 1)]), combined,
                               "{branch:?} {id}/{rank} with {other}");
                }
                if id == 112285 {
                    // Both instant buffs may be selected together on Thane.
                    assert_eq!(check(&[(112281, 1), (112285, 1)]), expected);
                }
            }
        }
        let rates = |r| {
            let mut talents = match id {
                112235 => vec![(112233, 1)], // Armor -> Strength
                112255 => vec![(112259, 1)], // RB refunds
                _ => vec![],
            };
            if r > 0 { talents.push((id, r)); }
            Fury::new(&talents).unwrap().two_strikes("pandaren", &[gear], true, [100., 90.])
        };
        if v[2] == 0 {
            assert_eq!(rates(rank), Err(Failure::UnsupportedTalent(id)), "{id}/{rank}");
        } else {
            let a = rates(rank - 1).unwrap();
            let b = rates(rank).unwrap();
            assert!(a.bloodthirst_dps != b.bloodthirst_dps || a.raging_blow_dps != b.raging_blow_dps,
                    "No effect observed for {id}/{rank}");
        }
    }
}
"""
