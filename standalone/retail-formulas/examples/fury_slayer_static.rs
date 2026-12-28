//! Held-out M70 Slayer controls. Reconstruct the inputs from the archived
//! profile generators and static weapon data only. No encounter results.
#[allow(dead_code)]
#[path = "support/mid.rs"]
mod mid;
use retail_formulas::{
    fury::{
        equipped::ItemStats,
        rotation::hybrid::{Horizon, SlayerTiming},
        Fury,
    },
    stock::Weapon,
};

const HAND: Weapon = Weapon {
    min: 335.5,
    max: 335.5,
    speed: 3.6,
    dps: 93.32467651367188,
};
const GROUPS: usize = 16384;
const US: u64 = 150_000_000;
const UTILITY: [u32; 15] = [
    112183, 112188, 112190, 112206, 112208, 112210, 112217, 112219, 112238, 112249, 112253, 134225,
    136627, 136626, 137472,
];
const SINGLE: [u32; 4] = [112209, 118850, 134031, 134033];
const DOUBLE: [u32; 5] = [112224, 112233, 112235, 112240, 112248];

type Entries = Vec<(u32, u8)>;
struct Case {
    race: &'static str,
    name: String,
    armor: u32,
    entries: Entries,
}

// Reverse only the documented changes to the common MID1 talent export.
// The independently exported trees are checked after freezing predictions.
fn cases(base: &[(u32, u8)]) -> Vec<Case> {
    let mut cases = Vec::new();
    for name in [
        "utility", "112240", "112248", "112209", "118850", "134031", "134033", "armor", "112224",
        "first", "all",
    ] {
        let mut entries = base.to_vec();
        entries.retain(|&(id, _)| {
            if UTILITY.contains(&id) {
                return matches!(name, "utility" | "first" | "all");
            }
            if SINGLE.contains(&id) || DOUBLE.contains(&id) {
                return matches!(name, "first" | "all")
                    || (name == "armor" && matches!(id, 112233 | 112235))
                    || name.parse() == Ok(id);
            }
            true
        });
        if name == "first" {
            for (id, rank) in &mut entries {
                if DOUBLE.contains(id) {
                    *rank = 1;
                }
            }
        }
        for armor in [0, 1001] {
            if armor > 0 && !matches!(name, "armor" | "first" | "all") {
                continue;
            }
            cases.push(Case {
                race: "human",
                name: name.to_string(),
                armor,
                entries: entries.clone(),
            });
        }
    }
    for (spite, cruelty, deft, m) in [
        (2, 2, 0, 0),
        (2, 2, 1, 0),
        (1, 1, 1, 0),
        (0, 0, 0, 0),
        (2, 2, 0, 1),
        (2, 2, 0, 2),
        (2, 2, 0, 3),
        (2, 2, 0, 4),
    ] {
        let mut entries = base.to_vec();
        entries.retain(|&(id, _)| {
            if UTILITY.contains(&id) || SINGLE.contains(&id) || DOUBLE.contains(&id) {
                return false;
            }
            match id {
                112185 => matches!(m, 2 | 4),
                134032 => matches!(m, 3 | 4),
                112263 | 112264 | 117392 | 117410 | 136075 => m != 0,
                112266 | 112299 => false,
                _ => true,
            }
        });
        entries.extend(
            [(112266, spite), (112299, cruelty), (112292, deft)]
                .into_iter()
                .filter(|e| e.1 > 0),
        );
        cases.push(Case {
            race: "human",
            name: format!("spec-{spite}{cruelty}{deft}{m}"),
            armor: 0,
            entries,
        });
    }
    cases.push(Case {
        race: "pandaren",
        name: "all".into(),
        armor: 1001,
        entries: base.to_vec(),
    });
    cases
}

fn gear(armor: u32, override_ratings: bool) -> ItemStats {
    // M70 tests/rage.simc explicitly overrides mastery even at baseline.
    ItemStats {
        strength: 248.,
        armor: armor.into(),
        ratings: if override_ratings {
            [550.; 4]
        } else {
            [130., 32., 0., 0.]
        },
        ..Default::default()
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let workers = args.next().unwrap().parse().unwrap();
    // The follow-up on the largest residual never overwrites the original comparison.
    let wild = match args.next().as_deref() {
        None => false,
        Some("wild") => true,
        _ => panic!("expected WORKERS [wild]"),
    };
    assert!(args.next().is_none());
    let groups = if wild { GROUPS * 4 } else { GROUPS };
    let profile = mid::speed_profile(1);
    print!("race,case,armor,rating,seed,groups,seconds,entries,strength,effective_armor,dps,se,gain_pct,gain_se_pp,rampages");
    #[cfg(feature = "slayer-audit")]
    if wild {
        print!(",rage,auto,swings,wild_pct,blow,execute,rampage,rend");
    }
    println!();
    for (i, case) in cases(&profile.entries).into_iter().enumerate() {
        if wild && case.name != "112224" {
            continue;
        }
        let seed = if wild { 548033 } else { 5400013 + i as u64 };
        let build = Fury::new(&case.entries).unwrap();
        let items = [false, true].map(|hi| [gear(case.armor, hi)]);
        let inputs = items.each_ref().map(|gear| {
            let mut c = profile.candidate();
            c.build = &build;
            c.race = case.race;
            c.full_plate = false;
            c.weapons = [&HAND; 2];
            c.items = gear;
            c
        });
        let mut models = Horizon::prepare_slayer_variable_charge(&inputs, workers).unwrap();
        for m in &mut models {
            m.set_variable_timing(SlayerTiming::M70).unwrap();
        }
        let (f, g) = Horizon::compare(&models, US, seed, groups, workers).unwrap();
        let mut entries = case.entries;
        entries.sort_unstable();
        let label = entries
            .iter()
            .map(|(id, r)| format!("{id}@{r}"))
            .collect::<Vec<_>>()
            .join(" ");
        for (j, r) in f.iter().enumerate() {
            let stats = build.precombat(case.race, &items[j], false).unwrap();
            let (gain, se) = if j == 0 {
                (0., 0.)
            } else {
                (g[0].percent, g[0].standard_error_pp)
            };
            print!(
                "{},{},{},{},{seed},{groups},150,{label},{},{},{},{},{gain},{se},{}",
                case.race,
                case.name,
                case.armor,
                j * 550,
                stats.strength,
                stats.armor,
                r.dps,
                r.standard_error,
                r.rampage_casts
            );
            #[cfg(feature = "slayer-audit")]
            if wild {
                let t = US as f64 / 1e6;
                let a = r.slayer_audit;
                for value in [
                    a.rage,
                    a.white / t,
                    a.swings,
                    100. * a.wild / t,
                    a.blow / t,
                    a.execute / t + r.executioner_bonus_dps,
                    a.rampage / t,
                    r.rend_dps,
                ] {
                    assert!(value.is_finite() && value >= 0.);
                    print!(",{value}");
                }
            }
            println!();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn cases_change_only_the_declared_ranks_and_armor() {
        let base = mid::speed_profile(1);
        let all = cases(&base.entries);
        assert_eq!(all.len(), 23);
        assert_eq!(all.iter().filter(|c| c.entries == base.entries).count(), 3);
        assert_eq!(all.iter().filter(|c| c.armor == 1001).count(), 4);
        for c in all {
            let f = Fury::new(&c.entries).unwrap();
            let s = f.precombat(c.race, &[gear(c.armor, false)], false).unwrap();
            if c.armor == 0 {
                assert_eq!(s.strength, 868.);
            }
        }
    }
}
