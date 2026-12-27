//! M104 is held-out evidence. No combat report enters the uptime formula.
use retail_formulas::{enchants::Hunt, trinkets::hunt::Deck};

#[test]
fn compare_finite_hunt_coverage_to_the_archived_native_pairs() {
    let mut rows = include_str!("../../../docs/gildra-engine/fury90-hunt-m104.csv").lines();
    let header = rows.next().unwrap();
    let index = |name| header.split(',').position(|key| key == name).unwrap();
    let mut errors = Vec::new();
    let mut trials = 0;
    for row in rows {
        let fields: Vec<_> = row.split(',').collect();
        let name = fields[index("name")];
        let reference: f64 = fields[index("simc_uptime")].parse().unwrap();
        if name == "equipped" || name.ends_with("_off") {
            assert_eq!(reference, 0.);
            continue;
        }
        let target = match name {
            "humanoid" => Hunt::Humanoid,
            "beast" => Hunt::Beast,
            _ => Hunt::Raid,
        };
        let deck = Deck::checked(245829, 220, &[13669], target).unwrap();
        let predicted = 100. * deck.expected_uptime_120s();
        let error = predicted - reference;
        println!("{name}: {predicted:.6}% vs {reference:.5}% ({error:+.5} pp)");
        errors.push(error.abs());
        trials += fields[index("n")].parse::<usize>().unwrap();
    }
    assert_eq!((errors.len(), trials), (7, 12000));
    assert!(errors.iter().all(|err| *err < 1.));
}
