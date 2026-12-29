//! Inventory each exact rank separately on both hero lists. A legal
//! allocation and a finite score do not certify its damage coefficients.
use retail_formulas::{
    fury::{
        profile::Control,
        rotation::hybrid::{Comparison, SlayerTiming},
        tree,
    },
    TALENTS,
};
use std::collections::BTreeSet;
use std::fmt::Write as _;

const PREVIOUS: &str =
    include_str!("../../../docs/gildra-engine/fury-rotation/hybrid/graph-cases/cases.tsv");
const EXTRA: &str =
    include_str!("../../../docs/gildra-engine/fury-rotation/hybrid/rank-paths/cases.tsv");
const PROFILES: [(Control, &str); 2] = [
    (
        Control::Mid1,
        include_str!("../../fury-poc/inputs/MID1.simc"),
    ),
    (
        Control::Mid2,
        include_str!("../../fury-poc/inputs/MID2.simc"),
    ),
];

type Rank = (u16, u32, u8);

fn catalog() -> BTreeSet<Rank> {
    let mut keys = BTreeSet::new();
    for t in TALENTS
        .iter()
        .filter(|t| t.specs.contains(&72) && matches!(t.tree, 1..=3))
    {
        for hero in [60, 61] {
            if t.hero == 0 || t.hero == hero {
                for r in 1..=t.ranks {
                    assert!(keys.insert((hero, t.entry, r)));
                }
            }
        }
    }
    assert_eq!(keys.len(), 229);
    keys
}

fn exports(tsv: &str) -> impl Iterator<Item = (&str, u8, &str)> {
    tsv.lines().skip(1).filter_map(|row| {
        let [name, level, legal, code, _] = row.split('\t').collect::<Vec<_>>().try_into().unwrap();
        (legal == "1").then(|| (name, level.parse().unwrap(), code))
    })
}

fn active(c: &tree::Checked) -> impl Iterator<Item = Rank> + '_ {
    c.selected
        .active
        .iter()
        .filter(|v| v.talent().tree != 4)
        .map(|v| (c.hero, v.talent().entry, v.rank()))
}

fn prior() -> BTreeSet<Rank> {
    let mut covered = BTreeSet::new();
    for (_, level, code) in exports(PREVIOUS) {
        covered.extend(active(&tree::decode(code, level).unwrap()));
    }
    assert_eq!(covered.len(), 204);
    covered
}

#[test]
fn each_new_export_targets_an_exact_missing_rank_on_its_own_list() {
    let all = catalog();
    let covered = prior();
    let mut missing = all.difference(&covered).copied().collect::<BTreeSet<_>>();
    let mut unique = BTreeSet::new();
    for (name, level, code) in exports(EXTRA) {
        assert_eq!(level, 90);
        let c = tree::decode(code, level).unwrap();
        assert_eq!(c.spent, c.limit, "{name}");
        let [branch, id, rank] = name.split('-').collect::<Vec<_>>().try_into().unwrap();
        let hero = match branch {
            "Thane" => 61,
            "Slayer" => 60,
            _ => panic!("{name}"),
        };
        let key = (hero, id.parse().unwrap(), rank.parse().unwrap());
        assert!(active(&c).any(|x| x == key), "{name}");
        assert!(missing.remove(&key), "{name}");
        assert!(unique.insert(code), "{name}");
    }
    assert!(missing.is_empty(), "{missing:?}");
}

#[test]
#[cfg_attr(debug_assertions, ignore = "use release for the two profile sweeps")]
fn new_full_allocations_score_on_both_mid_profiles() {
    let mut report = String::from("control\tcase\tseed\tgroups\tdps\tse\n");
    let mut failures = Vec::new();
    for (control, text) in PROFILES {
        let old = text
            .lines()
            .find(|line| line.starts_with("talents="))
            .unwrap();
        let mut covered = prior();
        for (name, level, code) in exports(EXTRA) {
            let input = text.replacen(old, &format!("talents={code}"), 1);
            let p = match control.load_static(&input) {
                Ok(p) => p,
                Err(why) => {
                    failures.push(format!("{control:?} {name} load {why:?}"));
                    continue;
                }
            };
            assert_eq!(
                p.excluded_omnium().len(),
                if control == Control::Mid2 { 5 } else { 0 }
            );
            let seed = 733201;
            let groups = 256;
            let rank = |workers| {
                Comparison {
                    branch: p.branch(),
                    timing: SlayerTiming::M70,
                    duration_us: 120_000_000,
                    seed,
                    groups,
                    workers,
                    batch_size: 1,
                }
                .rank(&[p.candidate()], 2.)
            };
            let one = match rank(1) {
                Ok(rows) => rows,
                Err(why) => {
                    failures.push(format!("{control:?} {name} score {why:?}"));
                    continue;
                }
            };
            assert_eq!(one, rank(4).unwrap(), "{control:?} {name}");
            let s = one[0].score;
            assert!(
                s.dps.is_finite()
                    && s.dps > 0.
                    && s.standard_error.is_finite()
                    && s.standard_error >= 0.
            );
            let c = tree::decode(code, level).unwrap();
            covered.extend(active(&c));
            writeln!(
                report,
                "{control:?}\t{name}\t{seed}\t{groups}\t{}\t{}",
                s.dps, s.standard_error
            )
            .unwrap();
        }
        let missing: Vec<_> = catalog().difference(&covered).copied().collect();
        if !missing.is_empty() {
            failures.push(format!("{control:?} missing {missing:?}"));
        }
        println!(
            "prior paths plus {control:?} additional paths = {} exact branch ranks",
            covered.len()
        );
    }
    assert!(failures.is_empty(), "{failures:#?}");
    assert_eq!(report.lines().count(), 51);
    if let Some(path) = std::env::var_os("VIDARR_RANK_SCORES") {
        std::fs::write(path, report).unwrap();
    }
}
