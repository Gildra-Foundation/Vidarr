//! Swap only the race field and compare shared forecasts against independent model preparation.
use retail_formulas::fury::{
    priority::Branch,
    profile::Control,
    rotation::hybrid::{Candidate, Horizon, SlayerTiming},
};

fn main() {
    let workers = std::env::args().nth(1).unwrap().parse().unwrap();
    println!("control\tbranch\tseed\tgroups\tstrength\tattack_haste\tgoblin_cap\tgnome_cap\tgoblin_dps\tgoblin_se\tgnome_dps\tgnome_se\tdelta_pct\tse_pp");
    for (control, raw) in [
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
        let (cases, key) = if control == Control::Elkardia {
            (include_str!("../graph-cases/cases.tsv"), "branch-81")
        } else {
            (include_str!("../rank-paths/cases.tsv"), "Thane-112285-1")
        };
        let build = cases
            .lines()
            .map(|line| line.split('\t').collect::<Vec<_>>())
            .find(|f| f[0] == key && f[2] == "1")
            .unwrap()[3];
        let old = raw
            .lines()
            .find(|line| line.starts_with("talents="))
            .unwrap();
        let other = raw.replacen(old, &format!("talents={build}"), 1);
        let mut branches = [false; 2];
        for source in [raw, other.as_str()] {
            let actor = control.load_static(source).unwrap();
            assert_eq!(
                actor.excluded_omnium().len(),
                if control == Control::Mid2 { 5 } else { 0 }
            );
            let branch = actor.branch();
            branches[usize::from(branch == Branch::Thane)] = true;
            let equipped = actor.candidate();
            let rows =
                ["goblin", "gnome", "goblin", "gnome"].map(|race| Candidate { race, ..equipped });
            let stats = rows[..2]
                .iter()
                .map(|c| {
                    let s = c.build.precombat(c.race, c.items, c.full_plate).unwrap();
                    [
                        s.strength,
                        s.attack_power,
                        s.crit,
                        s.attack_haste,
                        s.mastery_points,
                        s.mastery,
                        s.damage_versatility,
                    ]
                })
                .collect::<Vec<_>>();
            assert_eq!(stats[0], stats[1]);
            let caps = rows.map(|c| {
                c.build
                    .rage_rules_for(c.race, false)
                    .unwrap()
                    .cap()
                    .points()
            });
            assert!(matches!((caps[0], caps[1]), (100., 105.) | (130., 136.)));
            let prepare = |input: &[Candidate<'_>]| {
                let mut models = match branch {
                    Branch::Thane => Horizon::prepare_thane_variable_charge(input, workers),
                    Branch::Slayer => Horizon::prepare_slayer_variable_charge(input, workers),
                }
                .unwrap();
                for model in &mut models {
                    model.set_variable_timing(SlayerTiming::M70).unwrap();
                }
                models
            };
            let together = prepare(&rows);
            let one = prepare(&rows[..1]);
            let two = prepare(&rows[1..2]);
            let runs: &[(u64, usize)] = match std::env::args().nth(2).as_deref() {
                None => &[(637401, 32), (1323457, 128)],
                Some("--confirm") => &[(2670703, 2048)],
                _ => panic!("unknown option"),
            };
            for &(seed, groups) in runs {
                let compare = |models: &[Horizon]| {
                    Horizon::compare(models, 120_000_000, seed, groups, workers).unwrap()
                };
                let (scores, gains) = compare(&together);
                assert_eq!(scores[0], scores[2]);
                assert_eq!(scores[1], scores[3]);
                assert_eq!(scores[0], compare(&one).0[0]);
                assert_eq!(scores[1], compare(&two).0[0]);
                assert_eq!(gains[0], gains[2]);
                assert!(scores.iter().all(|s| s.dps.is_finite() && s.dps > 0.));
                print!("{control:?}\t{branch:?}\t{seed}\t{groups}");
                for v in [
                    stats[0][0],
                    stats[0][3],
                    caps[0],
                    caps[1],
                    scores[0].dps,
                    scores[0].standard_error,
                    scores[1].dps,
                    scores[1].standard_error,
                    gains[0].percent,
                    gains[0].standard_error_pp,
                ] {
                    assert!(v.is_finite());
                    print!("\t{v}");
                }
                println!();
            }
        }
        assert_eq!(branches, [true; 2]);
    }
}
