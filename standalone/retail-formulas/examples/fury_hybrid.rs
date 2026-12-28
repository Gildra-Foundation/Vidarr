//! Eight fixed Thane controls. No file input or simulator dependency.
//! Arguments: workers, seed, batches, discarded renewals, measured renewals.
//! Append --case=0 through --case=7 to benchmark a single variant.
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        equipped::ItemStats,
        rotation::{
            hybrid::{Budget, Estimate, Storm},
            Grid, Target,
        },
        Fury,
    },
    stock::Weapon,
};

fn prepare(high: bool, health: u8, power: bool, extra: &[(u32, u8)]) -> Result<Storm, Failure> {
    let mut entries = vec![
        (112182, 1),
        (112216, 1),
        (112261, 1),
        (112265, 1),
        (112259, 1),
        (112277, 1),
        (112268, 1),
        (112299, 2),
        (112255, 1),
        (112272, 1),
        (119112, 1),
        (117402, 1),
        (117382, 1),
        (117394, 1),
        (112285, 1),
        (112205, 1),
        (117400, 1),
        (117413, 1),
        (117389, 1),
    ];
    if power {
        entries.push((117404, 1));
    }
    entries.extend_from_slice(extra);
    let weapon = |min: f64, max: f64| Weapon {
        min,
        max,
        speed: 3.6,
        dps: (min + max) / 2. / 3.6,
    };
    let (race, strength, ratings, main, off) = if high {
        (
            "dwarf",
            2100.,
            [1000., 1170., 1000., 260.],
            weapon(450., 630.),
            weapon(360., 504.),
        )
    } else {
        (
            "pandaren",
            1300.,
            [600., 1000., 1000., 100.],
            weapon(300., 420.),
            weapon(270., 378.),
        )
    };
    let gear = ItemStats {
        strength,
        ratings,
        ..Default::default()
    };
    let target = Target {
        armor: Armor::RAID_90,
        health_pct: f64::from(health),
    };
    Fury::new(&entries)?.prepare_hybrid_storm(
        race,
        &[gear],
        false,
        [&main, &off],
        target,
        Grid::Five,
    )
}

fn row(i: usize, r: Estimate, budget: Budget) -> String {
    let health = if i < 4 { 100 } else { 15 };
    let high = i & 2 != 0;
    let profile = if high { "high" } else { "low" };
    let power = i & 1;
    let Budget {
        seed,
        batches,
        warmup,
        cycles,
    } = budget;
    format!(
        "{health},{profile},{power},{seed},{batches},{warmup},{cycles},{:.9},{:.9},{:.9},{:.12},{:.12},{:.12},{:.12},{:.12},{:.12},{:.12},{}",
        r.dps, r.standard_error, r.lightning_dps, r.avatar_uptime, r.power_procs_per_second,
        r.storm_procs_per_second, r.generated, r.refunded, r.spent, r.wasted, r.steps
    )
}

fn run(workers: usize, budget: Budget, case: Option<usize>) -> Vec<String> {
    let ids = case.map_or(0..8, |i| i..i + 1);
    let models: Vec<_> = ids
        .clone()
        .map(|i| prepare(i & 2 != 0, if i < 4 { 100 } else { 15 }, i & 1 != 0, &[]).unwrap())
        .collect();
    let estimates = Storm::estimate_many(&models, budget, workers).unwrap();
    ids.zip(estimates).map(|(i, r)| row(i, r, budget)).collect()
}

