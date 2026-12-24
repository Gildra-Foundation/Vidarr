use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::{
    marks::{Plan, Race, Sentinel},
    ratings::Ratings,
};

#[derive(Default)]
struct Sources([f64; 14]);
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
            1253733 => 9,
            1253836 => 10,
            1266081 => 11,
            1286970 => 12,
            1287663 => 13,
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
    let names = [
        "auto_shot",
        "arcane_shot",
        "steady_shot",
        "aimed_shot",
        "rapid_fire",
        "explosive_shot",
        "kill_shot",
        "volley",
        "master_marksman",
        "lunar_storm",
        "sanctified_armaments",
        "moonlight_chakram_damage",
    ];
    let columns = data.lines().next().unwrap().split(',').collect::<Vec<_>>();
    let count = columns.len() - 13;
    assert_eq!(&columns[11..11 + count], &names[..count]);
    assert_eq!(&columns[11 + count..], &["dps", "se"]);
    let dps = 11 + count;
    for line in data.lines().skip(1) {
        let row: Vec<_> = line.split(',').collect();
        assert_eq!(row.len(), dps + 2);
        let value = |i: usize| row[i].parse::<f64>().unwrap();
        assert!((value(dps) - (11..dps).map(value).sum::<f64>()).abs() < 1e-6);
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
        let mut delta = vec![0.; count];
        assert!(sources.0[count..].iter().all(|x| *x == 0.));
        for (i, total) in sources.0[..count].iter().enumerate() {
            delta[i] = total / (120. * n as f64) - value(11 + i);
            // Bound source errors individually so offsets cannot hide a missing effect.
            ok &= delta[i].abs() <= 0.0015 * value(dps);
        }
        let pct = delta.iter().sum::<f64>() * 100. / value(dps);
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

#[test]
fn storm_sources() {
    compare(include_str!("marks_storm.csv"), 6)
}

#[test]
fn armaments_sources() {
    compare(include_str!("marks_armaments.csv"), 6)
}

#[test]
fn chakram_sources() {
    compare(include_str!("marks_chakram.csv"), 12)
}

#[test]
fn omnium_sources() {
    check_runes(&[include_str!("marks_omnium.csv")], Race::Human, 307000000)
}

#[test]
fn dwarf_omnium_sources() {
    check_runes(
        &[
            include_str!("marks_dwarf.csv"),
            include_str!("marks_dwarf_repeat.csv"),
        ],
        Race::Dwarf,
        311000000,
    )
}

fn check_runes(samples: &[&str], race: Race, first: u64) {
    // Each stream has 16k fights per row. Check DPS and individual sources
    // on every stream, then compare event rates over all fights at that point.
    let mut differences = [[0.; 2]; 6];
    for (stream, data) in samples.iter().enumerate() {
        for (row, base) in data.lines().zip(samples[0].lines()) {
            assert!(row.split(',').take(7).eq(base.split(',').take(7)));
        }
        let rates = rune_stream(data, race, first + stream as u64 * 2000000);
        for (diff, rate) in differences.iter_mut().zip(rates) {
            for j in 0..2 {
                diff[j] += rate[j] / samples.len() as f64;
            }
        }
    }
    for (i, [grants, hits]) in differences.into_iter().enumerate() {
        eprintln!("{race:?} {i} grants {grants:.5} fire {hits:.5}");
        assert!(
            grants.abs() < 0.1 && hits.abs() < 0.12,
            "{race:?} {i} grants {grants} fire {hits}"
        );
    }
}

fn rune_stream(data: &str, race: Race, first: u64) -> [[f64; 2]; 6] {
    let mut rates = [[0.; 2]; 6];
    let fight = Encounter::new(vec![Phase {
        duration: 120000,
        moving: false,
        in_melee: false,
        enemies: vec![1],
    }])
    .unwrap();
    assert_eq!(data.lines().count(), 7);
    let mut ok = true;
    for (i, line) in data.lines().skip(1).enumerate() {
        let row: Vec<_> = line.split(',').collect();
        let value = |i: usize| row[i].parse::<f64>().unwrap();
        let plan = Plan::sentinel_bow_for(
            row[1].parse().unwrap(),
            row[2].parse().unwrap(),
            Ratings::secondary([3, 4, 5, 6].map(value)),
            40.,
            Sentinel::from_simc_profile(&format!(
                "talents={}\nomnium_talents=136822:1/136819:1/136817:1/136818:1/136814:1",
                row[0]
            ))
            .unwrap(),
            race,
        )
        .unwrap();
        let seed = row[7].parse::<u64>().unwrap();
        assert_eq!(seed, first + i as u64);
        let n = row[8].parse::<u64>().unwrap();
        assert_eq!(n, 16000);
        let mut sources = Sources::default();
        let (mut grants, mut hits) = (0, 0);
        for trial in 0..n {
            let mut actor = plan.start(7).with_channel_lag(seed + 1000000, trial);
            fight.run(&mut actor, &mut sources).unwrap();
            let (g, h) = actor.rune_counts();
            grants += g;
            hits += h;
        }
        let mut delta = [0.; 14];
        for (i, total) in sources.0.iter().enumerate() {
            delta[i] = total / (120. * n as f64) - value(9 + i);
            ok &= delta[i].abs() <= 0.0015 * value(23);
        }
        let pct = delta.iter().sum::<f64>() * 100. / value(23);
        eprintln!(
            "{seed} {pct:.4}% grants {:.4}/{:.4} hits {:.4}/{:.4} {delta:.2?}",
            grants as f64 / n as f64,
            value(26),
            hits as f64 / n as f64,
            value(27)
        );
        ok &= pct.abs() <= 0.5;
        rates[i] = [
            grants as f64 / n as f64 - value(26),
            hits as f64 / n as f64 - value(27),
        ];
    }
    assert!(ok);
    rates
}
