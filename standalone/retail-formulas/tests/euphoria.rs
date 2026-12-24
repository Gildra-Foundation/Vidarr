mod support;
use retail_combat::{Event, Ms, Sink};

#[derive(Default)]
struct Log {
    total: f64,
    auto: f64,
}
impl Sink for Log {
    fn record(&mut self, _: Ms, event: Event) {
        self.total += event.amount;
        if event.spell == 0 {
            self.auto += event.amount;
        }
    }
}

#[test]
fn post_bladestorm_haste() {
    compare(include_str!("euphoria.csv"), false);
}

#[test]
fn post_bladestorm_haste_with_rage_talents() {
    compare(include_str!("euphoria_resources.csv"), true);
}

#[test]
fn frenzy_and_frenzied_enrage() {
    check(include_str!("frenzy.csv"), true, true, false);
}

fn compare(data: &str, combined: bool) {
    check(data, combined, false, false);
}

#[test]
fn fresh_meat_focus_and_surge() {
    check(include_str!("surge.csv"), true, true, true);
}

fn check(data: &str, combined: bool, frenzy: bool, surge: bool) {
    let mut extra: Vec<_> = [
        136735, 112198, 112284, 117417, 117383, 117381, 117407, 117385, 117406, 136074, 123770,
        117398, 136076,
    ]
    .into_iter()
    .map(|id| (id, 1))
    .collect();
    if combined {
        extra.extend([(112245, 1), (112216, 1)]);
    }
    let mut cases = 0;
    let mut failed = Vec::new();
    for line in data.lines().skip(1) {
        let v: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        let nodes = if surge {
            3
        } else if frenzy {
            v[16] as u8
        } else {
            0
        };
        let effects = if surge { v[17] as u8 } else { 0 };
        let mut build = extra.clone();
        for (i, key) in [112275, 112267].into_iter().enumerate() {
            if nodes & (1 << i) != 0 {
                build.push((key, 1));
            }
        }
        for (i, key) in [112268, 112272, 136449].into_iter().enumerate() {
            if effects & (1 << i) != 0 {
                build.push((key, 1));
            }
        }
        let (fight, plan) = support::control(&v, &build, true);
        let mut log = Log::default();
        let mut sums = [0.; 8];
        let trials = 10000;
        for i in 0..trials {
            let mut a = plan.start(
                if surge {
                    2070057
                } else if frenzy {
                    1990057
                } else if combined {
                    1980057
                } else {
                    1970057
                },
                i,
            );
            fight.run(&mut a, &mut log).unwrap();
            let metrics = [
                a.gained,
                a.rampages as f64,
                a.euphoria_ms as f64 / (v[1] * 10.),
                a.rotation.casts[0] as f64,
                a.rotation.casts[1] as f64,
                a.frenzy_ms as f64 / (v[1] * 10.),
                a.rotation.enrage_ms / (v[1] * 10.),
                a.surge_ms as f64 / (v[1] * 10.),
            ];
            for (s, m) in sums.iter_mut().zip(metrics) {
                *s += m;
            }
        }
        let n = trials as f64;
        let dps = 100. * (log.total / n / v[1] / v[4] - 1.);
        let auto = 100. * (log.auto / n / v[1] / v[8] - 1.);
        let reference = [
            v[6],
            v[7],
            v[9],
            v[10] + v[11],
            v[12] + v[13],
            if frenzy { v[14] } else { 0. },
            if frenzy { v[15] } else { 0. },
            if surge { v[16] } else { 0. },
        ];
        let deltas: [f64; 8] = std::array::from_fn(|i| sums[i] / n - reference[i]);
        println!(
            "nodes={nodes} effects={effects} {}s +{} DPS {dps:+.4}% auto {auto:+.4}% {:.4?}",
            v[1],
            v[2],
            &deltas[..if frenzy { 8 } else { 5 }]
        );
        if !(dps.abs() <= 0.5
            && auto.abs() <= 1.
            && deltas
                .into_iter()
                .take(if frenzy { 8 } else { 5 })
                .zip([10., 0.15, 0.25, 0.2, 0.35, 0.5, 0.5, 0.5])
                .all(|(x, t)| x.abs() <= t))
        {
            failed.push(cases);
        }
        cases += 1;
    }
    assert_eq!(
        cases,
        if surge {
            8
        } else if frenzy {
            12
        } else {
            4
        }
    );
    assert!(failed.is_empty(), "{failed:?}");
}
