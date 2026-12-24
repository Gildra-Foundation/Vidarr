mod support;
use retail_combat::{Event, Ms, Sink};

#[derive(Default)]
struct Log {
    sum: f64,
    hits: [usize; 7],
    parts: [f64; 7],
    last: Option<Ms>,
    casts: usize,
    charges: usize,
    charge: f64,
    auto: f64,
}

impl Sink for Log {
    fn record(&mut self, time: Ms, e: Event) {
        self.sum += e.amount;
        let i = match e.spell {
            0 => {
                self.auto += e.amount;
                return;
            }
            100 => {
                assert_eq!(time, 0);
                self.charges += 1;
                self.charge += e.amount;
                return;
            }
            50622 => {
                if self.last.is_none_or(|t| time - t > 1000) {
                    self.casts += 1;
                }
                self.last = Some(time);
                0
            }
            95738 => {
                assert_eq!(self.last, Some(time));
                1
            }
            107570 => 2,
            445579 => 3,
            280849 => 4,
            163558 => 5,
            446005 => 6,
            _ => return,
        };
        self.hits[i] += 1;
        self.parts[i] += e.amount;
    }
}

#[test]
fn storm_control() {
    check(include_str!("storm.csv"), false, false, 985607);
}
#[test]
fn demise_control() {
    check(include_str!("demise.csv"), true, false, 1123045);
}
#[test]
fn native_opening() {
    check(include_str!("opening.csv"), true, true, 1228913);
}
fn check(csv: &str, demise: bool, native: bool, seed: u64) {
    let mut failures = Vec::new();
    let mut count = 0;
    for line in csv.lines().skip(1) {
        count += 1;
        let row: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        let hero = if demise { 3 } else { row[39] as usize };
        let mask = if demise {
            row[if native { 45 } else { 42 }] as usize
        } else {
            0
        };
        let mut extra = vec![(136735, 1), (112198, 1), (112284, 1)];
        for (i, id) in [117417, 117383].into_iter().enumerate() {
            if hero & (1 << i) != 0 {
                extra.push((id, 1));
            }
        }
        for (i, id) in [117381, 117407, 117385, 117406].into_iter().enumerate() {
            if mask & (1 << i) != 0 {
                extra.push((id, 1));
            }
        }
        let (fight, model) = if native {
            support::control(&row, &extra, true)
        } else {
            support::slayer(&row, &extra)
        };
        let mut log = Log::default();
        let mut pending = 0;
        let mut imminent = 0;
        let mut procs = 0;
        let mut executioner = 0;
        let mut rage = 0.;
        let trials = if native { row[46] as u64 } else { 10000 };
        assert_eq!(
            trials,
            if native && row[1] == 150. {
                40000
            } else {
                10000
            }
        );
        for i in 0..trials {
            log.last = None;
            let mut a = model.start(seed, i);
            fight.run(&mut a, &mut log).unwrap();
            pending += usize::from(a.bolt_in_flight());
            imminent += a.imminent_ms();
            procs += a.execute.procs;
            executioner += a.executioner_ms();
            rage += a.gained;
            assert!((a.gained - a.rage - 80. * a.rampages as f64 - a.execute.spent).abs() < 1e-7);
        }
        let n = trials as f64;
        if native {
            assert_eq!(log.charges, trials as usize);
            assert_eq!(row[43], 1.);
            assert!((log.charge / n / row[1] / row[42] - 1.).abs() < 0.015);
        } else {
            assert_eq!(log.charges, 0);
        }
        let dps = log.sum / n / row[1];
        let error = 100. * (dps / row[4] - 1.);
        let parts = [0, 1, 2, 3, 4, 5, 6].map(|i| {
            if i >= 4 && !demise {
                return 0.;
            }
            let base = row[[30, 31, 34, 36, 19, 20, 40][i]];
            if base == 0. {
                assert_eq!(log.parts[i], 0.);
                0.
            } else {
                100. * (log.parts[i] / n / row[1] / base - 1.)
            }
        });
        assert_eq!(log.hits[0], log.hits[1]);
        let dc = log.casts as f64 / n - row[32];
        let dt = log.hits[0] as f64 / n - row[33];
        let db = (log.hits[2] + pending) as f64 / n - row[35];
        if native {
            let hits = log.hits[2] as f64 / n - row[44];
            let auto = 100. * (log.auto / n / row[1] / row[9] - 1.);
            println!(
                "auto {auto:.4} projectile hits {hits:.4} casts {db:.4} pending {}",
                pending as f64 / n
            );
            if auto.abs() > 1. || hits.abs() > 0.01 {
                failures.push((hero, mask, row[1], row[2]));
            }
        }
        let ds = log.hits[3] as f64 / n - row[37];
        let du = executioner as f64 / 10. / row[1] / n - row[38];
        let di = if demise {
            imminent as f64 / 10. / row[1] / n - row[39]
        } else {
            0.
        };
        let dp = procs as f64 / n - row[24];
        let reaps = if demise {
            log.hits[6] as f64 / n - row[41]
        } else {
            0.
        };
        let dr = rage / n - row[7];
        println!("{hero}/{mask} {}s +{} DPS {dps:.3} {error:+.4}% parts {parts:.3?} casts {dc:.4} ticks {dt:.4} bolts {db:.4} strikes {ds:.4} uptime {du:.4} rage {dr:.3} demise {di:.4} procs {dp:.4} reaps {reaps:.4}",row[1],row[2]);
        if error.abs() > 0.5
            || parts.iter().any(|e| e.abs() > 1.)
            || dc.abs() > 0.01
            || dt.abs() > 0.05
            || db.abs() > 0.01
            || ds.abs() > 0.15
            || du.abs() > 0.5
            || dr.abs() > 10.
            || (demise && (di.abs() > 0.5 || dp.abs() > 0.15 || reaps.abs() > 0.15))
        {
            failures.push((hero, mask, row[1], row[2]));
        }
    }
    assert_eq!(count, if native { 6 } else { 12 });
    assert!(failures.is_empty(), "{failures:?}");
}
