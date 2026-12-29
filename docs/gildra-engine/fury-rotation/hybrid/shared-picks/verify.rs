//! Static controls, six overlapping shortlists per actor, identical draws.
use retail_formulas::fury::{
    profile::Control,
    rotation::hybrid::{Comparison, Equipment, GearScreen, SlayerTiming},
};
use std::io::Write;

fn main() {
    let args: Vec<_> = std::env::args().collect();
    let workers: usize = args[2].parse().unwrap();
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    writeln!(out,"actor\tmarket\trank\tindex\tvector\tpick\tcontender\tunresolved\tdps\tse\tgain_pct\tse_pp\tunpaired_pp\tpick_gain_pct\tpick_se_pp\tpick_unpaired_pp").unwrap();
    for (actor, text) in [
        (
            Control::Elkardia,
            include_str!("../../../../../standalone/fury-poc/hero.simc"),
        ),
        (
            Control::Mid1,
            include_str!("../../../../../standalone/fury-poc/inputs/MID1.simc"),
        ),
        (
            Control::Mid2,
            include_str!("../../../../../standalone/fury-poc/inputs/MID2.simc"),
        ),
    ] {
        let p = actor.load_static(text).unwrap();
        assert_eq!(
            p.excluded_omnium().len(),
            if actor == Control::Mid2 { 5 } else { 0 }
        );
        let c = p.candidate();
        let indices: [[u32; 5]; 6] = [
            [1, 2, 3, 4, 5],
            [2, 4, 5, 6, 7],
            [4, 3, 5, 2, 8],
            [7, 5, 1, 2, 3],
            [0, 1, 2, 3, 4],
            [4, 5, 1, 2, 3],
        ];
        let offers = indices.map(|list| {
            list.map(|id| {
                let mut item = c.items[0];
                item.strength += f64::from(id * 3);
                item.ratings[id as usize % 4] += f64::from(id);
                [item]
            })
        });
        let screens = offers
            .iter()
            .map(|options| {
                c.screen_gear(options, workers, |items| {
                    Ok(Equipment {
                        items,
                        full_plate: c.full_plate,
                        weapons: c.weapons,
                    })
                })
                .unwrap()
            })
            .collect::<Vec<_>>();
        let picks = screens
            .iter()
            .map(|s| s.predictions().next().unwrap().0)
            .collect::<Vec<_>>();
        assert_eq!(picks, [5, 5, 5, 1, 5, 2]);
        let config = Comparison {
            branch: p.branch(),
            timing: SlayerTiming::M70,
            duration_us: 120_000_000,
            seed: 859801,
            groups: 128,
            workers,
            batch_size: 30,
        };
        let checks = match args[1].as_str() {
            "shared" => {
                let (checks, n) = GearScreen::verify_many(screens, config, 2.).unwrap();
                assert_eq!(n, 9);
                checks
            }
            "separate" => screens
                .into_iter()
                .map(|s| s.verify_paired(config, 2.).unwrap())
                .collect(),
            _ => panic!("mode"),
        };
        assert_eq!(checks.len(), 6);
        for (market, check) in checks.iter().enumerate() {
            assert_eq!(check.ranking().len(), 6);
            for (rank, row) in check.ranking().iter().enumerate() {
                let (pick, gain) = row.against_pick.unwrap();
                assert_eq!(pick, picks[market]);
                let idx = row.standing.index;
                let id = idx.checked_sub(1).map_or(0, |i| indices[market][i]);
                let s = row.score;
                writeln!(out,"{actor:?}\t{market}\t{}\t{idx}\t{id}\t{pick}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}", rank+1,row.standing.contender,check.unresolved(),s.dps,s.standard_error,s.gain.percent,s.gain.standard_error_pp,s.gain.unpaired_error_pp,gain.percent,gain.standard_error_pp,gain.unpaired_error_pp).unwrap();
            }
        }
    }
}
