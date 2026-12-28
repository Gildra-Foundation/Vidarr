//! Pair each Elkardia control with the same build plus Odyn's Fury.
//! PROFILE HEALTH matrix or PROFILE HEALTH sample|adaptive|timing WORKERS SEED
//! GROUPS WARMUP CYCLES BINS. Zero bins uses the matrix's Five / 1 grid.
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
    },
    markov,
};

const ODYN: u32 = 136735;

fn selection(profile: &str) -> Vec<(u32, u8)> {
    let mut restore = vec![112281, 119139, 134032, 137004, 137003, 137002, ODYN];
    if profile == "extended" {
        restore.push(136451);
    }
    let mut selected = elkardia::entries(matches!(profile, "proc" | "extended"), &restore);
    let count = match profile {
        "lattice" => {
            selected
                .retain(|&(id, _)| matches!(id, 112261 | 112265 | 112277 | 117400 | 117402 | ODYN));
            6
        }
        "compact" => 66,
        "proc" => 69,
        "extended" => 70,
        _ => panic!("invalid profile"),
    };
    assert_eq!(selected.len(), count);
    assert!(selected.contains(&(ODYN, 1)));
    selected
}

const COMMON: &str = concat!(
    "profile,health,odyn,entries,status,dps,gain_pct,odyn_per_s,odyn_direct,odyn_dot,",
    "odyn_ticks_per_s,odyn_rage_per_s,generated,refunded,spent,wasted,",
    "reck_per_s,reck_uptime,avatar_uptime,overlap,anger_reduction_per_s,anger_excess_per_s,",
    "berserk_mean_stacks,berserk_granted_per_s,rampage_reck_per_s,rampage_per_s,",
    "power_per_s,lightning_per_s,lightning_dps,sudden_per_s,execute_per_s,raging_blow_per_s,",
    "bath_per_s,bath_bleed,bath_ticks_per_s,wounds_dps,wounds_weight_per_s"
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
    let selected = selection(&name);
    let mode = args.next();
    let timing = mode.as_deref() == Some("timing");
    let variants = [
        control(&selected, if timing { 0 } else { ODYN }),
        control(&selected, 0),
    ];
    let prefix = |i: usize| {
        let (tag, count) = if timing {
            (["immediate", "delayed"][i], selected.len())
        } else {
            (["0", "1"][i], selected.len() - 1 + i)
        };
        format!("{name},{health},{tag},{count}")
    };
    let weapons = [&MAIN, &OFF];
    macro_rules! fields {
        ($i:ident, $r:ident, $gain:expr, $power:expr) => {{
            let b = $r.berserker;
            let data = [
                $r.dps,
                $gain,
                $r.odyn_per_second,
                $r.odyn_dps,
                $r.odyn_dot_dps,
                $r.odyn_ticks_per_second,
                $r.odyn_rage_per_second,
                $r.generated,
                $r.refunded,
                $r.spent,
                $r.wasted,
                $r.recklessness_per_second,
                $r.recklessness_uptime,
                $r.avatar_uptime,
                $r.overlap,
                $r.anger_reduction_per_second,
                $r.anger_excess_per_second,
                b.mean_stacks,
                b.granted_per_second,
                b.rampage_reck_per_second,
                $r.rampage_per_second,
                $power,
                $r.lightning_per_second,
                $r.lightning_dps,
                $r.sudden_death_per_second,
                $r.execute_per_second,
                $r.raging_blow_per_second,
                $r.bloodbath_per_second,
                $r.bloodbath_dot_dps,
                $r.bloodbath_ticks_per_second,
                $r.wounds_dps,
                $r.wounds_effective_ticks_per_second,
            ];
            assert_eq!(data.len() + 5, COMMON.split(',').count());
            let csv = data.map(|x| x.to_string()).join(",");
            format!("{},ok,{csv}", prefix($i))
        }};
    }
    match mode.as_deref() {
        Some("matrix") => {
            assert!(args.next().is_none());
            let header = format!("{COMMON},states,links,residual");
            println!("{header}");
            let mut reference = None;
            for (i, build) in variants.iter().enumerate() {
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
                        let data =
                            fields!(i, r, 100. * (r.dps / base - 1.), r.power.procs_per_second);
                        println!("{data},{},{},{}", r.states, r.transitions, r.residual);
                    }
                    Err(Failure::Chain(
                        e @ (markov::Error::TooManyStates
                        | markov::Error::NonUniqueOrIllConditioned),
                    )) if i == 1 => {
                        let empty = ",".repeat(header.split(',').count() - 5);
                        println!("{},{e:?}{empty}", prefix(i));
                    }
                    Err(e) => panic!("Odyn {i}: {e:?}"),
                }
            }
        }
        Some(mode @ ("sample" | "adaptive" | "timing")) => {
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
            let mut models = Storm::prepare_many(&candidates, workers).unwrap();
            if timing {
                let delayed = models.pop().unwrap().with_odyn_table_delays().unwrap();
                models.push(delayed);
            }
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
            let header = if timing {
                COMMON.replace(",odyn,", ",timing,")
            } else {
                COMMON.to_owned()
            };
            println!("{header},odyn_carry_per_s,odyn_cooldown_carry_per_s,berserk_carry_per_s,bath_carry_per_s,wounds_carry_per_s,se,gain_se_pp,steps,seed,groups,warmup,cycles,bins");
            for (i, r) in rows.iter().enumerate() {
                let (gain, se) = if i == 0 {
                    (0., 0.)
                } else {
                    (gains[0].percent, gains[0].standard_error_pp)
                };
                let data = fields!(i, r, gain, r.power_procs_per_second);
                println!(
                    "{data},{},{},{},{},{},{},{se},{},{seed},{batches},{warmup},{cycles},{bins}",
                    r.odyn_carry_per_second,
                    r.odyn_cooldown_carry_per_second,
                    r.berserk_carry_per_second,
                    r.bloodbath_carry_per_second,
                    r.wounds_carry_per_second,
                    r.standard_error,
                    r.steps
                );
            }
        }
        _ => panic!("expected matrix, sample, adaptive or timing"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn delaying_only_impacts_cannot_change_proc_or_action_frequencies() {
        let ranks = selection("extended");
        let build = control(&ranks, 0);
        let prepare = |fury: &retail_formulas::fury::Fury| {
            fury.prepare_hybrid_storm(
                "blood_elf",
                &GEAR,
                true,
                [&MAIN, &OFF],
                Armor::RAID_81.into(),
                Resolution {
                    rage: Grid::Exact,
                    weapon_bins: 24,
                },
            )
            .unwrap()
        };
        assert!(prepare(&control(&ranks, ODYN))
            .with_odyn_table_delays()
            .is_err());
        let models = [
            prepare(&build),
            prepare(&build).with_odyn_table_delays().unwrap(),
        ];
        let budget = Budget {
            seed: 315821,
            batches: 4,
            warmup: 2,
            cycles: 12,
        };
        let (r, gains) = Storm::compare(&models, budget, 2).unwrap();
        let a = r[0];
        let b = r[1];
        assert_eq!(a.steps, b.steps);
        assert_eq!(a.generated, b.generated);
        assert_eq!(a.spent, b.spent);
        assert_eq!(a.odyn_per_second, b.odyn_per_second);
        assert_eq!(a.berserker, b.berserker);
        assert_eq!(a.lightning_dps, b.lightning_dps);
        assert_eq!(a.wounds_dps, b.wounds_dps);
        assert_eq!(a.bloodbath_dot_dps, b.bloodbath_dot_dps);
        assert_eq!(a.sudden_death_per_second, b.sudden_death_per_second);
        assert_ne!(a.odyn_dps, b.odyn_dps);
        assert!(gains[0].standard_error_pp > 0.);
        let rest = |v: retail_formulas::fury::rotation::hybrid::Estimate| {
            v.dps - v.odyn_dps - v.odyn_dot_dps
        };
        assert!((rest(a) - rest(b)).abs() < 1e-8);
        // A reused zero-difference calculation would silently miss the
        // change to both hand impact time and bleed start.
        assert_eq!(b, models[1].estimate(budget, 1).unwrap());
    }

    #[test]
    fn only_odyn_differs_within_each_level_81_pair() {
        for profile in ["lattice", "compact", "proc", "extended"] {
            let ranks = selection(profile);
            let mut expected = elkardia::entries(
                matches!(profile, "proc" | "extended"),
                &[112281, 119139, 134032, 137004, 137003, 137002, 136451],
            );
            match profile {
                "lattice" => expected
                    .retain(|&(id, _)| [112261, 112265, 112277, 117400, 117402].contains(&id)),
                "extended" => (),
                _ => expected.retain(|&(id, _)| id != 136451),
            }
            assert_eq!(
                ranks
                    .iter()
                    .copied()
                    .filter(|&(id, _)| id != ODYN)
                    .collect::<Vec<_>>(),
                expected
            );
            for omit in [0, ODYN] {
                assert_eq!(control(&ranks, omit).level(), 81);
            }
        }
    }
}
