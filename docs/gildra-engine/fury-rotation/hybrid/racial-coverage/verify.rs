//! Fixed APL, food disabled. Raw strength equalized before plate and Berserk.
use retail_formulas::fury::{
    priority::Branch,
    profile::Control,
    rotation::hybrid::{Candidate, Forecast, Horizon, SlayerTiming},
};

fn counts(f: Forecast) -> [f64; 14] {
    [
        f.decisions,
        f.reck_casts,
        f.rampage_casts,
        f.execute_casts,
        f.odyn_casts,
        f.gushing_applications,
        f.rend_applications,
        f.slayer_hits,
        f.unhinged_crits,
        f.bladestorm_ticks,
        f.clap_casts,
        f.blast_casts,
        f.avatar_casts,
        f.avatar_seconds,
    ]
}

fn main() {
    let workers = std::env::args().nth(1).unwrap().parse().unwrap();
    println!("control\tbranch\tseed\tgroups\tactual\trace\tstrength\tcrit\tdps\tse\tlightning\tclap\tblast\tslayer\tbladestorm\tbloodbath\twounds\trend\tgushing\todyn\tdecisions\trampage\texecute\tvs_equipped_pct\tse_pp");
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
        let talents = cases
            .lines()
            .map(|line| line.split('\t').collect::<Vec<_>>())
            .find(|f| f[0] == key && f[2] == "1")
            .unwrap()[3];
        let old = raw
            .lines()
            .find(|line| line.starts_with("talents="))
            .unwrap();
        let other = raw.replacen(old, &format!("talents={talents}"), 1);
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
            let excluded = include_str!("blocked.csv")
                .lines()
                .skip(1)
                .map(|line| line.split(',').nth(1).unwrap())
                .collect::<std::collections::BTreeSet<_>>();
            assert_eq!(excluded.len(), 23);
            for name in excluded {
                assert!(matches!(
                    equipped
                        .build
                        .precombat(name, equipped.items, equipped.full_plate),
                    Err(retail_formulas::Error::Entry)
                ));
            }
            let mut rows = vec![equipped];

            let races = [
                ("pandaren", 0.),
                ("dwarf", 2.),
                ("tauren", 2.),
                ("blood_elf", -3.),
                ("worgen", 2.),
                ("goblin", -3.),
                ("highmountain_tauren", 1.),
                ("human", 0.),
            ];
            let gear = races.map(|(_, offset)| {
                let mut row = equipped.items[0];
                row.strength += 2. - offset;
                [row]
            });
            for ((race, _), items) in races.into_iter().zip(&gear) {
                rows.push(Candidate {
                    items,
                    race,
                    ..equipped
                });
            }
            if cfg!(baseline) {
                rows.truncate(1);
            }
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

                let mut expected = None;
                if !cfg!(baseline) {
                    assert_eq!(scores[2], scores[3]);
                    assert_eq!(scores[4], scores[5]);
                    assert_eq!(counts(scores[1]), counts(scores[2]));
                    assert_eq!(counts(scores[1]), counts(scores[7]));
                    assert!(scores[2].dps > scores[1].dps);
                    assert_ne!(counts(scores[1]), counts(scores[6]));
                    let base = rows[1];
                    let stats = base
                        .build
                        .precombat(base.race, base.items, base.full_plate)
                        .unwrap();
                    let ratio = 1. + 0.01 / (1. + stats.damage_versatility);
                    assert!((scores[7].dps / scores[1].dps - ratio).abs() < 1e-10);
                    expected = Some(stats.strength);
                }

                for (i, c) in rows.iter().enumerate() {
                    let stat = c.build.precombat(c.race, c.items, c.full_plate).unwrap();
                    let f = scores[i];
                    let (gain, error) = if i == 0 {
                        (0., 0.)
                    } else {
                        (gains[i - 1].percent, gains[i - 1].standard_error_pp)
                    };

                    if i != 0 {
                        assert_eq!(expected, Some(stat.strength));
                    }
                    let actual = usize::from(i == 0);
                    print!(
                        "{control:?}\t{branch:?}\t{seed}\t{groups}\t{actual}\t{}",
                        c.race
                    );
                    for v in [
                        stat.strength,
                        stat.crit,
                        f.dps,
                        f.standard_error,
                        f.lightning_dps,
                        f.clap_dps,
                        f.blast_dps,
                        f.slayer_dps,
                        f.bladestorm_dps,
                        f.bloodbath_dot_dps,
                        f.wounds_dps,
                        f.rend_dps,
                        f.gushing_dps,
                        f.odyn_dps,
                        f.decisions,
                        f.rampage_casts,
                        f.execute_casts,
                        gain,
                        error,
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
