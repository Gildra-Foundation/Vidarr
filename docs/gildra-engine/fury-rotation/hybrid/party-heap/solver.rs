// Append to the allocation meter in reservations/probe.rs.
use retail_formulas::fury::rotation::hybrid::{Equipment, GearScreen};

fn main() {
    let a: Vec<_> = std::env::args().skip(1).collect();
    let actor = match a[0].as_str() {
        "Elkardia" => Control::Elkardia,
        "MID1" => Control::Mid1,
        "MID2" => Control::Mid2,
        _ => panic!("profile"),
    };
    let workers = a[1].parse().unwrap();
    let groups = a[2].parse().unwrap();
    let text = fs::read_to_string(&a[3]).unwrap();
    let profile = actor.load_static(&text).unwrap();
    assert_eq!(
        profile.excluded_omnium().len(),
        if actor == Control::Mid2 { 5 } else { 0 }
    );
    let base = profile.candidate();
    let options: [[[_; 1]; 5]; 6] = std::array::from_fn(|m| {
        std::array::from_fn(|i| {
            let id = m * 5 + i + 1;
            let mut stats = base.items[0];
            stats.strength += id as f64;
            stats.ratings[1] += (id * 3) as f64;
            stats.ratings[3] += (id % 4) as f64;
            [stats]
        })
    });
    let screens: Vec<_> = options
        .iter()
        .map(|one| {
            base.screen_gear(one, workers, |items| {
                Ok(Equipment {
                    items,
                    full_plate: base.full_plate,
                    weapons: base.weapons,
                })
            })
            .unwrap()
        })
        .collect();
    let config = Comparison {
        branch: profile.branch(),
        timing: SlayerTiming::M70,
        duration_us: 120_000_000,
        seed: 634577,
        groups,
        workers,
        batch_size: 32,
    };
    let start = begin();
    let (checks, n) = GearScreen::verify_many(screens, config, 2.).unwrap();
    let (peak, live) = end(start);
    assert_eq!(n, 31);
    assert_eq!(checks.len(), 6);
    assert!(checks
        .iter()
        .all(|c| c.ranking().len() == 6 && c.ranking().iter().all(|r| r.score.dps.is_finite())));
    println!("{},{workers},{groups},{n},{peak},{live}", a[0]);
    black_box(checks);
    assert!(peak > 0 && peak <= 32 * 1024 * 1024);
}
