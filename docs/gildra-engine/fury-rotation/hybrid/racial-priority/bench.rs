//! Paired scores on two branches per character. No rotation or combat inputs.
use retail_formulas::fury::{
    equipped::ItemStats, priority::Branch, profile::Control, rotation::hybrid::Candidate,
};

fn main() {
    let workers = std::env::args().nth(1).unwrap().parse().unwrap();
    let race = std::env::args().nth(2).unwrap();
    let model = std::env::args().nth(3).unwrap();
    let (screen, offset) = match race.as_str() {
        "orc" => ("orc", 0.),
        "troll" => ("troll", 0.),
        "orc_base" => ("pandaren", 3.),
        "troll_base" => ("pandaren", 1.),
        _ => panic!(),
    };
    println!("control\tbranch\trow\tscore");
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
            // Neutral controls match the actor's permanent strength. Keep
            // profile gear and add a single synthetic vector. Row 0 has no delta.
            let inventory = (0..128)
                .map(|n| {
                    let mut items = equipped.items.to_vec();
                    let ratings = if n == 0 {
                        [0.; 4]
                    } else {
                        // Three cuts split the same budget into 127 distinct vectors.
                        let mut cuts = [11, 23, 37].map(|x| (x * n % 127) as f64);
                        cuts.sort_by(f64::total_cmp);
                        let [a, b, c] = cuts;
                        [a, b - a, c - b, 127. - c]
                    };
                    items.push(ItemStats {
                        strength: offset,
                        ratings,
                        ..Default::default()
                    });
                    items
                })
                .collect::<Vec<_>>();
            let rows = inventory
                .iter()
                .map(|items| Candidate {
                    items,
                    race: screen,
                    ..equipped
                })
                .collect::<Vec<_>>();
            let scores = match model.as_str() {
                "static" => Candidate::static_priorities(&rows, workers),
                "enrage" => Candidate::enrage_priorities(&rows, workers),
                _ => panic!(),
            }
            .unwrap();
            assert_eq!(scores.len(), 128);
            for (i, s) in scores.iter().enumerate() {
                assert!(s.is_finite() && *s > 0.);
                println!("{control:?}\t{branch:?}\t{i}\t{s}");
            }
        }
        assert_eq!(branches, [true; 2]);
    }
}
