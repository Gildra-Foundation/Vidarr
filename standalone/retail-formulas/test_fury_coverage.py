"""Compatibility of the published Fury inventory with static data and Rust."""

from collections import Counter
import csv
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from fury_coverage import DOCS, ROOT, render, tables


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
        self.assertTrue(
            all(r["apl_priority_evaluated"] == "no" for r in self.commands.values())
        )

    @unittest.skipUnless(
        shutil.which("cargo") and shutil.which("rustc"), "Rust toolchain required"
    )
    def test_compiled_rank_support(self):
        """Check the public API without relying on Rust source formatting."""
        cases = "\n".join(
            f"{r['entry']} {r['rank']} {int(r['two_strikes_accepts'])}"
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
            subprocess.run([probe], input=cases, text=True, check=True)


# Each allowed entry must actually change one of the two predicted damages
# relative to the preceding rank, with any prerequisite effect held fixed.
PROBE = """
use retail_formulas::fury::{Fury, analytical::Failure, equipped::ItemStats};
use std::io::{self, BufRead};
fn main() {
    let gear = ItemStats { armor: 2000., ..Default::default() };
    for line in io::stdin().lock().lines() {
        let v: Vec<u32> = line.unwrap().split_whitespace().map(|x| x.parse().unwrap()).collect();
        let (id, rank) = (v[0], v[1] as u8);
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
