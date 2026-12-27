//! Read validated aggregate rows, prior to oils, after item-level resolution.
mod thane_common;
use retail_formulas::fury::thane::{Buffs, Thane};
use std::io::{self, BufRead};

fn main() {
    let profile = std::fs::read_to_string(std::env::args().nth(1).expect("profile")).unwrap();
    let actor = Thane::from_profile(&profile).expect("Unsupported Mountain Thane");
    for row in io::stdin().lock().lines() {
        let line = row.unwrap();
        let mut fields = line.split_whitespace();
        let buffs = match fields.next().unwrap() {
            "bare" => Buffs::default(),
            "raid" => Buffs {
                raid: Buffs::FULL.raid,
                ..Buffs::default()
            },
            "oils" => Buffs {
                oils: [true; 2],
                ..Buffs::default()
            },
            "full" => Buffs::FULL,
            "potion" => Buffs {
                potion: true,
                ..Buffs::FULL
            },
            _ => panic!("Unknown buff mode"),
        };
        let gear = thane_common::equipment(fields);
        let snap = actor
            .prepare(gear, buffs)
            .expect("Invalid static equipment");
        let s = snap.combat;
        let [crit, haste, mastery, vers] = snap.ratings;
        let values = [
            snap.strength_before_floor.floor(),
            snap.armor,
            snap.displayed_ap,
            snap.white_ap,
            s.main_ap,
            s.off_ap,
            crit,
            haste,
            mastery,
            vers,
            s.crit,
            s.haste,
            snap.mastery_bonus,
            s.versatility,
            s.armor_reduction,
        ];
        println!("{}", values.map(|x| x.to_string()).join(" "));
    }
}
