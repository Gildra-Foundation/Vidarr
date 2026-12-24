mod support;
use retail_combat::{Event, Ms, Sink};

#[derive(Default)]
struct Log {
    total: f64,
    auto: f64,
    rampage: f64,
}
impl Sink for Log {
    fn record(&mut self, _: Ms, e: Event) {
        self.total += e.amount;
        match e.spell {
            0 => self.auto += e.amount,
            184707 | 184709 | 201364 | 201363 => self.rampage += e.amount,
            _ => (),
        }
    }
}
#[test]
fn rampaging_berserker() {
    let rows: Vec<_> = include_str!("berserk.csv").lines().skip(1).collect();
    assert_eq!(rows.len(), 12);
    let mut gain_error = 0.;
    for pair in rows.chunks_exact(2) {
        let mut base = None;
        for &line in pair {
            let v: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
            let points = v[13] as u8;
            let mut entries = support::bleed_build(7);
            entries.extend([(112296, 2), (136453, 1), (137004, 1)]);
            if points > 1 {
                entries.push((137003, (points - 1).min(2)));
            }
            if points == 4 {
                entries.push((137002, 1));
            }
            let (fight, plan) = support::control(&v, &entries, true);
            let mut log = Log::default();
            let mut values = [0.; 5];
            let trials = 10000;
            for i in 0..trials {
                let mut a = plan.start(3260057, i);
                fight.run(&mut a, &mut log).unwrap();
                for (sum, x) in values.iter_mut().zip([
                    a.gained,
                    a.rampages as f64,
                    a.berserk_ms as f64 / (v[1] * 10.),
                    a.rotation.reck_ms as f64 / (v[1] * 10.),
                    a.refunded,
                ]) {
                    *sum += x;
                }
            }
            let seconds = v[1] * trials as f64;
            let dps = log.total / seconds;
            let error = 100. * (dps / v[4] - 1.);
            let auto = 100. * (log.auto / seconds / v[7] - 1.);
            let ramp = 100. * (log.rampage / seconds / v[8] - 1.);
            let diffs: [f64; 5] =
                std::array::from_fn(|i| values[i] / trials as f64 - v[[6, 9, 10, 11, 12][i]]);
            println!("points {points} {} {} DPS {error:.5}% auto {auto:.5}% rampage {ramp:.5}% diff {diffs:.4?}",v[1],v[2]);
            assert!(error.abs() <= 0.5 && auto.abs() <= 1. && ramp.abs() <= 1.);
            for (value, bound) in diffs.into_iter().zip([5., 0.1, 0.3, 0.1, 1.]) {
                assert!(value.abs() <= bound);
            }
            if let Some((p, t, model, sim)) = base {
                assert_eq!((p, t, 550.), (points, v[1], v[2]));
                let diff: f64 = 100. * (dps / model - v[4] / sim);
                println!("gain {diff:.6}");
                gain_error += diff.abs();
            } else {
                assert_eq!(v[2], 0.);
                base = Some((points, v[1], dps, v[4]));
            }
        }
    }
    println!("mean gain error {:.6}", gain_error / 6.);
    assert!(gain_error / 6. <= 0.2);
}

#[test]
fn live_export_retains_ranked_nodes() {
    let build = retail_formulas::loadout::from_profile(72, include_str!("berserk.simc")).unwrap();
    for (id, rank) in [
        (112296, 2),
        (136453, 1),
        (137004, 1),
        (137003, 2),
        (137002, 1),
    ] {
        assert_eq!(
            build
                .active
                .iter()
                .find(|t| t.talent().entry == id)
                .unwrap()
                .rank(),
            rank
        );
    }
}

#[test]
fn export_and_explicit_nodes_match_on_identical_trials() {
    use retail_formulas::fury::controlled::{
        rage::{SlayerTalents, Weapon},
        CombatStats,
    };
    let talents = SlayerTalents::from_profile(include_str!("berserk.simc")).unwrap();
    let mut entries = support::bleed_build(7);
    entries.extend([
        (112296, 2),
        (136453, 1),
        (137004, 1),
        (137003, 2),
        (137002, 1),
    ]);
    let (fight, short) = support::control(&[63., 150., 0.], &entries, true);
    let imported = talents
        .prepare(
            CombatStats::probe(),
            868.,
            [Weapon {
                speed_ms: 3600,
                average: 335.5,
            }; 2],
        )
        .unwrap();
    for trial in 0..64 {
        assert_eq!(
            fight.dps(&mut short.start(105, trial)).unwrap(),
            fight.dps(&mut imported.start(105, trial)).unwrap()
        );
    }
}
