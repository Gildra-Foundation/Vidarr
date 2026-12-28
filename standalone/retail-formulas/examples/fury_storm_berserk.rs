//! Elkardia with 0..4 points in Rampaging Berserker. The reference already
//! includes Reckless Abandon and Anger Management. Use PROFILE HEALTH matrix
//! or PROFILE HEALTH sample|adaptive WORKERS SEED GROUPS WARMUP CYCLES BINS.
#[path = "support/elkardia.rs"]
mod elkardia;
use elkardia::{control, GEAR, MAIN, OFF};
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        priority::Branch,
        rotation::{
            hybrid::{Budget, Candidate, Precision, Storm},
            Grid, Resolution, Target,
        },
        Fury,
    },
    markov,
};

fn builds(profile: &str) -> [Fury; 5] {
    let mut restore = vec![112281, 119139, 134032, 137004, 137003, 137002];
    if profile == "extended" {
        restore.push(136451);
    }
    let mut selected = elkardia::entries(matches!(profile, "proc" | "extended"), &restore);
    let count = match profile {
        "lattice" => {
            selected.retain(|&(id, _)| {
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
                        | 137002..=137004
                )
            });
            14
        }
        "compact" => 65,
        "proc" => 68,
        "extended" => 69,
        _ => panic!("invalid profile"),
    };
    assert_eq!(selected.len(), count);
    // Keep every other entry and its actual rank, including at the last tier.
    for expected in [(137004, 1), (137003, 2), (137002, 1)] {
        assert!(selected.contains(&expected), "profile changed");
    }
    std::array::from_fn(|points| {
        let mut ranks = selected.clone();
        ranks.retain_mut(|(id, rank)| match *id {
            137004 => points >= 1,
            137003 => {
                *rank = points.saturating_sub(1).min(2) as u8;
                *rank > 0
            }
            137002 => points == 4,
            _ => true,
        });
        control(&ranks, 0)
    })
}

