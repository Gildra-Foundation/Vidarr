//! Pinned and alternate equipment with the same seeds on both revisions.
use retail_formulas::fury::{
    priority::Branch,
    profile::{Control, Piece},
    rotation::hybrid::{Comparison, SlayerTiming},
};
use std::sync::atomic::Ordering;

fn main() {
    let workers = std::env::args().nth(1).unwrap().parse().unwrap();
    println!("profile,gear,seed,groups,dps,se,raging_blow,crushing_blow");
    for (profile, pinned, equipped) in [
        (
            Control::Elkardia,
            include_str!("../../../../../standalone/fury-poc/hero.simc"),
            include_str!("../equipped-market/hero.simc"),
        ),
        (
            Control::Mid1,
            include_str!("../../../../../standalone/fury-poc/inputs/MID1.simc"),
            include_str!("../equipped-market/MID1.simc"),
        ),
        (
            Control::Mid2,
            include_str!("../../../../../standalone/fury-poc/inputs/MID2.simc"),
            include_str!("../equipped-market/MID2.simc"),
        ),
    ] {
        for (gear, source, seed, control) in [
            ("pinned", pinned, 634577, 7458831),
            ("equipped", equipped, 921753, 11855249),
        ] {
            let actor = profile
                .prepare_profile(source)
                .unwrap()
                .resolve(|slot, id| {
                    let stats = match (slot, id) {
                        ("head", "variant/us-20261225/1151/1859362742") => [17, 42, 0, 0, 21, 12],
                        ("chest", "variant/us-20261225/1151/1860918173") => [9, 32, 0, 10, 8, 0],
                        _ => return None,
                    };
                    Some(Piece {
                        stats,
                        weapon: None,
                    })
                })
                .unwrap();
            assert_eq!(
                actor.branch(),
                if profile == Control::Elkardia {
                    Branch::Thane
                } else {
                    Branch::Slayer
                }
            );
            assert_eq!(
                actor.excluded_omnium().len(),
                if profile == Control::Mid2 { 5 } else { 0 }
            );
            for (s, n) in [(seed, 4096), (control, 4096)]
                .into_iter()
                .chain((0..16).map(|i| (1270039 + 1039 * i, 256)))
            {
                let config = Comparison {
                    branch: actor.branch(),
                    timing: SlayerTiming::M70,
                    duration_us: 120_000_000,
                    seed: s,
                    groups: n,
                    workers,
                    batch_size: 32,
                };
                let score = config.compare(&[actor.candidate()]).unwrap()[0];
                let [rb, cb] = retail_formulas::AT_RECHARGE
                    .each_ref()
                    .map(|n| n.swap(0, Ordering::Relaxed));
                println!(
                    "{profile:?},{gear},{s},{n},{},{},{rb},{cb}",
                    score.dps, score.standard_error
                );
            }
        }
    }
}
