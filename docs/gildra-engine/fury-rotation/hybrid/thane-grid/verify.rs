//! Two full talent choices, four paired comparisons on each static control.
use retail_formulas::fury::{
    priority::Branch,
    profile::Control,
    rotation::hybrid::{Comparison, Horizon, SlayerTiming},
    tree,
};
use std::collections::{BTreeMap, BTreeSet};

const CASES: &str = include_str!("../rank-paths/cases.tsv");
fn main() {
    let workers = std::env::args().nth(1).unwrap().parse::<usize>().unwrap();
    let mut builds = BTreeMap::new();
    let mut expected = None;
    for line in CASES.lines().skip(1) {
        let f = line.split('\t').collect::<Vec<_>>();
        if !matches!(
            f[0],
            "Thane-112285-1" | "Thane-117382-1" | "Thane-117394-1" | "Thane-118833-1"
        ) {
            continue;
        }
        let c = tree::decode(f[3], 90).unwrap();
        assert_eq!(c.spent, c.limit);
        let mut entries = c
            .selected
            .active
            .iter()
            .map(|s| (s.talent().entry, s.rank()))
            .collect::<BTreeSet<_>>();
        let mut key = [0, 0];
        for (i, pair) in [[112284, 112285], [118833, 117394]].into_iter().enumerate() {
            let active = pair
                .into_iter()
                .filter(|&t| entries.remove(&(t, 1)))
                .collect::<Vec<_>>();
            assert_eq!(active.len(), 1);
            key[i] = active[0];
        }
        for t in [112281, 112205, 117382, 117413] {
            assert!(entries.contains(&(t, 1)));
        }
        assert_eq!(expected.get_or_insert_with(|| entries.clone()), &entries);
        assert!(builds.insert(key, f[3]).is_none());
    }
    assert_eq!(builds.len(), 4);
    let details = std::env::args().nth(2).as_deref() == Some("details");
    if details {
        println!("control\tseed\tgroups\tchoice\tlightning\tdps\tse\tavatar_casts\tavatar_s\tbladestorm_casts\tblast_casts\tclap_casts\tlightning_dps\tblast_dps\tclap_dps\trend_dps");
    } else {
        println!("control\tseed\tgroups\tfixed\tfrom\tto\tbase_dps\tdps\tgain_pct\tse_pp");
    }
    for (control, source) in [
        (
            Control::Mid1,
            include_str!("../../../../../standalone/fury-poc/inputs/MID1.simc"),
        ),
        (
            Control::Mid2,
            include_str!("../../../../../standalone/fury-poc/inputs/MID2.simc"),
        ),
    ] {
        let old = source
            .lines()
            .find(|line| line.starts_with("talents="))
            .unwrap();
        let profiles = builds
            .iter()
            .map(|(&key, code)| {
                let p = control
                    .load_static(&source.replacen(old, &format!("talents={code}"), 1))
                    .unwrap();
                assert_eq!(p.branch(), Branch::Thane);
                assert_eq!(
                    p.excluded_omnium().len(),
                    if control == Control::Mid2 { 5 } else { 0 }
                );
                (key, p)
            })
            .collect::<BTreeMap<_, _>>();
        for (seed, groups) in [(640321, 4096), (8493277, 8192)] {
            let compare = Comparison {
                branch: Branch::Thane,
                timing: SlayerTiming::M70,
                duration_us: 120_000_000,
                seed,
                groups,
                workers,
                batch_size: 3,
            };
            if details {
                let inputs = profiles.values().map(|p| p.candidate()).collect::<Vec<_>>();
                let mut models = Horizon::prepare_thane_variable_charge(&inputs, workers).unwrap();
                for m in &mut models {
                    m.set_variable_timing(compare.timing).unwrap();
                }
                let (forecasts, _) =
                    Horizon::compare(&models, compare.duration_us, seed, groups, workers).unwrap();
                assert_eq!(forecasts.len(), 4);
                for ([choice, lightning], f) in profiles.keys().zip(forecasts) {
                    assert_eq!(f.bladestorm_casts, 0.);
                    assert_eq!(f.avatar_casts > 0., *choice == 112285);
                    println!("{control:?}\t{seed}\t{groups}\t{choice}\t{lightning}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
                        f.dps, f.standard_error, f.avatar_casts, f.avatar_seconds, f.bladestorm_casts,
                        f.blast_casts, f.clap_casts, f.lightning_dps, f.blast_dps, f.clap_dps, f.rend_dps);
                }
                continue;
            }
            let mut observed = BTreeMap::new();
            for (fixed, from, to, change) in [
                (112284, 118833, 117394, 1),
                (112285, 118833, 117394, 1),
                (118833, 112284, 112285, 0),
                (117394, 112284, 112285, 0),
            ] {
                let keys = [from, to].map(|choice| {
                    if change == 1 {
                        [fixed, choice]
                    } else {
                        [choice, fixed]
                    }
                });
                let inputs = keys.map(|k| profiles[&k].candidate());
                let scores = compare.compare(&inputs).unwrap();
                for (key, s) in keys.into_iter().zip(&scores) {
                    if let Some(prior) = observed.insert(key, s.dps) {
                        assert_eq!(prior, s.dps);
                    }
                }
                let (a, b) = (scores[0].dps, scores[1].dps);
                let g = scores[1].gain;
                assert!((g.percent - 100. * (b / a - 1.)).abs() < 1e-8);
                assert!(g.standard_error_pp.is_finite() && g.standard_error_pp > 0.);
                println!(
                    "{control:?}\t{seed}\t{groups}\t{fixed}\t{from}\t{to}\t{a}\t{b}\t{}\t{}",
                    g.percent, g.standard_error_pp
                );
            }
        }
    }
}
