//! Compare the independent loader against the same static inputs supplied
//! directly to the kernel. Read no observations or combat logs.
use retail_formulas::fury::{
    elkardia,
    priority::Branch,
    profile::{Control, Piece, ProfileInput, RACES},
    rotation::hybrid::{Candidate, Horizon, SlayerTiming},
};
use std::fmt::Write;

const HERO: &str = include_str!("../../../../../standalone/fury-poc/hero.simc");
const MID: &str = include_str!("../../../../../standalone/fury-poc/inputs/MID1.simc");

fn lookup(slot: &str, value: &str) -> Option<Piece> {
    let (row, stats) = elkardia::SLOTS[value.parse::<usize>().ok()?];
    assert_eq!(row.split_once('=')?.0, slot);
    let weapon = match slot {
        "main_hand" => Some(elkardia::MAIN),
        "off_hand" => Some(elkardia::OFF),
        _ => None,
    };
    Some(Piece {
        stats: stats.map(u32::from),
        weapon,
    })
}

fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let workers = std::env::args().nth(2).unwrap().parse().unwrap();
    println!("level\tbranch\trace\tseed\tgroups\tdps\tse\tgain_pp\tse_pp");
    for (level, raw, control, table, other) in [
        (
            81,
            HERO,
            Control::Elkardia,
            include_str!("../graph-cases/cases.tsv"),
            "branch-81",
        ),
        (
            90,
            MID,
            Control::Mid1,
            include_str!("../rank-paths/cases.tsv"),
            "Thane-112285-1",
        ),
    ] {
        let alternative = table
            .lines()
            .map(|line| line.split('\t').collect::<Vec<_>>())
            .find(|f| f[0] == other && f[2] == "1")
            .unwrap()[3];
        let reference = raw
            .lines()
            .find(|line| line.starts_with("talents="))
            .unwrap();
        let initial = reference.split_once('=').unwrap().1;
        for talents in [initial, alternative] {
            let build_source = raw.replacen(reference, &format!("talents={talents}"), 1);
            let stock = control.load_static(&build_source).unwrap();
            let branch = stock.branch();
            let originals;
            let rows = match mode.as_str() {
                "direct" => RACES.map(|(race, _)| Candidate {
                    race,
                    items: &elkardia::GEAR,
                    full_plate: true,
                    weapons: [&elkardia::MAIN, &elkardia::OFF],
                    ..stock.candidate()
                }),
                "independent" => {
                    originals = RACES.map(|(race, id)| {
                        let mut text = format!("warrior=Test-{id}\nlevel={level}\nrace={race}\n");
                        writeln!(text, "spec=fury\ntalents={talents}").unwrap();
                        for (n, (row, _)) in elkardia::SLOTS.iter().enumerate().rev() {
                            writeln!(text, "{}={n}", row.split_once('=').unwrap().0).unwrap();
                        }
                        let input = ProfileInput::parse_independent(&text).unwrap();
                        assert_eq!(input.changes().len(), 16);
                        let actor = input.resolve(lookup).unwrap();
                        assert_eq!(actor.branch(), branch);
                        assert_eq!(actor.spent(), stock.spent());
                        actor
                    });
                    originals.each_ref().map(|actor| actor.candidate())
                }
                _ => panic!(),
            };
            let mut models = match branch {
                Branch::Thane => Horizon::prepare_thane_variable_charge(&rows, workers),
                Branch::Slayer => Horizon::prepare_slayer_variable_charge(&rows, workers),
            }
            .unwrap();
            for model in &mut models {
                model.set_variable_timing(SlayerTiming::M70).unwrap();
            }
            for (seed, groups) in [(642177, 32), (4378951, 128)] {
                let (scores, gains) =
                    Horizon::compare(&models, 120_000_000, seed, groups, workers).unwrap();
                for (i, candidate) in rows.iter().enumerate() {
                    let result = &scores[i];
                    let (gain, se) = if i == 0 {
                        (0., 0.)
                    } else {
                        (gains[i - 1].percent, gains[i - 1].standard_error_pp)
                    };
                    println!(
                        "{level}\t{branch:?}\t{}\t{seed}\t{groups}\t{}\t{}\t{gain}\t{se}",
                        candidate.race, result.dps, result.standard_error
                    );
                }
            }
        }
    }
}
