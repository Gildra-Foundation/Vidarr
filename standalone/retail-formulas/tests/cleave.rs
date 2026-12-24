use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::fury::controlled::{
    rage::{RagePlan, Weapon},
    CombatStats,
};

#[derive(Default)]
struct Log([f64; 7], bool);
impl Sink for Log {
    fn record(&mut self, now: Ms, e: Event) {
        if self.1 && e.target != 1 {
            let wave = (e.target - 2) / 32;
            let start = 10000 + 30000 * u64::from(wave);
            assert!((start..start + 15000).contains(&now));
        }
        let idx = match e.spell {
            0 => 0,
            23881 | 335096 => 1,
            96103 | 85384 | 335098 | 335100 => 2,
            184707 | 184709 | 201364 | 201363 => 3,
            113344 => 4,
            199667 | 44949 | 199852 | 199851 => 5,
            388539 => 6,
            _ => panic!(),
        };
        if idx == 0 {
            assert_eq!(e.target, 1);
        }
        if idx < 5 {
            assert!(e.target == 1 || (e.target - 2) % 32 < 4);
        }
        self.0[idx] += e.amount;
    }
}

fn plan(t: u32) -> RagePlan {
    let entries: &[(u32, u8)] = match t {
        0 => &[],
        1 => &[(112298, 1)],
        2 => &[(112298, 1), (136452, 1)],
        4 => &[(112298, 1), (137472, 1)],
        3 => &[(112298, 1), (137487, 1)],
        _ => panic!(),
    };
    RagePlan::cleave_control(
        CombatStats::probe(),
        868.,
        [Weapon {
            speed_ms: 3600,
            average: 335.5,
        }; 2],
        entries,
    )
    .unwrap()
}

fn phase(n: u32, duration: Ms) -> Phase {
    Phase {
        duration,
        enemies: (1..=n).collect(),
        moving: false,
        in_melee: true,
    }
}

#[test]
fn live_slayer_aoe() {
    check(include_str!("cleave.csv"), false);
}

#[test]
fn live_slayer_waves() {
    check(include_str!("cleave_waves.csv"), true);
}

fn check(data: &str, waves: bool) {
    let mut max = 0_f64;
    let mut part = 0_f64;
    let mut rows = 0;
    for line in data.lines().skip(1) {
        let mut v: Vec<f64> = line.split(',').map(|x| x.parse().unwrap()).collect();
        assert_eq!(v.len(), 16);
        let rend = v.remove(2);
        let targets = v[0] as u32;
        let talent = v[1] as u32;
        assert_eq!(rend > 0., talent == 4);
        assert_eq!(
            (targets, talent),
            ([2, 3, 5, 6, 9, 24][rows % 6], (rows / 6) as u32)
        );
        assert_eq!(
            v[2],
            (if waves { 43793090 } else { 41793090 } + rows) as f64
        );
        rows += 1;
        let p = plan(talent);
        let phases = if waves {
            let mut phases = vec![phase(1, 10000)];
            for wave in 0..3 {
                let mut pack = phase(targets, 15000);
                for id in &mut pack.enemies[1..] {
                    *id += wave * 32;
                }
                phases.push(pack);
                phases.push(phase(1, if wave == 2 { 5000 } else { 15000 }));
            }
            phases
        } else {
            vec![phase(targets, 90000)]
        };
        let fight = Encounter::new(phases).unwrap();
        assert_eq!(fight.duration(), 90000);
        let mut log = Log([0.; 7], waves);
        let mut casts = [0.; 4];
        let trials = 5000;
        for i in 0..trials {
            let mut a = p.start(if waves { 44000000 } else { 42000000 }, i);
            fight.run(&mut a, &mut log).unwrap();
            casts[0] += a.spins as f64;
            casts[1] += a.rampages as f64;
            casts[2] += a.gained;
            casts[3] += a.rotation.enrage_ms / 900.;
        }
        let dps = log.0.iter().sum::<f64>() / (trials as f64 * 90.);
        let e = 100. * (dps / v[3] - 1.);
        let parts = std::array::from_fn::<_, 7, _>(|i| {
            let reference = if i == 6 { rend } else { v[5 + i] };
            if reference == 0. {
                assert_eq!(log.0[i], 0.);
                return 0.;
            }
            100. * (log.0[i] / (trials as f64 * 90. * reference) - 1.)
        });
        let timing = std::array::from_fn::<_, 4, _>(|i| casts[i] / trials as f64 - v[11 + i]);
        println!("{targets} {talent} {dps:.3} {e:.4} {parts:.2?} {timing:.3?}");
        assert!(e.is_finite());
        max = max.max(e.abs());
        for x in parts {
            assert!(x.is_finite());
            part = part.max(x.abs());
        }
    }
    println!("max {max} parts {part}");
    assert_eq!(rows, 30);
    assert!(max <= 0.5 && part < 2.);
}
