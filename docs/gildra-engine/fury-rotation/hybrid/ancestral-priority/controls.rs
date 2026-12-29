//! Independent ordinary gear controls for every unboosted benchmark row.
use retail_formulas::fury::{
    equipped::ItemStats, priority::Branch, profile::Control, rotation::hybrid::Candidate,
};

pub(super) fn write(control: Control, branch: Branch, rows: &[Candidate<'_>]) {
    for (i, c) in rows.iter().enumerate() {
        assert_eq!(c.race, "maghar_orc"); // No Pandaren offset yet.
        let (strength, rating) = match c.build.level() {
            81 => (78., 69.),
            90 => (252., 224.),
            _ => panic!(),
        };
        let totals: [f64; 4] =
            std::array::from_fn(|r| c.items.iter().map(|item| item.ratings[r]).sum());
        // With integer gear the two winners each have strictly more rating
        // than at least two others. This check is independent of slot order.
        let mut pair = (0..4).filter(|&r| totals.iter().filter(|&&v| v < totals[r]).count() >= 2);
        let [a, b] = [pair.next().unwrap(), pair.next().unwrap()];
        assert!(pair.next().is_none());
        let buff = |index: usize| {
            let mut item = ItemStats {
                strength: 3.,
                ..Default::default()
            };
            item.ratings[index] = rating;
            item
        };
        let iron = ItemStats {
            strength: 2. + strength,
            ..Default::default()
        };
        print!("{control:?}\t{branch:?}\t{i}\t{a}\t{b}");
        for extra in [iron, buff(a), buff(b)] {
            let mut gear = c.items.to_vec();
            gear.push(extra);
            let fixed = c
                .build
                .static_priority("pandaren", &gear, c.full_plate, c.weapons)
                .unwrap();
            let enrage = c
                .build
                .enrage_priority("pandaren", &gear, c.full_plate, c.weapons)
                .unwrap();
            print!("\t{fixed}\t{enrage}");
        }
        println!();
    }
}
