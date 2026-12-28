//! Compare the actual Thane lists with and without Deep Wounds.
//! Arguments: lattice|compact|extended, 100|15, then matrix or
//! sample WORKERS SEED GROUPS WARMUP BLOCKS BINS (0 = Five/1).
#[path = "support/elkardia.rs"]
mod elkardia;
use elkardia::{control, entries, GEAR, MAIN, OFF};
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        priority::Branch,
        rotation::{
            hybrid::{Budget, Storm},
            Grid, Resolution, Target,
        },
    },
    markov,
};

fn main() {
    let mut args = std::env::args().skip(1);
    let name = args.next().unwrap();
    let health: u8 = args.next().unwrap().parse().unwrap();
    assert!(matches!(health, 100 | 15));
    let target = Target {
        armor: Armor::RAID_81,
        health_pct: health as f64,
    };
    let mut gear = GEAR;
    let mut ranks = entries(name == "extended", true);
    match name.as_str() {
        "lattice" => {
            // A second independent grid control. No haste gives an
            // exact half-second clock, including idle waits.
            gear[0].ratings[1] = 0.;
            ranks.retain(|&(id, _)| {
                matches!(
                    id,
                    112261 | 112265 | 112277 | 117400 | 117402 | 117404 | 136451 | 112300 | 112279
                )
            });
            assert_eq!(ranks.len(), 9);
        }
        "compact" => assert_eq!(ranks.len(), 60),
        "extended" => assert_eq!(ranks.len(), 63),
        _ => panic!("invalid selection"),
    }
    let weapons = [&MAIN, &OFF];
    let builds = [136451, 0].map(|omit| control(&ranks, omit));
    let header="profile,health,wounds,dps,gain_pct,wounds_dps,ticks_per_s,weight_per_s,uptime,execute_per_s,rb_per_s,rampage_per_s,lightning_dps,avatar_uptime,power_per_s";
    match args.next().as_deref() {
        Some("matrix") => {
            assert!(args.next().is_none());
            // Attempt the joint system first. A storage limit cannot
            // yield a partial comparison or trigger an implicit fallback.
            let solve = |i: usize| {
                builds[i].rotation(
                    Branch::Thane,
                    "blood_elf",
                    &gear,
                    true,
                    weapons,
                    target,
                    Grid::Five,
                )
            };
            let active = match solve(1) {
                Ok(r) => r,
                Err(Failure::Chain(
                    e @ (markov::Error::TooManyStates | markov::Error::NonUniqueOrIllConditioned),
                )) => {
                    println!("profile,health,error");
                    println!("{name},{health},{e:?}");
                    return;
                }
                Err(e) => panic!("wounds {e:?}"),
            };
            let plain = solve(0).unwrap();
            let base = plain.dps;
            println!("{header},states,links,residual");
            for (i, r) in [plain, active].into_iter().enumerate() {
                let gain = 100. * (r.dps / base - 1.);
                println!(
                    "{name},{health},{i},{},{gain},{},{},{},{},{},{},{},{},{},{},{},{},{}",
                    r.dps,
                    r.wounds_dps,
                    r.wounds_ticks_per_second,
                    r.wounds_effective_ticks_per_second,
                    r.wounds_uptime,
                    r.execute_per_second,
                    r.raging_blow_per_second,
                    r.rampage_per_second,
                    r.lightning_dps,
                    r.avatar_uptime,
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
            let bins: u8 = args.next().unwrap().parse().unwrap();
            assert!(args.next().is_none());
            let resolution = if bins == 0 {
                Grid::Five.into()
            } else {
                Resolution {
                    rage: Grid::Exact,
                    weapon_bins: bins,
                }
            };
            let models = builds.map(|build| {
                build
                    .prepare_hybrid_storm("blood_elf", &gear, true, weapons, target, resolution)
                    .unwrap()
            });
            let (rows, gains) = Storm::compare(
                &models,
                Budget {
                    seed,
                    batches,
                    warmup,
                    cycles,
                },
                workers,
            )
            .unwrap();
            println!("{header},carry_per_s,se,wounds_se,execute_se,rb_se,rampage_se,gain_se_pp,unpaired_se_pp,steps,seed,groups,warmup,blocks,bins");
            for (i, r) in rows.into_iter().enumerate() {
                let (gain, se, independent) = if i == 0 {
                    (0., 0., 0.)
                } else {
                    (
                        gains[0].percent,
                        gains[0].standard_error_pp,
                        gains[0].unpaired_error_pp,
                    )
                };
                println!("{name},{health},{i},{},{gain},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{se},{independent},{},{seed},{batches},{warmup},{cycles},{bins}",r.dps,r.wounds_dps,r.wounds_ticks_per_second,r.wounds_effective_ticks_per_second,r.wounds_uptime,r.execute_per_second,r.raging_blow_per_second,r.rampage_per_second,r.lightning_dps,r.avatar_uptime,r.power_procs_per_second,r.wounds_carry_per_second,r.standard_error,r.wounds_standard_error,r.execute_standard_error,r.raging_blow_standard_error,r.rampage_standard_error,r.steps);
            }
        }
        _ => panic!("expected matrix or sample"),
    }
}
