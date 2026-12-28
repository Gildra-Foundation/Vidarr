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

// M70 18428cd static item_data allocations, in hero.simc slot order.
// Bonus 13638 uses level 102. Curve 92772 maps drop levels 80/81 to
// 120/133, with another six levels for 13613. For each slot round the
// rand_prop_points budget times allocation / 10000 after applying the
// sc_scale_data rating multiplier. Armor uses item_armor by subclass,
// location and quality. The eight required armor slots are all plate.
// Columns: strength, armor, crit, haste, mastery, versatility.
#[rustfmt::skip]
pub(crate) const SLOTS: [(&str, [u16; 6]); 16] = [
    ("head=oathsworn_helm,id=154029,bonus_id=13638", [22, 50, 21, 23, 0, 0]),
    ("neck=eversong_chain,id=248049,bonus_id=6652/13573/13668,drop_level=81", [0, 0, 56, 0, 53, 0]),
    ("shoulders=oathsworn_pauldrons,id=154031,bonus_id=13638", [16, 46, 17, 16, 0, 0]),
    ("chest=oathsworn_breastplate,id=154026,bonus_id=13638", [22, 66, 23, 21, 0, 0]),
    ("waist=girdle_of_herbicide,id=248038,bonus_id=6652/13573/13613/13615,drop_level=81", [23, 46, 23, 0, 21, 0]),
    ("legs=oathsworn_legplates,id=154030,bonus_id=13638", [22, 58, 0, 21, 23, 0]),
    ("feet=lightstalkers_greaves,id=248018,bonus_id=6652/13573,drop_level=80", [19, 46, 22, 0, 17, 0]),
    ("wrists=reluctant_diplomats_bracers,id=248043,bonus_id=6652/13573,drop_level=80", [14, 37, 16, 0, 0, 13]),
    ("hands=lynxslayers_reinforced_gauntlets,id=248024,bonus_id=6652/13573,drop_level=80", [19, 41, 0, 0, 20, 18]),
    ("finger1=entropic_void_crystal,id=251241,bonus_id=6652/13573/13668,drop_level=80", [0, 0, 46, 48, 0, 0]),
    ("finger2=ring_of_overgrowth,id=248048,bonus_id=6652/13573/13613/13615/13668,drop_level=81", [0, 0, 66, 49, 0, 0]),
    ("trinket1=umbrics_channeling_focus,id=251883,bonus_id=6652/13573,drop_level=81", [28, 0, 0, 0, 0, 0]),
    ("trinket2=oathsworn_stone_of_battle,id=154117,bonus_id=13638", [21, 0, 0, 0, 31, 0]),
    ("back=corrupted_twilight_cowl,id=248051,bonus_id=6652/13573,drop_level=81", [16, 14, 14, 0, 17, 0]),
    ("main_hand=traitor_captains_executioner,id=248074,bonus_id=6652/13573,drop_level=81", [29, 0, 0, 30, 26, 0]),
    ("off_hand=recovered_sanctum_greatsword,id=251255,bonus_id=6652/13573,drop_level=80", [26, 0, 23, 0, 28, 0]),
];
pub const RACE: &str = "blood_elf";
const LEVEL: u8 = 81;

// Aggregate the checked fixture once at compile time. No weapon DPS,
// procs or set effects enter these totals.
pub const GEAR: [ItemStats; 1] = {
    let mut totals = [0.; 6];
    let mut i = 0;
    while i < SLOTS.len() {
        let mut j = 0;
        while j < totals.len() {
            totals[j] += SLOTS[i].1[j] as f64;
            j += 1;
        }
        i += 1;
    }
    let [strength, armor, crit, haste, mastery, versatility] = totals;
    [ItemStats {
        strength,
        armor,
        bonus_armor: 0.,
        ratings: [crit, haste, mastery, versatility],
    }]
};

// item_weapon two-hand table at levels 133/120. The damage ranges use
// 60% and 50% spread, respectively, with a floored min and rounded max.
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
