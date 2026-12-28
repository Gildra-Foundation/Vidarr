//! Eight fixed Thane controls. No file input or simulator dependency.
//! Arguments: workers, seed, batches, discarded renewals, measured renewals.
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        equipped::ItemStats,
        rotation::{
            hybrid::{Budget, Estimate},
            Grid, Target,
        },
        Fury,
    },
    stock::Weapon,
};

fn estimate(
    high: bool,
    health: u8,
    power: bool,
    budget: Budget,
    extra: &[(u32, u8)],
) -> Result<Estimate, Failure> {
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
    Fury::new(&entries)?.hybrid_storm(
        race,
        &[gear],
        false,
        [&main, &off],
        target,
        Grid::Five,
        budget,
    )
}

fn candidate(i: usize, budget: Budget) -> String {
    let health = if i < 4 { 100 } else { 15 };
    let high = i & 2 != 0;
    let profile = if high { "high" } else { "low" };
    let power = i & 1;
    let r = estimate(high, health, power != 0, budget, &[]).unwrap();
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

fn run(workers: usize, budget: Budget) -> Vec<String> {
    // Interleave independent candidates. Each one reduces its own batches
    // in canonical order, including when the worker count changes.
    let mut output = vec![String::new(); 8];
    std::thread::scope(|scope| {
        let jobs: Vec<_> = (0..workers)
            .map(|worker| {
                scope.spawn(move || {
                    (worker..8)
                        .step_by(workers)
                        .map(|i| (i, candidate(i, budget)))
                        .collect::<Vec<_>>()
                })
            })
            .collect();
        for job in jobs {
            for (i, row) in job.join().unwrap() {
                output[i] = row;
            }
        }
    });
    output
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
    assert!(
        args.next().is_none() && (1..=8).contains(&workers),
        "usage: fury_hybrid [workers seed batches warmup cycles]"
    );
    let output = run(workers, budget);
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

    #[test]
    fn workers_change_neither_the_results_nor_their_order() {
        let rows = run(1, TINY);
        assert_eq!(rows, run(4, TINY));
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
    fn unsupported_combinations_and_unusable_budgets_are_errors() {
        for id in [112281, 136068, 136070] {
            assert_eq!(
                estimate(false, 100, true, TINY, &[(id, 1)]).unwrap_err(),
                Failure::UnsupportedTalent(id)
            );
        }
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
