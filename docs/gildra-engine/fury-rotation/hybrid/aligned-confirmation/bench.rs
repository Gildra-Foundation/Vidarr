//! Exercise the real Thane and Slayer kernels on overlapping synthetic lists.
//! No market input, no DPS calibration and no external execution.
use retail_formulas::fury::{
    profile::Control,
    rotation::hybrid::{Comparison, Equipment, GearCheck, GearScreen, SlayerTiming},
};
use std::io::{self, Write};

fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let workers = std::env::args().nth(2).unwrap().parse().unwrap();
    let n = 8;
    let groups = 128;
    for (profile, source) in [
        (
            Control::Elkardia,
            include_str!("../../../../../standalone/fury-poc/hero.simc"),
        ),
        (
            Control::Mid1,
            include_str!("../../../../../standalone/fury-poc/inputs/MID1.simc"),
        ),
    ] {
        let actor = profile.load_static(source).unwrap();
        assert!(actor.excluded_omnium().is_empty());
        let base = actor.candidate();
        let stats = [1., 2., 3., 5., 8., 13., 21.].map(|d| {
            let mut item = base.items[0];
            item.strength += d;
            item.ratings[1] += d;
            [item]
        });
        let lists = [&stats[..5], &stats[1..6], &stats[2..]];
        let branch = actor.branch();
        let config = Comparison {
            branch,
            timing: SlayerTiming::M70,
            duration_us: 120_000_000,
            seed: 55_701,
            groups: n,
            workers,
            batch_size: 7,
        };
        let screens = lists.map(|list| {
            base.screen_gear(list, workers, |items| {
                Ok(Equipment {
                    items,
                    full_plate: true,
                    weapons: base.weapons,
                })
            })
            .unwrap()
        });
        for (i, s) in screens.iter().enumerate() {
            println!(
                "{branch:?} {i} frozen {:?}",
                s.predictions().collect::<Vec<_>>()
            );
        }
        io::stdout().flush().unwrap();
        let (initial, unique) = GearScreen::verify_many(screens.into(), config, 2.).unwrap();
        assert_eq!(unique, 8);
        let checks = initial.into_iter().zip([2 * n, 4 * n, 2 * n]).collect();
        let (pending, count, work) = GearCheck::confirm_prefixes(checks, workers).unwrap();
        assert_eq!((count, work), (8, 6 * 4 * n + 2 * 2 * n));
        let results = match mode.as_str() {
            "joint" => {
                let (v, count, work) =
                    GearCheck::confirm_aligned(pending, n, groups, workers).unwrap();
                assert_eq!((count, work), (8, 8 * groups));
                v
            }
            "separate" => pending
                .into_iter()
                .map(|one| {
                    let (mut v, count, work) =
                        GearCheck::confirm_aligned(vec![one], n, groups, workers).unwrap();
                    assert_eq!((count, work), (6, 6 * groups));
                    v.pop().unwrap()
                })
                .collect(),
            _ => panic!(),
        };
        for (i, c) in results.iter().enumerate() {
            for row in c.ranking() {
                let score = row.score;
                let pair = row.against_leader.unwrap();
                println!(
                    "{branch:?} {i} {} {} {} {} {} {} {} {} {} {}",
                    c.seed(),
                    c.groups(),
                    row.standing.index,
                    score.dps,
                    score.standard_error,
                    score.gain.percent,
                    score.gain.standard_error_pp,
                    pair.leader,
                    pair.delta_dps,
                    pair.standard_error
                );
            }
        }
    }
}
