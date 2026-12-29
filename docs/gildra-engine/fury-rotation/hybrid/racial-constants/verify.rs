//! Per-identity scores for matched gear on both Fury hero branches.
use retail_formulas::fury::{
    priority::Branch,
    profile::Control,
    rotation::hybrid::{Candidate, Horizon, SlayerTiming},
};

fn main() {
    let workers = std::env::args().nth(1).unwrap().parse().unwrap();
    println!("control\tbranch\tseed\tgroups\trace\tstrength\tattack_power\tmastery_points\tmastery\tversatility\tdps\tse\tvs_pandaren_pct\tse_pp");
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
            let rows = [
                "pandaren",
                "pandaren_horde",
                "pandaren_alliance",
                "highmountain_tauren",
                "kul_tiran",
                "dracthyr_horde",
                "dracthyr_alliance",
                "draenei",
            ]
            .map(|race| Candidate { race, ..equipped });
            let mut models = match branch {
                Branch::Thane => Horizon::prepare_thane_variable_charge(&rows, workers),
                Branch::Slayer => Horizon::prepare_slayer_variable_charge(&rows, workers),
            }
            .unwrap();
            for model in &mut models {
                model.set_variable_timing(SlayerTiming::M70).unwrap();
            }
            for (seed, groups) in [(637401, 32), (1323457, 128)] {
                let (scores, gains) =
                    Horizon::compare(&models, 120_000_000, seed, groups, workers).unwrap();
                for (i, j) in [(0, 1), (0, 2), (3, 4), (5, 6)] {
                    assert_eq!(scores[i], scores[j]);
                }
                for i in [3, 5, 7] {
                    assert!(scores[i].dps > scores[0].dps);
                }
                for (i, c) in rows.iter().enumerate() {
                    let stat = c.build.precombat(c.race, c.items, c.full_plate).unwrap();
                    let score = scores[i];
                    let (diff, err) = if i == 0 {
                        (0., 0.)
                    } else {
                        (gains[i - 1].percent, gains[i - 1].standard_error_pp)
                    };
                    print!("{control:?}\t{branch:?}\t{seed}\t{groups}\t{}", c.race);
                    for v in [
                        stat.strength,
                        stat.attack_power,
                        stat.mastery_points,
                        stat.mastery,
                        stat.damage_versatility,
                        score.dps,
                        score.standard_error,
                        diff,
                        err,
                    ] {
                        assert!(v.is_finite());
                        print!("\t{v}");
                    }
                    println!();
                }
            }
        }
        assert_eq!(branches, [true; 2]);
    }
}
