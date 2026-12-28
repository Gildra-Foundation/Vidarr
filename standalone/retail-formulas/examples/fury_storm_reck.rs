//! Joint comparison on Elkardia. PROFILE HEALTH matrix or
//! PROFILE HEALTH sample WORKERS SEED GROUPS WARMUP CYCLES BINS.
//! Use adaptive instead of sample for the 0.08 pp reserve policy (32..512 groups).
//! By default the reference is Recklessness. Prefix with --anger to compare
//! Reckless Abandon with and without Anger Management. Use --anger-only
//! for a single matrix cost probe without recomputing the reference.
#[path = "support/elkardia.rs"]
mod elkardia;
use elkardia::{control, GEAR, MAIN, OFF};
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        priority::Branch,
        rotation::{
            hybrid::{Budget, Precision, Storm},
            Grid, Resolution, Target,
        },
    },
    markov,
};

fn main() {
    let mut args = std::env::args().skip(1);
    let first = args.next().unwrap();
    let single = first == "--anger-only";
    let anger = single || first == "--anger";
    let name = if anger { args.next().unwrap() } else { first };
    let health: u8 = args.next().unwrap().parse().unwrap();
    assert!(matches!(health, 100 | 15));
    let target = Target {
        armor: Armor::RAID_81,
        health_pct: health as f64,
    };
    let mut gear = GEAR;
    let mut restore = vec![112281, 119139];
    if name == "extended" {
        restore.push(136451);
    }
    if anger {
        restore.push(134032);
    }
    let mut talents = elkardia::entries(matches!(name.as_str(), "proc" | "extended"), &restore);
    match name.as_str() {
        "lattice" => {
            gear[0].ratings[1] = 0.;
            talents.retain(|&(id, _)| {
                matches!(
                    id,
                    112261
                        | 112265
                        | 112277
                        | 117400
                        | 117402
                        | 117404
                        | 112300
                        | 112279
                        | 112281
                        | 119139
                        | 134032
                )
            });
            assert_eq!(talents.len(), 10 + usize::from(anger));
        }
        "compact" => assert_eq!(talents.len(), 61 + usize::from(anger)),
        "proc" => assert_eq!(talents.len(), 64 + usize::from(anger)),
        "extended" => assert_eq!(talents.len(), 65 + usize::from(anger)),
        _ => panic!("invalid profile"),
    }
    let weapons = [&MAIN, &OFF];
    let variants = if single {
        vec![("anger", control(&talents, 0))]
    } else if anger {
        vec![
            ("abandon", control(&talents, 134032)),
            ("anger", control(&talents, 0)),
        ]
    } else {
        let mut base = talents.clone();
        base.retain(|&(id, _)| id != 119139);
        vec![
            ("reck", control(&talents, 119139)),
            ("abandon", control(&talents, 0)),
            ("base", control(&base, 112281)),
        ]
    };
    let header="profile,health,variant,dps,gain_pct,reck_per_s,reck_uptime,avatar_uptime,overlap,grant_per_s,overflow_per_s,generated,refunded,spent,wasted,power_per_s,lightning_dps,sudden_per_s,execute_per_s,wounds_dps,wounds_weight_per_s,bath_per_s,bath_direct,bath_bleed,bath_ticks_per_s,crush_per_s,crush_dps";
    let header = if anger {
        format!("{header},anger_reduction_per_s,anger_excess_per_s")
    } else {
        header.to_owned()
    };
    macro_rules! fields {
        ($r:ident,$v:ident,$gain:ident,$power:expr) => {{
            let mut line = format!("{name},{health},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{}",
             $v,$r.dps,$gain,$r.recklessness_per_second,$r.recklessness_uptime,$r.avatar_uptime,$r.overlap,
             $r.activation_rage_per_second,$r.activation_waste_per_second,$r.generated,$r.refunded,$r.spent,$r.wasted,
             $power,$r.lightning_dps,$r.sudden_death_per_second,$r.execute_per_second,$r.wounds_dps,
             $r.wounds_effective_ticks_per_second,$r.bloodbath_per_second,$r.bloodbath_dps,$r.bloodbath_dot_dps,
             $r.bloodbath_ticks_per_second,$r.crushing_blow_per_second,$r.crushing_blow_dps);
             if anger {
                use std::fmt::Write;
                write!(line,",{},{}", $r.anger_reduction_per_second, $r.anger_excess_per_second).unwrap();
             }
             line
        }};
    }
    match args.next().as_deref() {
        Some("matrix") => {
            assert!(args.next().is_none());
            let mut rows = Vec::new();
            for (variant, build) in &variants {
                match build.rotation(
                    Branch::Thane,
                    "blood_elf",
                    &gear,
                    true,
                    weapons,
                    target,
                    Grid::Five,
                ) {
                    Ok(r) => rows.push(r),
                    Err(
                        e @ (Failure::Chain(
                            markov::Error::TooManyStates | markov::Error::NonUniqueOrIllConditioned,
                        )
                        | Failure::UnsupportedTalent(136451)),
                    ) => {
                        println!("profile,health,variant,error");
                        println!("{name},{health},{variant},{e:?}");
                        return;
                    }
                    Err(e) => panic!("{variant}: {e:?}"),
                }
            }
            println!("{header},states,links,residual");
            for (variant, r) in variants.iter().map(|(name, _)| name).zip(&rows) {
                let gain = 100. * (r.dps / rows[0].dps - 1.);
                let data = fields!(r, variant, gain, r.power.procs_per_second);
                println!("{data},{},{},{}", r.states, r.transitions, r.residual);
            }
        }
        Some(mode @ ("sample" | "adaptive")) => {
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
            assert!(!single, "--anger-only needs matrix");
            let models: Vec<_> = variants
                .iter()
                .map(|(_, build)| {
                    build
                        .prepare_hybrid_storm("blood_elf", &gear, true, weapons, target, resolution)
                        .unwrap()
                })
                .collect();
            let pilot = Budget {
                seed,
                batches,
                warmup,
                cycles,
            };
            let (rows, gains, budget) = if mode == "adaptive" {
                let target = Precision {
                    target_se_pp: 0.08,
                    min_batches: 32,
                    max_batches: 512,
                };
                let result = Storm::compare_adaptive(&models, pilot, target, workers).unwrap();
                (result.estimates, result.gains, result.confirmation)
            } else {
                let (rows, gains) = Storm::compare(&models, pilot, workers).unwrap();
                (rows, gains, pilot)
            };
            let Budget { seed, batches, .. } = budget;
            println!("{header},bath_carry_per_s,wounds_carry_per_s,se,bath_bleed_se,wounds_se,gain_se_pp,steps,seed,groups,warmup,cycles,bins");
            for (i, (variant, r)) in variants.iter().map(|(name, _)| name).zip(&rows).enumerate() {
                let (gain, se) = if i == 0 {
                    (0., 0.)
                } else {
                    (gains[i - 1].percent, gains[i - 1].standard_error_pp)
                };
                let data = fields!(r, variant, gain, r.power_procs_per_second);
                println!(
                    "{data},{},{},{},{},{},{se},{},{seed},{batches},{warmup},{cycles},{bins}",
                    r.bloodbath_carry_per_second,
                    r.wounds_carry_per_second,
                    r.standard_error,
                    r.bloodbath_dot_standard_error,
                    r.wounds_standard_error,
                    r.steps
                );
            }
        }
        _ => panic!("expected matrix, sample or adaptive"),
    }
}
