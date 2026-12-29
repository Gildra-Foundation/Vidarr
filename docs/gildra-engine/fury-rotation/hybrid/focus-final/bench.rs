//! Compare the actual final reducer on two overlapping synthetic lists.
use retail_formulas::{
    fury::{
        profile::Control,
        rotation::hybrid::{Comparison, Equipment, GearCheck, GearScreen, SlayerTiming},
    },
    selection::rounds::Plan,
};
use std::io::{self, Write};

fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let workers = std::env::args().nth(2).unwrap().parse().unwrap();
    let n = 8;
    let last = 192;
    let plan = Plan::new(n, Some(last))
        .unwrap()
        .with_final_focus()
        .unwrap();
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
        let stats = [
            (1., 0.),
            (2., 0.),
            (3., 0.),
            (5., 0.),
            (8., 0.),
            (13., 0.),
            (120., 19.),
            (120., 21.),
        ]
        .map(|(strength, crit)| {
            let mut item = base.items[0];
            item.strength += strength;
            item.ratings[0] += crit;
            item.ratings[1] += 40. - crit;
            [item]
        });
        let lists = [
            [stats[0], stats[1], stats[6], stats[2], stats[7]],
            [stats[7], stats[3], stats[4], stats[6], stats[5]],
        ];
        let branch = actor.branch();
        let config = Comparison {
            branch,
            timing: SlayerTiming::M70,
            duration_us: 120_000_000,
            seed: 55_701,
            groups: n,
            workers,
            batch_size: 8,
        };
        let screens = lists.each_ref().map(|list| {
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
        assert_eq!(unique, 9);
        let print = |checks: &[GearCheck<'_>]| {
            for (i, c) in checks.iter().enumerate() {
                for r in c.ranking() {
                    let pair = r.against_leader.unwrap();
                    let pick = r.against_pick.unwrap();
                    println!(
                        "{branch:?} {i} {} {} {} {} {} {} {} {} {} {} {} {} {}",
                        c.seed(),
                        c.groups(),
                        r.standing.index,
                        r.score.dps,
                        r.score.standard_error,
                        r.score.gain.percent,
                        r.score.gain.standard_error_pp,
                        pair.leader,
                        pair.delta_dps,
                        pair.standard_error,
                        pick.0,
                        pick.1.percent,
                        pick.1.standard_error_pp
                    );
                }
            }
            io::stdout().flush().unwrap();
        };
        print(&initial);
        let jobs = initial.into_iter().zip([2 * n, 4 * n]).collect();
        let (mut pending, count, work) = GearCheck::confirm_prefixes(jobs, workers).unwrap();
        assert_eq!((count, work), (9, 6 * 4 * n + 3 * 2 * n));
        print(&pending);
        match mode.as_str() {
            "focus" => {
                pending = pending
                    .into_iter()
                    .map(|c| c.focus_final(plan).unwrap())
                    .collect()
            }
            "all" => {}
            _ => panic!(),
        }
        for (i, s) in pending.iter().enumerate() {
            println!(
                "{branch:?} {i} retain {:?}",
                s.finalist_indices().collect::<Vec<_>>()
            );
        }
        io::stdout().flush().unwrap();
        let (results, unique, cost) =
            GearCheck::confirm_aligned(pending, n, last, workers).unwrap();
        println!("{branch:?} work {unique} {cost}");
        print(&results);
    }
}
