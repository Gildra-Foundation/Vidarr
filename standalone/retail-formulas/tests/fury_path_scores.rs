//! Exercise the full scoring path. A small group count probes support,
//! never accuracy. No item effects, sets or Omnium are included.
use retail_formulas::fury::{
    profile::{Control, Issue, StaticProfile},
    rotation::hybrid::{Candidate, Comparison, GearRow, SlayerTiming},
};
use std::fmt::Write as _;

const CASES: &str =
    include_str!("../../../docs/gildra-engine/fury-rotation/hybrid/graph-cases/cases.tsv");
const CONTROLS: [(Control, u8, &str); 3] = [
    (
        Control::Elkardia,
        81,
        include_str!("../../fury-poc/hero.simc"),
    ),
    (
        Control::Mid1,
        90,
        include_str!("../../fury-poc/inputs/MID1.simc"),
    ),
    (
        Control::Mid2,
        90,
        include_str!("../../fury-poc/inputs/MID2.simc"),
    ),
];

fn load(id: Control, source: &str, code: &str) -> Result<StaticProfile, Vec<Issue>> {
    let line = source
        .lines()
        .find(|line| line.starts_with("talents="))
        .unwrap();
    let actor = id.load_static(&source.replacen(line, &format!("talents={code}"), 1))?;
    if id == Control::Mid2 {
        assert_eq!(
            actor.excluded_omnium(),
            [
                (136822, 1),
                (136823, 1),
                (136817, 1),
                (136818, 1),
                (136814, 1)
            ]
        );
    } else {
        assert!(actor.excluded_omnium().is_empty());
    }
    Ok(actor)
}

// Score each candidate in a fixed order twice. The second pass can
// schedule both groups and the independent preparation in parallel.
fn rank(
    key: &str,
    profile: &StaticProfile,
    inputs: &[Candidate<'_>],
    groups: usize,
    seed: u64,
) -> Vec<GearRow> {
    let run = |workers| {
        Comparison {
            branch: profile.branch(),
            timing: SlayerTiming::M70,
            duration_us: 120_000_000,
            seed,
            groups,
            workers,
            batch_size: 1,
        }
        .rank(inputs, 2.)
        .unwrap_or_else(|e| panic!("{key} {workers} workers {e:?}"))
    };
    let single = run(1);
    let concurrent = run(4);
    assert_eq!(single.len(), inputs.len(), "{key}");
    assert_eq!(single, concurrent, "{key}");
    for (a, b) in single.iter().zip(&concurrent) {
        assert_eq!(a.score.dps.to_bits(), b.score.dps.to_bits(), "{key}");
        assert_eq!(
            a.score.standard_error.to_bits(),
            b.score.standard_error.to_bits(),
            "{key}"
        );
        assert!(a.score.dps.is_finite() && a.score.dps > 0., "{key}");
        assert!(
            a.score.standard_error.is_finite() && a.score.standard_error >= 0.,
            "{key}"
        );
    }
    single
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "run the full coverage sweep with --release"
)]
fn score_every_legal_path() {
    let mut report = String::from("control\tcase\tstage\tbranch_or_reason\tgroups\tdps\tse\n");
    let mut totals = [0; 3];
    for (id, level, source) in CONTROLS {
        let mut counts = [0; 3];
        for line in CASES.lines().skip(1) {
            let [name, case_level, legal, code, _] =
                line.split('\t').collect::<Vec<_>>().try_into().unwrap();
            if level != case_level.parse::<u8>().unwrap() {
                continue;
            }
            let key = format!("{id:?}\t{name}");
            match load(id, source, code) {
                Ok(profile) => {
                    assert_eq!(legal, "1", "{key}");
                    let groups = 4;
                    let rows = rank(&key, &profile, &[profile.candidate()], groups, 511803);
                    let r = rows[0];
                    assert_eq!(r.standing.index, 0);
                    assert_eq!(r.standing.paired_dps, r.score.dps);
                    counts[2] += 1;
                    writeln!(
                        report,
                        "{key}\tscored\t{:?}\t{}\t{}\t{}",
                        profile.branch(),
                        groups,
                        r.score.dps,
                        r.score.standard_error
                    )
                    .unwrap();
                }
                Err(issues) => match issues.as_slice() {
                    [why @ (Issue::Talents(_) | Issue::Path(_))] if legal == "0" => {
                        counts[0] += 1;
                        writeln!(report, "{key}\ttree\t{why:?}\t0\t-\t-").unwrap();
                    }
                    [Issue::Mechanics(why)] if legal == "1" => {
                        counts[1] += 1;
                        writeln!(report, "{key}\tmechanics\t{why:?}\t0\t-\t-").unwrap();
                    }
                    _ => panic!("{key} unexpected {issues:?}"),
                },
            }
        }
        println!("{id:?} tree mechanics scored {counts:?}");
        for (total, n) in totals.iter_mut().zip(counts) {
            *total += n;
        }
    }
    if let Some(path) = std::env::var_os("VIDARR_PATH_SCORES") {
        std::fs::write(path, report).unwrap();
    }
    assert_eq!(totals, [313, 0, 349]);
}

#[test]
#[cfg_attr(debug_assertions, ignore = "run the paired comparisons with --release")]
fn paired_talent_changes_reproduce_across_worker_counts() {
    let mut report = String::from(
        "control\tcase\tbranch\tseed\tgroups\tbase_dps\tbase_se\tdps\tse\tpaired_gain_pct\tse_pp\n",
    );
    let groups = 1024;
    let seed = 976101;
    for (id, level, source) in CONTROLS {
        let changes: &[_] = if level == 81 {
            &[
                "with-clap-81-94792",
                "leaf-81-90388-90402",
                "leaf-81-90412-90407",
            ]
        } else {
            &["leaf-90-90388-90405"]
        };
        let original = source
            .lines()
            .find_map(|s| s.strip_prefix("talents="))
            .unwrap();
        let base = load(id, source, original).unwrap();
        for &name in changes {
            let code = CASES
                .lines()
                .find_map(|row| {
                    let mut fields = row.split('\t');
                    (fields.next()? == name).then(|| fields.nth(2).unwrap())
                })
                .unwrap();
            let other = load(id, source, code).unwrap();
            assert_eq!(base.branch(), other.branch());
            let key = format!("{id:?}\t{name}");
            let rows = rank(
                &key,
                &base,
                &[base.candidate(), other.candidate()],
                groups,
                seed,
            );
            let score = |index| {
                rows.iter()
                    .find(|r| r.standing.index == index)
                    .unwrap()
                    .score
            };
            let (a, b) = (score(0), score(1));
            assert_ne!(a.dps, b.dps, "{key}");
            assert!(
                b.gain.percent.is_finite()
                    && b.gain.standard_error_pp.is_finite()
                    && b.gain.standard_error_pp >= 0.
            );
            writeln!(
                report,
                "{key}\t{:?}\t{seed}\t{groups}\t{}\t{}\t{}\t{}\t{}\t{}",
                base.branch(),
                a.dps,
                a.standard_error,
                b.dps,
                b.standard_error,
                b.gain.percent,
                b.gain.standard_error_pp
            )
            .unwrap();
        }
    }
    if let Some(path) = std::env::var_os("VIDARR_PATH_PAIRS") {
        std::fs::write(path, report).unwrap();
    }
}
