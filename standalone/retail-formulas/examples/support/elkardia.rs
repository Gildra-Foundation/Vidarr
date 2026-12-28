//! Explicit controls for level 81. No item effects or archived combat inputs.
use retail_formulas::{
    fury::{equipped::ItemStats, Fury},
    loadout::from_profile,
    stock::Weapon,
};

const EXCLUDED: [u32; 8] = [
    112281, 119139, 134032, // Recklessness, Reckless Abandon, Anger Management
    137002, 137003, 137004, // Rampaging Berserker
    136451, 136735, // Deep Wounds, Odyn's Fury
];
const COMPACT_ONLY: [u32; 3] = [112301, 136447, 136454]; // Sudden Death, Ragedrinker, Scent of Blood
pub const GEAR: [ItemStats; 1] = [ItemStats {
    strength: 277.,
    armor: 404.,
    bonus_armor: 0.,
    ratings: [327., 208., 236., 31.],
}];
pub const MAIN: Weapon = Weapon {
    min: 54.,
    max: 102.,
    speed: 3.6,
    dps: 21.814189910888672,
};
pub const OFF: Weapon = Weapon {
    min: 52.,
    max: 87.,
    speed: 3.6,
    dps: 19.32564926147461,
};

/// Restore selected mechanics from the original profile, including their ranks.
pub fn entries(extended: bool, restore: &[u32]) -> Vec<(u32, u8)> {
    assert!(restore.iter().all(|id| EXCLUDED.contains(id)));
    let build = from_profile(72, include_str!("../../../fury-poc/hero.simc")).unwrap();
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
    Fury::at_level(&selected, 81).unwrap()
}
