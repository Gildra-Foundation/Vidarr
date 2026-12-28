//! Decode active selections only. No item or combat data are needed.
use retail_formulas::loadout::from_profile;

fn main() {
    for (profile, text) in [
        ("Elkardia", include_str!("../../fury-poc/hero.simc")),
        ("MID1", include_str!("../../fury-poc/inputs/MID1.simc")),
        ("MID2", include_str!("../../fury-poc/inputs/MID2.simc")),
    ] {
        let build = from_profile(72, text).expect("invalid Fury profile");
        for s in build.active {
            println!("{profile} {} {}", s.talent().entry, s.rank());
        }
    }
}
