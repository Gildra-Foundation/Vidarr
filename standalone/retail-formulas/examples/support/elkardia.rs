//! Explicit controls for level 81. No item effects or archived combat inputs.
use retail_formulas::{fury::Fury, loadout::from_profile};

const EXCLUDED: [u32; 8] = [
    112281, 119139, 134032, // Recklessness, Reckless Abandon, Anger Management
    137002, 137003, 137004, // Rampaging Berserker
    136451, 136735, // Deep Wounds, Odyn's Fury
];
const COMPACT_ONLY: [u32; 3] = [112301, 136447, 136454]; // Sudden Death, Ragedrinker, Scent of Blood

#[allow(unused_imports)]
pub use retail_formulas::fury::elkardia::{GEAR, LEVEL, MAIN, OFF, RACE, SLOTS};

// from_profile imports only talents. Refuse to pair a different actor,
// weapon order, bonus list or drop level with the static rows above.
pub fn matches_profile(source: &str) -> bool {
    let required = [
        "warrior=Fury81",
        &format!("level={LEVEL}"),
        &format!("race={RACE}"),
        "spec=fury",
        "talents=CgEASWsDSHNyPDXnbxuIhH3ZdDAAAAAAgGDmxMzyyMjZmxYmZmZmZmZ2GGMzYegZmBAACgNwmRjZAxCGWAMgFAYmBYwsZmxMMG",
    ];
    let fields = source
        .lines()
        .map(|s| s.split('#').next().unwrap().trim())
        .filter(|s| !s.is_empty())
        .collect::<Vec<_>>();
    fields.len() == required.len() + SLOTS.len()
        && required.iter().all(|line| fields.contains(line))
        && SLOTS.iter().all(|(line, _)| fields.contains(line))
}

/// Restore selected mechanics from the original profile, including their ranks.
pub fn entries(extended: bool, restore: &[u32]) -> Vec<(u32, u8)> {
    assert!(restore.iter().all(|id| EXCLUDED.contains(id)));
    let source = include_str!("../../../fury-poc/hero.simc");
    assert!(
        matches_profile(source),
        "Elkardia profile changed, verify the static M70 inputs"
    );
    let build = from_profile(72, source).unwrap();
    let mut entries: Vec<_> = build
        .active
        .iter()
        .filter(|s| matches!(s.talent().tree, 1..=3))
        .map(|s| (s.talent().entry, s.rank()))
        .collect();
    assert_eq!(entries.len(), 70);
    for id in EXCLUDED
        .into_iter()
        .filter(|id| !restore.contains(id))
        .chain(COMPACT_ONLY.into_iter().filter(|_| !extended))
    {
        let i = entries
            .iter()
            .position(|&(v, _)| v == id)
            .expect("profile changed");
        entries.remove(i);
    }
    entries
}

pub fn control(entries: &[(u32, u8)], omit: u32) -> Fury {
    let mut selected = entries.to_vec();
    if omit > 0 {
        let i = selected.iter().position(|&(v, _)| v == omit).unwrap();
        selected.remove(i);
    }
    Fury::at_level(&selected, LEVEL).unwrap()
}
