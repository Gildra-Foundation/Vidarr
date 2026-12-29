//! Exercise the real static profile boundary with independently labelled
//! version-2 exports. An unsupported mechanic must not mask a broken path.
use retail_formulas::fury::{
    analytical::Failure,
    priority::Branch,
    profile::{Control, Issue},
    tree,
};
use std::collections::BTreeSet;
use std::fmt::Write as _;

const CASES: &str =
    include_str!("../../../docs/gildra-engine/fury-rotation/hybrid/graph-cases/cases.tsv");
const HERO: &str = include_str!("../../fury-poc/hero.simc");
const CONTROLS: [(Control, u8, &str); 3] = [
    (Control::Elkardia, 81, HERO),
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

fn with_talents(source: &str, talents: &str) -> String {
    let original = source
        .lines()
        .find(|line| line.starts_with("talents="))
        .unwrap();
    source.replacen(original, &format!("talents={talents}"), 1)
}

#[test]
fn matching_levels_check_tree_before_mechanics() {
    let mut report = String::from("control\tcase\tstage\tdetail\n");
    for (control, level, source) in CONTROLS {
        let mut totals = [0; 3];
        for line in CASES.lines().skip(1) {
            let [name, case_level, legal, talents, _] =
                line.split('\t').collect::<Vec<_>>().try_into().unwrap();
            if level != case_level.parse::<u8>().unwrap() {
                continue;
            }
            let (stage, detail) = match control.load_static(&with_talents(source, talents)) {
                Ok(profile) => {
                    totals[2] += 1;
                    let p = profile.spent();
                    (
                        "loaded",
                        format!("{:?} {}/{}/{}", profile.branch(), p.class, p.spec, p.hero),
                    )
                }
                Err(issues) => match issues.as_slice() {
                    [why @ (Issue::Talents(_) | Issue::Path(_))] => {
                        totals[0] += 1;
                        ("tree", format!("{why:?}"))
                    }
                    [Issue::Mechanics(why)] => {
                        // The legal paths that keep Reckless Abandon but
                        // drop Recklessness still require solver support.
                        assert_eq!(why, &Failure::UnsupportedTalent(119139));
                        assert!(name == "remove-81-90412" || name.starts_with("leaf-81-90412-"));
                        totals[1] += 1;
                        ("mechanics", format!("{why:?}"))
                    }
                    _ => panic!("{control:?} {name} unexpected {issues:?}"),
                },
            };
            assert_eq!(stage == "tree", legal == "0", "{control:?} {name} {detail}");
            writeln!(report, "{control:?}\t{name}\t{stage}\t{detail}").unwrap();
        }
        assert_eq!(
            totals,
            if level == 81 {
                [107, 8, 123]
            } else {
                [103, 0, 109]
            }
        );
        println!("{control:?} tree mechanics loaded {totals:?}");
    }
    if let Some(path) = std::env::var_os("VIDARR_PROFILE_PATHS") {
        std::fs::write(path, report).unwrap();
    }
}

fn allocation(text: &str) -> BTreeSet<(u32, u8)> {
    let code = text
        .lines()
        .find_map(|s| s.strip_prefix("talents="))
        .unwrap();
    let checked = tree::decode(code, 81).unwrap();
    assert_eq!(checked.spent, checked.limit);
    checked.selected.allocated.into_iter().collect()
}

#[test]
fn standalone_thane_profiles_only_replace_the_intended_nodes() {
    let before = allocation(HERO);
    for (name, source, removed, added) in [
        (
            "with-clap-81-94792",
            include_str!(
                "../../../docs/gildra-engine/fury-rotation/hybrid/profile-paths/thane-class-hero.simc"
            ),
            vec![(112209, 1), (118834, 1)],
            vec![(112205, 1), (117413, 1)],
        ),
        (
            "leaf-81-90388-90402",
            include_str!(
                "../../../docs/gildra-engine/fury-rotation/hybrid/profile-paths/thane-spec.simc"
            ),
            vec![(119139, 1)],
            vec![(112271, 1)],
        ),
    ] {
        let talents = CASES
            .lines()
            .find_map(|line| {
                let (id, rest) = line.split_once('\t')?;
                (id == name).then(|| rest.split('\t').nth(2).unwrap())
            })
            .unwrap();
        assert_eq!(with_talents(HERO, talents), source);
        let after = allocation(source);
        assert_eq!(before.difference(&after).copied().collect::<Vec<_>>(), removed);
        assert_eq!(after.difference(&before).copied().collect::<Vec<_>>(), added);
        let profile = Control::Elkardia.load_static(source).unwrap();
        assert_eq!(profile.branch(), Branch::Thane);
        assert_eq!(
            profile.spent(),
            tree::Points {
                class: 31,
                spec: 31,
                hero: 10,
            }
        );
    }
}
