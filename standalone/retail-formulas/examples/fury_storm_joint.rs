//! Restricted controls from Elkardia, never a fallback for a full profile.
//! MODE (compact|extended) HEALTH (100|15) (matrix|sample) [threads seed batches warmup blocks [exact bins]]
//! Each block ends at the first decision at or after 64 GCDs, without a reset.
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        equipped::ItemStats,
        priority::Branch,
        rotation::{
            hybrid::{Budget, Storm},
            Grid, Resolution, Target,
        },
        Fury,
    },
    loadout::from_profile,
    stock::Weapon,
};

const EXCLUDED: [u32; 8] = [
    112281, 119139, 134032, // Recklessness, Reckless Abandon, Anger Management
    137002, 137003, 137004, // Rampaging Berserker
    136451, 136735, // Deep Wounds, Odyn's Fury
];
const COMPACT_ONLY: [u32; 3] = [112301, 136447, 136454]; // Sudden Death, Ragedrinker, Scent of Blood
const CASES: [(&str, u32); 3] = [
    ("base", 0),
    ("no_conductivity", 136069),
    ("no_power", 117404),
];
const GEAR: [ItemStats; 1] = [ItemStats {
    strength: 277.,
    armor: 404.,
    bonus_armor: 0.,
    ratings: [327., 208., 236., 31.],
}];
const MAIN: Weapon = Weapon {
    min: 54.,
    max: 102.,
    speed: 3.6,
    dps: 21.814189910888672,
};
const OFF: Weapon = Weapon {
    min: 52.,
    max: 87.,
    speed: 3.6,
    dps: 19.32564926147461,
};

fn entries(extended: bool) -> Vec<(u32, u8)> {
    let build = from_profile(72, include_str!("../../fury-poc/hero.simc")).unwrap();
    let mut entries: Vec<_> = build
        .active
        .iter()
        .filter(|s| matches!(s.talent().tree, 1..=3))
        .map(|s| (s.talent().entry, s.rank()))
        .collect();
    assert_eq!(entries.len(), 70);
    for id in EXCLUDED
        .into_iter()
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

fn control(entries: &[(u32, u8)], omit: u32) -> Fury {
    let mut selected = entries.to_vec();
    if omit > 0 {
        let i = selected.iter().position(|&(v, _)| v == omit).unwrap();
        selected.remove(i);
    }
    Fury::at_level(&selected, 81).unwrap()
}

fn main() {
    let mut args = std::env::args().skip(1);
    let mode = args.next().unwrap();
    let extended = match mode.as_str() {
        "extended" => true,
        "compact" => false,
        _ => panic!("invalid selection"),
    };
    let health: u8 = args.next().unwrap().parse().unwrap();
    assert!(matches!(health, 15 | 100));
    let target = Target {
        armor: Armor::RAID_81,
        health_pct: health as f64,
    };
    let entries = entries(extended);
    let builds = CASES.map(|(_, omit)| control(&entries, omit));
    let weapons = [&MAIN, &OFF];
    match args.next().as_deref() {
        Some("matrix") => {
            assert!(args.next().is_none());

            let mut base = None;
            for ((variant, _), build) in CASES.into_iter().zip(&builds) {
                let r = match build.rotation(
                    Branch::Thane,
                    "blood_elf",
                    &GEAR,
                    true,
                    weapons,
                    target,
                    Grid::Five,
                ) {
                    Ok(r) => r,
                    Err(Failure::Chain(retail_formulas::markov::Error::TooManyStates))
                        if base.is_none() =>
                    {
                        println!("mode,health,variant,error");
                        println!("{mode},{health},{variant},TooManyStates");
                        return;
                    }
                    Err(e) => panic!("matrix failed for {variant}: {e:?}"),
                };
                if base.is_none() {
                    println!("mode,health,variant,dps,gain_pct,lightning_dps,avatar_uptime,storm_per_s,power_per_s,states,links,residual");
                }
                let gain = 100. * (r.dps / *base.get_or_insert(r.dps) - 1.);
                assert_eq!(
                    (r.avatar_per_second, r.avatar_extensions_per_second),
                    (0., 0.)
                );
                assert!((r.avatar_uptime - 4. * r.avatar_procs_per_second).abs() < 2e-6);
                println!(
                    "{mode},{health},{variant},{},{gain},{},{},{},{},{},{},{}",
                    r.dps,
                    r.lightning_dps,
                    r.avatar_uptime,
                    r.avatar_procs_per_second,
                    r.power.procs_per_second,
                    r.states,
                    r.transitions,
                    r.residual
                );
            }
        }
        Some("sample") => {
            let workers = args.next().unwrap().parse().unwrap();
            let seed = args.next().unwrap().parse().unwrap();
            let [batches, warmup, cycles] =
                std::array::from_fn(|_| args.next().unwrap().parse().unwrap());
            let resolution = match args.next().as_deref() {
                None => Grid::Five.into(),
                Some("exact") => Resolution {
                    rage: Grid::Exact,
                    weapon_bins: args.next().unwrap().parse().unwrap(),
                },
                _ => panic!("expected exact followed by weapon bins"),
            };
            assert!(args.next().is_none());
            let budget = Budget {
                seed,
                batches,
                warmup,
                cycles,
            };
            let models = builds.map(|build| {
                build
                    .prepare_hybrid_storm("blood_elf", &GEAR, true, weapons, target, resolution)
                    .unwrap()
            });
            let (rows, gains) = Storm::compare(&models, budget, workers).unwrap();
            println!("mode,health,variant,dps,gain_pct,lightning_dps,avatar_uptime,storm_per_s,power_per_s,se,gain_se_pp,unpaired_se_pp,steps,seed,batches,warmup,blocks");
            for (i, ((variant, _), r)) in CASES.into_iter().zip(rows).enumerate() {
                let (gain, se, independent) = if i == 0 {
                    (0., 0., 0.)
                } else {
                    let g = gains[i - 1];
                    (g.percent, g.standard_error_pp, g.unpaired_error_pp)
                };
                assert_eq!(
                    (
                        r.extensions_per_second,
                        r.clap_per_second,
                        r.blast_per_second
                    ),
                    (0., 0., 0.)
                );
                println!("{mode},{health},{variant},{},{gain},{},{},{},{},{},{se},{independent},{},{seed},{batches},{warmup},{cycles}",r.dps,r.lightning_dps,r.avatar_uptime,r.storm_procs_per_second,r.power_procs_per_second,r.standard_error,r.steps);
            }
        }
        _ => panic!("expected matrix or sample"),
    }
}

#[test]
fn full_profile_stays_blocked_while_the_explicit_subsets_are_supported() {
    let build = from_profile(72, include_str!("../../fury-poc/hero.simc")).unwrap();
    let raw: Vec<_> = build
        .active
        .iter()
        .filter(|s| matches!(s.talent().tree, 1..=3))
        .map(|s| (s.talent().entry, s.rank()))
        .collect();
    let target = Armor::RAID_81.into();
    let prepare = |build: Fury| {
        build.prepare_hybrid_storm("blood_elf", &GEAR, true, [&MAIN, &OFF], target, Grid::Five)
    };
    assert!(prepare(control(&raw, 0)).is_err());
    for extended in [false, true] {
        let ranks = entries(extended);
        assert_eq!(ranks.len(), if extended { 62 } else { 59 });
        for (_, omit) in CASES {
            prepare(control(&ranks, omit)).unwrap();
        }
    }
}