fn main() {
    let mut args = std::env::args().skip(1);
    let mut param = |default: &str| args.next().unwrap_or_else(|| default.to_owned());
    let workers = param("1").parse().unwrap();
    let budget = Budget {
        seed: param("908173").parse().unwrap(),
        batches: param("32").parse().unwrap(),
        warmup: param("4").parse().unwrap(),
        cycles: param("64").parse().unwrap(),
    };
    let case = args.next().map(|arg| {
        arg.strip_prefix("--case=")
            .expect("expected --case=N")
            .parse::<usize>()
            .unwrap()
    });
    assert!(
        args.next().is_none() && (1..=8).contains(&workers) && case.is_none_or(|i| i < 8),
        "usage: fury_hybrid [workers seed batches warmup cycles [--case=0..7]]"
    );
    let output = run(workers, budget, case);
    println!("health,profile,power,seed,batches,warmup,cycles,dps,se,lightning_dps,avatar_uptime,power_procs_per_s,storm_procs_per_s,generated,refunded,spent,wasted,steps");
    for row in output {
        println!("{row}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const TINY: Budget = Budget {
        seed: 1,
        batches: 2,
        warmup: 1,
        cycles: 1,
    };

    fn estimate(
        high: bool,
        health: u8,
        power: bool,
        budget: Budget,
        extra: &[(u32, u8)],
    ) -> Result<Estimate, Failure> {
        prepare(high, health, power, extra)?.estimate(budget, 1)
    }

    #[test]
    fn workers_change_neither_the_results_nor_their_order() {
        let rows = run(1, TINY, None);
        assert_eq!(rows, run(4, TINY, None));
        assert_eq!(rows[5..6], run(8, TINY, Some(5)));
        let model = prepare(false, 15, true, &[]).unwrap();
        assert_eq!(rows[5], row(5, model.estimate(TINY, 2).unwrap(), TINY));
        assert!(model.estimate(TINY, 0).is_err());
        assert!(Storm::estimate_many(&[], TINY, 4).unwrap().is_empty());
        assert_ne!(
            estimate(false, 100, true, TINY, &[]).unwrap().dps,
            estimate(false, 100, true, Budget { seed: 2, ..TINY }, &[])
                .unwrap()
                .dps
        );
        let off = estimate(false, 100, false, TINY, &[]).unwrap();
        let on = estimate(false, 100, true, TINY, &[]).unwrap();
        assert_eq!(off.power_procs_per_second, 0.);
        assert!(on.power_procs_per_second > 0. && on.storm_procs_per_second > 0.);
        assert!(on.dps > on.lightning_dps && on.lightning_dps > 0.);
        assert!(on.avatar_uptime > 0. && on.avatar_uptime < 1.);
    }

    #[test]
    fn comparisons_reuse_the_same_ordered_batches_for_each_contrast() {
        let models = [true, false, true].map(|power| prepare(false, 100, power, &[]).unwrap());
        let budget = Budget { batches: 9, ..TINY };
        let (rows, gains) = Storm::compare(&models, budget, 1).unwrap();
        assert_eq!(rows, Storm::estimate_many(&models, budget, 2).unwrap());
        assert_eq!(
            (rows.clone(), gains.clone()),
            Storm::compare(&models, budget, 4).unwrap()
        );
        assert_eq!(gains.len(), 2);
        assert!((gains[0].percent - 100. * (rows[1].dps / rows[0].dps - 1.)).abs() < 1e-12);
        assert_eq!(gains[1].percent, 0.);
        assert!(gains[1].standard_error_pp < 1e-12 && gains[1].unpaired_error_pp > 0.);
        assert!(Storm::compare(&models[..1], budget, 2).is_err());
    }

    #[test]
    fn revaluing_bolts_preserves_both_aura_states_and_the_paired_contrast() {
        for health in [15, 100] {
            for extra in [vec![], vec![(136068, 1), (136070, 1)]] {
                let mut conductive = extra.clone();
                conductive.push((136069, 1));
                let mut models = [
                    prepare(false, health, true, &extra).unwrap(),
                    prepare(true, health, true, &extra).unwrap(),
                    prepare(false, health, true, &conductive).unwrap(),
                    prepare(false, health, false, &conductive).unwrap(),
                ];
                for _ in 0..2 {
                    let (rows, gains) = Storm::compare(&models, TINY, 2).unwrap();
                    for (i, model) in models.iter().enumerate() {
                        let alone = model.estimate(TINY, 1).unwrap();
                        let r = rows[i];
                        assert!((r.dps - alone.dps).abs() < 1e-10 * alone.dps);
                        assert!(
                            (r.lightning_dps - alone.lightning_dps).abs()
                                < 1e-10 * alone.lightning_dps
                        );
                        assert!((r.standard_error - alone.standard_error).abs() < 1e-8);
                        assert_eq!(r.steps, alone.steps);
                        assert_eq!(r.power_procs_per_second, alone.power_procs_per_second);
                        assert_eq!(r.avatar_uptime, alone.avatar_uptime);
                        if i > 0 {
                            assert!(
                                (gains[i - 1].percent - 100. * (alone.dps / rows[0].dps - 1.))
                                    .abs()
                                    < 1e-10
                            );
                        }
                    }
                    models.swap(0, 2);
                }
            }
        }
    }

    #[test]
    fn unsupported_combinations_and_unusable_budgets_are_errors() {
        assert_eq!(
            estimate(false, 100, true, TINY, &[(112281, 1)]).unwrap_err(),
            Failure::UnsupportedTalent(112281)
        );
        for b in [
            Budget { batches: 1, ..TINY },
            Budget { cycles: 0, ..TINY },
            Budget { warmup: 0, ..TINY },
            Budget {
                cycles: usize::MAX,
                ..TINY
            },
            Budget {
                cycles: u32::MAX as usize - 1,
                ..TINY
            },
        ] {
            assert!(estimate(false, 100, true, b, &[]).is_err());
        }
    }
}

#[test]
fn surge_and_capacitance_share_blast_bolts_and_the_original_aura_clock() {
    let budget = Budget {
        seed: 382,
        batches: 4,
        warmup: 2,
        cycles: 12,
    };
    for health in [15, 100] {
        let models = [
            vec![],
            vec![(136070, 1)],
            vec![(136068, 1)],
            vec![(136068, 1), (136070, 1)],
        ]
        .map(|extra| prepare(false, health, true, &extra).unwrap());
        let rows = Storm::estimate_many(&models, budget, 3).unwrap();
        for (i, r) in rows.iter().enumerate() {
            assert_eq!(r.extensions_per_second > 0., i >= 2);
            assert!(r.extensions_per_second <= r.blast_per_second);
            assert!(r.storm_procs_per_second > 0. && r.power_procs_per_second > 0.);
            // Each manual cast adds 20s, each background proc adds 4s,
            // each extension 2s. A block can end up to two GCDs late.
            let manual =
                r.avatar_uptime - 4. * r.storm_procs_per_second - 2. * r.extensions_per_second;
            assert!((manual - 20. / 90.).abs() < 0.02, "{r:?}");
        }
        let thunder = |r: &Estimate| r.clap_per_second + r.blast_per_second;
        assert!(thunder(&rows[3]) > thunder(&rows[2]));
        assert!(rows[3].avatar_uptime > rows[1].avatar_uptime);
    }
}
