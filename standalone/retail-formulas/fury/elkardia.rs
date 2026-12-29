//! M70 static inputs for the level-81 control. No mechanic or combat results.
use super::equipped::ItemStats;
use crate::stock::Weapon;

// M70 18428cd static item_data allocations, in hero.simc slot order.
// Bonus 13638 uses level 102. Curve 92772 maps drop levels 80/81 to
// 120/133, with another six levels for 13613. For each slot round the
// rand_prop_points budget times allocation / 10000 after applying the
// sc_scale_data rating multiplier. Armor uses item_armor by subclass,
// location and quality. The eight required armor slots are all plate.
// Columns: strength, armor, crit, haste, mastery, versatility.
#[rustfmt::skip]
pub const SLOTS: [(&str, [u16; 6]); 16] = [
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
pub const LEVEL: u8 = 81;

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
