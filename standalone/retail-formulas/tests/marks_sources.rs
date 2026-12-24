use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::{
    marks::{Plan, Sentinel},
    ratings::Ratings,
};

#[derive(Default)]
struct Sources([f64; 9]);
impl Sink for Sources {
    fn record(&mut self, _: Ms, e: Event) {
        let index = match e.spell {
            75 => 0,
            185358 => 1,
            56641 => 2,
            19434 => 3,
            257045 => 4,
            212431 => 5,
            53351 => 6,
            260247 => 7,
            269576 => 8,
            _ => panic!("unexpected source {}", e.spell),
        };
        self.0[index] += e.amount;
    }
}

fn compare(data: &str, cases: usize) {
    assert_eq!(data.lines().count(), cases + 1);
    let fight = Encounter::new(vec![Phase {
        duration: 120000,
        moving: false,
        in_melee: false,
        enemies: vec![1],
    }])
    .unwrap();
    let mut ok = true;
    for line in data.lines().skip(1) {
        let row: Vec<_> = line.split(',').collect();
        assert_eq!(row.len(), 22);
        let value = |i: usize| row[i].parse::<f64>().unwrap();
        assert!((value(20) - (11..20).map(value).sum::<f64>()).abs() < 1e-6);
        let plan = Plan::sentinel_bow(
            row[3].parse().unwrap(),
            row[4].parse().unwrap(),
            Ratings::secondary([5, 6, 7, 8].map(value)),
            40.,
            Sentinel::decode(row[2]).unwrap(),
        )
        .unwrap();
        let seed = row[9].parse::<u64>().unwrap();
        let n = row[10].parse::<u64>().unwrap();
        assert_eq!(n, 16000);
        let mut sources = Sources::default();
        for trial in 0..n {
            fight
                .run(
                    &mut plan.start(7).with_channel_lag(seed + 1000000, trial),
                    &mut sources,
                )
                .unwrap();
        }
        let mut delta = [0.; 9];
        for (i, total) in sources.0.iter().enumerate() {
            delta[i] = total / (120. * n as f64) - value(11 + i);
            // Bound source errors individually so offsets cannot hide a missing effect.
            ok &= delta[i].abs() <= 0.0015 * value(20);
        }
        let pct = delta.iter().sum::<f64>() * 100. / value(20);
        eprintln!(
            "{seed} {} {} {pct:.4}% {delta:.2?}",
            row[0],
            if row[1].contains('/') { "MID2" } else { row[1] }
        );
        ok &= pct.abs() <= 0.5;
    }
    assert!(ok);
}

#[test]
fn sentinel_sources() {
    compare(include_str!("marks_sources.csv"), 12)
}

#[test]
fn class_sources() {
    compare(include_str!("marks_class.csv"), 16)
}

#[test]
fn hero_sources() {
    compare(include_str!("marks_hero.csv"), 13)
}

#[test]
fn stargazer_sources() {
    compare(include_str!("marks_stars.csv"), 6)
}

#[test]
fn moon_sources() {
    compare(include_str!("marks_moon.csv"), 6)
}
