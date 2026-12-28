//! Decode active selections only. No item or combat data are needed.
use retail_formulas::{
    fury::{priority::Branch, Fury},
    loadout::from_profile,
};

fn main() {
    for (profile, text) in [
        ("Elkardia", include_str!("../../fury-poc/hero.simc")),
        ("MID1", include_str!("../../fury-poc/inputs/MID1.simc")),
        ("MID2", include_str!("../../fury-poc/inputs/MID2.simc")),
    ] {
        let build = from_profile(72, text).expect("invalid Fury profile");
        let branch = match build
            .active
            .iter()
            .find(|s| s.talent().tree == 4)
            .unwrap()
            .talent()
            .hero
        {
            60 => Branch::Slayer,
            61 => Branch::Thane,
            _ => panic!("invalid Fury selector"),
        };
        let ranks: Vec<_> = build
            .active
            .iter()
            .filter(|s| matches!(s.talent().tree, 1..=3))
            .map(|s| (s.talent().entry, s.rank()))
            .collect();
        let fury = Fury::new(&ranks).unwrap();
        let blocked: std::collections::BTreeSet<_> =
            fury.unsupported_rotation_talents(branch).collect();
        for s in build.active {
            let entry = s.talent().entry;
            let status = match s.talent().tree {
                4 | 6 => "outside",
                _ if blocked.contains(&entry) => "blocked",
                _ => "accepted",
            };
            println!("{profile} {entry} {} {status}", s.rank());
        }
    }
}
