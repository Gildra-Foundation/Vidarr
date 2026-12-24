use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::fury::controlled::{
    rage::{SlayerTalents, Weapon},
    CombatStats,
};

#[derive(Default)]
struct Log([f64; 7]);
impl Sink for Log {
    fn record(&mut self, _: Ms, e: Event) {
        self.0[0] += e.amount;
        let i = match e.spell {
            0 => 1,
            96103 | 85384 | 335098 | 335100 => 2,
            280849 => 3,
            163558 => 4,
            184707 | 184709 | 201364 | 201363 => 5,
            388539 => 6,
            _ => return,
        };
        self.0[i] += e.amount;
    }
}
#[test]
fn class_tree() {
    let rows: Vec<_> = include_str!("class.csv").lines().skip(1).collect();
    assert_eq!(rows.len(), 28);
    let mut gain_error = 0.;
    let mut max_error = 0_f64;
    for pair in rows.chunks_exact(2) {
        let mut base = None;
        for line in pair {
            let (fields, code) = line.rsplit_once(',').unwrap();
            let (name, numbers) = fields.split_once(',').unwrap();
            let v: Vec<f64> = numbers.split(',').map(|s| s.parse().unwrap()).collect();
            assert_eq!(v.len(), 15);
            assert_eq!(v[2], if base.is_none() { 0. } else { 550. });
            if name == "all" {
                assert!(include_str!("../../fury-poc/inputs/MID1.simc")
                    .lines()
                    .any(|s| s.strip_prefix("talents=") == Some(code)));
            }
            let talents = SlayerTalents::from_profile(&format!("talents={code}")).unwrap();
            let mut stats = CombatStats::probe();
            if v[2] > 0. {
                stats = stats.human_ratings([v[2]; 4]).unwrap();
            }
            let plan = talents
                .prepare_with_armor(
                    stats,
                    868.,
                    [Weapon {
                        speed_ms: 3600,
                        average: 335.5,
                    }; 2],
                    v[0],
                )
                .unwrap();
            let fight = Encounter::new(vec![Phase {
                duration: (v[1] * 1000.) as u64,
                enemies: vec![1],
                moving: false,
                in_melee: true,
            }])
            .unwrap();
            let mut log = Log::default();
            let mut sums = [0.; 3];
            let n = 10000;
            for i in 0..n {
                let mut a = plan.start(6350057, i);
                fight.run(&mut a, &mut log).unwrap();
                for (sum, x) in sums.iter_mut().zip([
                    a.gained,
                    a.white_swings as f64,
                    a.wild_ms as f64 / (10. * v[1]),
                ]) {
                    *sum += x;
                }
            }
            let [rage, swings, wild] = sums.map(|x| x / n as f64);
            let [dps, auto, rb, mh, oh, ramp, rend] = log.0.map(|x| x / (v[1] * n as f64));
            let error = 100. * (dps / v[4] - 1.);
            max_error = max_error.max(error.abs());
            println!("{name} {} {} DPS {error:.5} rage {:.2} swings {:.3} wild {:.3} auto {:.2} rb {:.2} mh {:.2} oh {:.2} ramp {:.2} rend {:.2}",v[0],v[2],rage-v[6],swings-v[8],wild-v[9],auto-v[7],rb-v[10],mh-v[11],oh-v[12],ramp-v[13],rend-v[14]);
            // Component checks guard against offsetting damage and resource errors.
            assert!(
                error.is_finite()
                    && (rage - v[6]).abs() < 5.
                    && (swings - v[8]).abs() < 0.5
                    && (wild - v[9]).abs() < 1.
            );
            for (model, sim) in [
                (auto, v[7]),
                (rb, v[10]),
                (mh, v[11]),
                (oh, v[12]),
                (ramp, v[13]),
                (rend, v[14]),
            ] {
                assert!(
                    (model - sim).abs() <= 0.015 * sim + 3.,
                    "{name}: {model} vs {sim}"
                );
            }
            if let Some((tree, model, sim)) = base {
                assert_eq!(code, tree);
                let diff: f64 = 100. * (dps / model - v[4] / sim);
                println!("gain {diff:.6}");
                gain_error += diff.abs();
            } else {
                base = Some((code, dps, v[4]));
            }
        }
    }
    let mae = gain_error / 14.;
    println!("max {max_error:.6} gain MAE {mae:.6}");
    assert!(max_error <= 0.5 && mae <= 0.2);
}
