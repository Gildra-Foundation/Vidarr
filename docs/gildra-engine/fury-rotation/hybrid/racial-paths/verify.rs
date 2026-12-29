//! Six real controls, plus a matched-strength dwarf/Pandaren contrast at level 90.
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
    println!("control\tbranch\tseed\tgroups\tactual\trace\tstrength\tcrit\tdps\tse\tlightning\tclap\tblast\tslayer\tbladestorm\tbloodbath\twounds\trend\tgushing\todyn\tdecisions\trampage\texecute\tracial_gain_pct\tse_pp");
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
            let mut rows = vec![equipped];
            // Dwarves have two more points of raw strength than Pandaren.
            // Offset before armor conversion, plate and every Berserk window.
            let mut gear = [equipped.items[0]];
            if control != Control::Elkardia {
                let race = if equipped.race == "dwarf" {
                    gear[0].strength += 2.;
                    "pandaren"
                } else {
                    gear[0].strength -= 2.;
                    "dwarf"
                };
                rows.push(Candidate {
                    items: &gear,
                    race,
                    ..equipped
                });
            }
            let mut models = match branch {
                Branch::Thane => Horizon::prepare_thane_variable_charge(&rows, workers),
                Branch::Slayer => Horizon::prepare_slayer_variable_charge(&rows, workers),
            }
            .unwrap();
            for model in &mut models {
                model.set_variable_timing(SlayerTiming::M70).unwrap();
            }
            for (seed, groups) in [(637401, 32), (1323457, 512)] {
                let (scores, gains) =
                    Horizon::compare(&models, 120_000_000, seed, groups, workers).unwrap();
                let mut reference = None;
                for (i, c) in rows.iter().enumerate() {
                    let stat = c.build.precombat(c.race, c.items, c.full_plate).unwrap();
                    let f = scores[i];
                    let (gain, error) = if i == 0 {
                        (0., 0.)
                    } else {
                        (gains[i - 1].percent, gains[i - 1].standard_error_pp)
                    };
                    let snapshot = (stat.strength, stat.crit, counts(f));
                    assert_eq!(*reference.get_or_insert(snapshot), snapshot);
                    if i == 1 {
                        assert_eq!(f.dps > scores[0].dps, c.race == "dwarf");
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