const COMMON: &str = concat!(
    "profile,health,rank,status,dps,gain_pct,reck_per_s,reck_uptime,avatar_uptime,overlap,",
    "grant_per_s,overflow_per_s,generated,refunded,spent,wasted,power_per_s,lightning_dps,",
    "lightning_per_s,sudden_per_s,execute_per_s,wounds_dps,wounds_ticks_per_s,wounds_weight_per_s,",
    "bath_per_s,bath_direct,bath_bleed,bath_ticks_per_s,crush_per_s,crush_dps,",
    "anger_reduction_per_s,anger_excess_per_s,rampage_per_s,rampage_reck_per_s,",
    "berserk_mean_stacks,berserk_uptime,berserk_granted_per_s,berserk_manual_per_s"
);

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
    if name == "lattice" {
        gear[0].ratings[1] = 0.;
    }
    let variants = builds(&name);
    let weapons = [&MAIN, &OFF];
    macro_rules! fields {
        ($rank:ident, $r:ident, $gain:expr, $power:expr) => {{
            let b = $r.berserker;
            let cast = variants[$rank].recklessness_cooldown().unwrap();
            let manual = f64::from(cast.berserk_stacks) * $r.recklessness_per_second;
            let data = [
                $r.dps,
                $gain,
                $r.recklessness_per_second,
                $r.recklessness_uptime,
                $r.avatar_uptime,
                $r.overlap,
                $r.activation_rage_per_second,
                $r.activation_waste_per_second,
                $r.generated,
                $r.refunded,
                $r.spent,
                $r.wasted,
                $power,
                $r.lightning_dps,
                $r.lightning_per_second,
                $r.sudden_death_per_second,
                $r.execute_per_second,
                $r.wounds_dps,
                $r.wounds_ticks_per_second,
                $r.wounds_effective_ticks_per_second,
                $r.bloodbath_per_second,
                $r.bloodbath_dps,
                $r.bloodbath_dot_dps,
                $r.bloodbath_ticks_per_second,
                $r.crushing_blow_per_second,
                $r.crushing_blow_dps,
                $r.anger_reduction_per_second,
                $r.anger_excess_per_second,
                $r.rampage_per_second,
                b.rampage_reck_per_second,
                b.mean_stacks,
                b.uptime,
                b.granted_per_second,
                manual,
            ];
            assert_eq!(data.len() + 4, COMMON.split(',').count());
            let csv = data.map(|x| x.to_string()).join(",");
            format!("{name},{health},{},ok,{csv}", $rank)
        }};
    }
    match args.next().as_deref() {
        Some("matrix") => {
            assert!(args.next().is_none());
            let header = format!("{COMMON},states,links,residual");
            println!("{header}");
            let mut reference = None;
            for (rank, build) in variants.iter().enumerate() {
                match build.rotation(
                    Branch::Thane,
                    "blood_elf",
                    &gear,
                    true,
                    weapons,
                    target,
                    Grid::Five,
                ) {
                    Ok(r) => {
                        let base = *reference.get_or_insert(r.dps);
                        let data = fields!(
                            rank,
                            r,
                            100. * (r.dps / base - 1.),
                            r.power.procs_per_second
                        );
                        println!("{data},{},{},{}", r.states, r.transitions, r.residual);
                    }
                    Err(Failure::Chain(
                        e @ (markov::Error::TooManyStates
                        | markov::Error::NonUniqueOrIllConditioned),
                    )) if rank > 0 => {
                        // Never turn a solver limit into a zero DPS estimate or
                        // discard subsequent ranks that may still converge.
                        let empty = ",".repeat(header.split(',').count() - 4);
                        println!("{name},{health},{rank},{e:?}{empty}");
                    }
                    Err(e) => panic!("rank {rank}: {e:?}"),
                }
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
            let candidates = variants.each_ref().map(|build| Candidate {
                build,
                race: "blood_elf",
                items: &gear,
                full_plate: true,
                weapons,
                target,
                resolution,
            });
            let models = Storm::prepare_many(&candidates, workers).unwrap();
            let pilot = Budget {
                seed,
                batches,
                warmup,
                cycles,
            };
            let (rows, gains, budget) = if mode == "adaptive" {
                let goal = Precision {
                    target_se_pp: 0.08,
                    min_batches: 32,
                    max_batches: 512,
                };
                let result = Storm::compare_adaptive(&models, pilot, goal, workers).unwrap();
                (result.estimates, result.gains, result.confirmation)
            } else {
                let (rows, gains) = Storm::compare(&models, pilot, workers).unwrap();
                (rows, gains, pilot)
            };
            let Budget { seed, batches, .. } = budget;
            println!("{COMMON},berserk_carry_per_s,bath_carry_per_s,wounds_carry_per_s,se,bath_bleed_se,wounds_se,gain_se_pp,steps,seed,groups,warmup,cycles,bins");
            for (rank, r) in rows.iter().enumerate() {
                let (gain, se) = if rank == 0 {
                    (0., 0.)
                } else {
                    (gains[rank - 1].percent, gains[rank - 1].standard_error_pp)
                };
                let data = fields!(rank, r, gain, r.power_procs_per_second);
                println!(
                    "{data},{},{},{},{},{},{},{se},{},{seed},{batches},{warmup},{cycles},{bins}",
                    r.berserk_carry_per_second,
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

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn parallel_preparation_preserves_rank_order_and_reports_invalid_inputs() {
        let variants = builds("extended");
        let mut candidates = variants.each_ref().map(|build| Candidate {
            build,
            race: "blood_elf",
            items: &GEAR,
            full_plate: true,
            weapons: [&MAIN, &OFF],
            target: Armor::RAID_81.into(),
            resolution: Grid::Five.into(),
        });
        let budget = Budget {
            seed: 3199,
            batches: 2,
            warmup: 1,
            cycles: 1,
        };
        let single = Storm::prepare_many(&candidates, 1).unwrap();
        let parallel = Storm::prepare_many(&candidates, 4).unwrap();
        assert_eq!(
            Storm::compare(&single, budget, 1).unwrap(),
            Storm::compare(&parallel, budget, 4).unwrap()
        );
        assert!(Storm::prepare_many(&candidates, 0).is_err());
        candidates[2].target.health_pct = 0.;
        let error = Storm::prepare_many(&candidates, 1).err().unwrap();
        assert_eq!(Storm::prepare_many(&candidates, 4).err(), Some(error));
    }

    #[test]
    fn only_the_last_point_changes_the_manual_grant_and_duration() {
        for profile in ["lattice", "compact", "proc", "extended"] {
            for (points, fury) in builds(profile).iter().enumerate() {
                let c = fury.recklessness_cooldown().unwrap();
                let expected = if points == 4 {
                    (18_000, 3)
                } else {
                    (12_000, 0)
                };
                assert_eq!((c.duration_ms, c.berserk_stacks), expected);
                assert!(c.anger.is_some());
                assert_eq!(c.rage.points(), 50.);
            }
        }
    }
}
