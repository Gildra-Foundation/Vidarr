use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::fury::controlled::{
    rage::{RagePlan, Weapon},
    CombatStats,
};

#[derive(Default)]
struct Damage([f64; 5]);
impl Sink for Damage {
    fn record(&mut self, _: Ms, e: Event) {
        let i = match e.spell {
            0 => 0,
            184707 | 184709 | 201364 | 201363 => 1,
            23881 | 335096 => 2,
            96103 | 85384 | 335098 | 335100 => 3,
            113344 => 4,
            _ => panic!("unexpected source"),
        };
        self.0[i] += e.amount;
    }
}
#[test]
fn compare_rage_sources() {
    compare(include_str!("rage.csv"), false, false);
}

#[test]
fn charge_and_reset_talents() {
    compare(include_str!("charges.csv"), true, false);
}
#[test]
fn slayer_control() {
    compare(include_str!("slayer.csv"), true, true);
}
fn compare(data: &str, charges: bool, slayer: bool) {
    let trials = if cfg!(debug_assertions) && !slayer {
        500
    } else {
        10000
    };
    let mut worst = 0f64;
    for line in data.lines().skip(1) {
        let row: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        let mask = if charges { row[0] as u8 } else { 0 };
        let row = &row[usize::from(charges)..];
        let entries: Vec<_> = [112259, 112255, 112276]
            .into_iter()
            .enumerate()
            .filter(|(bit, _)| mask & (1 << bit) != 0)
            .map(|(_, id)| (id, 1))
            .collect();
        let mut stats = CombatStats::probe();
        if row[1] > 0. {
            let rating = row[1] * 1.02;
            stats.crit = 0.05 + rating / 4600.;
            stats.haste = rating / 4400.;
            stats.mastery_points = 8. + rating / 46.;
            stats.versatility = rating / 5400.;
        }
        let model = RagePlan::with_talents(
            stats,
            868.,
            [Weapon {
                speed_ms: 3600,
                average: 335.5,
            }; 2],
            &entries,
        )
        .unwrap();
        let model = if slayer {
            model.slayer_control().unwrap()
        } else {
            model
        };
        let fight = Encounter::new(vec![Phase {
            duration: (row[0] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut damage = Damage::default();
        let (mut enrage, mut rage, mut rampages) = (0., 0., 0.);
        let mut blows = [0usize; 2];
        let mut hack = 0.;
        for n in 0..trials {
            let mut actor = model.start(971114, n);
            fight.run(&mut actor, &mut damage).unwrap();
            enrage += actor.rotation.enrage_ms / row[0] / 10.;
            rage += actor.gained;
            hack += actor.hack_ms as f64 / row[0] / 10.;
            for (i, total) in blows.iter_mut().enumerate() {
                *total += actor.blows[i]
            }
            assert_eq!(actor.blows.iter().sum::<usize>(), actor.rotation.casts[1]);
            rampages += actor.rampages as f64;
            assert!((actor.gained - actor.rage - 80. * actor.rampages as f64).abs() < 1e-7);
        }
        let n = trials as f64;
        let dps = damage.0.iter().sum::<f64>() / n / row[0];
        let error = 100. * (dps / row[3] - 1.);
        let diff: Vec<_> = damage
            .0
            .iter()
            .enumerate()
            .map(|(i, x)| 100. * (x / n / row[0] / row[8 + i] - 1.))
            .collect();
        println!("{}s +{} DPS {dps:.3} {error:+.4}% enrage {:.3} rage {:.3} rampages {:.4} errors {diff:.3?}",row[0],row[1],enrage/n,rage/n,rampages/n);
        if charges {
            let count = blows.map(|v| v as f64 / n);
            println!(
                "mask {mask} delta casts {:.4} {:.4} hack {:.4}",
                count[0] - row[13],
                count[1] - row[14],
                hack / n - row[15]
            );
            for i in 0..2 {
                assert!((count[i] - row[13 + i]).abs() < 0.5);
            }
            assert!((hack / n - row[15]).abs() < 0.5);
        }
        assert!(diff.iter().all(|v| v.abs() < 1.0));
        assert!((rage / n / row[6] - 1.).abs() < 0.01);
        assert!((rampages / n / row[7] - 1.).abs() < 0.01);
        assert!((enrage / n - row[5]).abs() < 0.5);
        worst = worst.max(error.abs());
    }
    assert!(worst <= 0.5, "worst error {worst}");
}

#[test]
fn rampage_impacts_respect_time_order_and_encounter_cutoff() {
    #[derive(Default)]
    struct Trace(Vec<(Ms, u32)>);
    impl Sink for Trace {
        fn record(&mut self, ms: Ms, e: Event) {
            if matches!(e.spell, 184707 | 184709 | 201364 | 201363) {
                self.0.push((ms, e.spell));
            }
        }
    }
    let plan = RagePlan::prepare(
        CombatStats::probe(),
        868.,
        [Weapon {
            speed_ms: 3600,
            average: 335.5,
        }; 2],
    )
    .unwrap();
    let run = |duration| {
        let mut hits = Trace::default();
        let fight = Encounter::new(vec![Phase {
            duration,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        fight.run(&mut plan.start(734, 0), &mut hits).unwrap();
        hits.0
    };
    let hits = run(15000);
    let start = hits[0].0;
    assert_eq!(
        &hits[..4],
        &[
            (start, 184707),
            (start + 300, 184709),
            (start + 900, 201364),
            (start + 900, 201363)
        ]
    );
    assert_eq!(run(start + 900), hits[..2]);
}
