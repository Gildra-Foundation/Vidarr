//! Hold the actor, stat-only purchases and sampling seed fixed while changing
//! the number of workers, hero tree and whether the whole market is retained.
use retail_formulas::{
    fury::{
        plate::{self, Slots},
        priority::Branch,
        profile::Control,
        rotation::hybrid::{Comparison, SlayerTiming},
    },
    selection::pairs::Offer,
};
use std::fmt::Write as _;

const CASES: &str =
    include_str!("../../../docs/gildra-engine/fury-rotation/hybrid/graph-cases/cases.tsv");
const EXTRA: &str =
    include_str!("../../../docs/gildra-engine/fury-rotation/hybrid/rank-paths/cases.tsv");

fn switch(source: &str, cases: &str, case: &str) -> String {
    let code = cases
        .lines()
        .find_map(|s| {
            let [name, _, valid, talents, _] =
                s.split('\t').collect::<Vec<_>>().try_into().unwrap();
            (name == case && valid == "1").then_some(talents)
        })
        .unwrap();
    let line = source.lines().find(|s| s.starts_with("talents=")).unwrap();
    source.replacen(line, &format!("talents={code}"), 1)
}

fn slots() -> Slots {
    let item = |lot, stats| Offer {
        lot,
        price: lot,
        stats,
    };
    [
        vec![
            item(1, [159, 245, 50, 0, 115, 0]),
            item(2, [154, 245, 0, 49, 115, 0]),
        ],
        vec![
            item(3, [163, 313, 110, 0, 55, 0]),
            item(4, [174, 315, 0, 100, 0, 65]),
        ],
    ]
}

#[test]
#[cfg_attr(debug_assertions, ignore = "use release for six full market checks")]
fn shortlist_scores_match_the_same_carts_in_full_controls() {
    let mut report = String::from(
        "control\tbranch\tseed\tgroups\tid\thead\tchest\tprediction\tdps\tse\tgain_pct\tse_pp\n",
    );
    for (control, source) in [
        (Control::Elkardia, include_str!("../../fury-poc/hero.simc")),
        (
            Control::Mid1,
            include_str!("../../fury-poc/inputs/MID1.simc"),
        ),
        (
            Control::Mid2,
            include_str!("../../fury-poc/inputs/MID2.simc"),
        ),
    ] {
        let (original, other, alternate) = if control == Control::Elkardia {
            (
                Branch::Thane,
                Branch::Slayer,
                switch(source, CASES, "branch-81"),
            )
        } else {
            (
                Branch::Slayer,
                Branch::Thane,
                switch(source, EXTRA, "Thane-112285-1"),
            )
        };
        for (branch, text) in [(original, source), (other, alternate.as_str())] {
            assert_eq!(Control::identify(text), Some(control));
            let actor = control.load_static(text).unwrap();
            assert_eq!(actor.branch(), branch);
            let with_runes = control == Control::Mid2;
            assert_eq!(
                actor.excluded_omnium().len(),
                if with_runes { 5 } else { 0 }
            );
            for run in [plate::streamed, plate::exhaustive] {
                assert_eq!(
                    run(&actor, slots(), 6, 1).err(),
                    with_runes.then_some(plate::Error::UnsupportedProfile)
                );
            }
            let full = plate::exhaustive_stat_only(&actor, slots(), 6, 1).unwrap();
            assert_eq!((full.unique, full.feasible), (9, 9));
            let short = plate::streamed_stat_only(&actor, slots(), 6, 4).unwrap();
            let screen = short.screen().unwrap();
            let frozen: Vec<_> = screen.predictions().map(|(i, _)| short.id(i)).collect();
            assert_eq!(frozen.len(), 5);
            let config = Comparison {
                branch,
                timing: SlayerTiming::M70,
                duration_us: 120_000_000,
                seed: 637401,
                groups: 32,
                workers: 4,
                batch_size: 6,
            };
            let check = screen.verify_paired(config, 2.).unwrap();
            let all = Comparison {
                workers: 1,
                ..config
            }
            .compare(&full.candidates())
            .unwrap();
            assert_eq!(all.len(), 9);
            assert_eq!(check.ranking().len(), 6);
            for row in check.ranking() {
                let local = row.standing.index;
                let id = short.id(local);
                assert!(id == 0 || frozen.contains(&id));
                assert_eq!(short.cart(local), full.cart(id));
                assert_eq!(row.score, all[id]);
                assert_eq!(short.id(row.against_pick.unwrap().0), frozen[0]);
            }
            for (id, score) in all.into_iter().enumerate() {
                let [head, chest] = full.cart(id).lots;
                let prediction = frozen.iter().position(|&i| i == id).map_or(0, |i| i + 1);
                writeln!(report,"{control:?}\t{branch:?}\t{}\t{}\t{id}\t{head}\t{chest}\t{prediction}\t{}\t{}\t{}\t{}",config.seed,config.groups,score.dps,score.standard_error,score.gain.percent,score.gain.standard_error_pp).unwrap();
            }
        }
    }
    assert_eq!(report.lines().count(), 55);
    if let Some(path) = std::env::var_os("VIDARR_PROFILE_PLATE") {
        std::fs::write(path, report).unwrap();
    }
}
