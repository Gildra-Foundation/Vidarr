mod support;
use retail_combat::{Event, Ms, Sink};

#[derive(Default)]
struct Log {
    sum: f64,
    hits: [usize; 4],
    parts: [f64; 4],
    last: Option<Ms>,
    casts: usize,
}

impl Sink for Log {
    fn record(&mut self, time: Ms, e: Event) {
        self.sum += e.amount;
        let i = match e.spell {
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
            _ => return,
        };
        self.hits[i] += 1;
        self.parts[i] += e.amount;
    }
}

#[test]
fn storm_control() {
    let mut failures = Vec::new();
    let mut count = 0;
    for line in include_str!("storm.csv").lines().skip(1) {
        count += 1;
        let row: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        let hero = row[39] as usize;
        let mut extra = vec![(136735, 1), (112198, 1), (112284, 1)];
        for (i, id) in [117417, 117383].into_iter().enumerate() {
            if hero & (1 << i) != 0 {
                extra.push((id, 1));
            }
        }
        let (fight, model) = support::slayer(&row, &extra);
        let mut log = Log::default();
        let mut executioner = 0;
        let mut rage = 0.;
        let trials = 10000;
        for i in 0..trials {
            log.last = None;
            let mut a = model.start(985607, i);
            fight.run(&mut a, &mut log).unwrap();
            executioner += a.executioner_ms();
            rage += a.gained;
            assert!((a.gained - a.rage - 80. * a.rampages as f64 - a.execute.spent).abs() < 1e-7);
        }
        let n = trials as f64;
        let dps = log.sum / n / row[1];
        let error = 100. * (dps / row[4] - 1.);
        let parts = [0, 1, 2, 3].map(|i| {
            let base = row[[30, 31, 34, 36][i]];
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
        let db = log.hits[2] as f64 / n - row[35];
        let ds = log.hits[3] as f64 / n - row[37];
        let du = executioner as f64 / 10. / row[1] / n - row[38];
        let dr = rage / n - row[7];
        println!("{hero} {}s +{} DPS {dps:.3} {error:+.4}% parts {parts:.3?} casts {dc:.4} ticks {dt:.4} bolts {db:.4} strikes {ds:.4} uptime {du:.4} rage {dr:.3}",row[1],row[2]);
        if error.abs() > 0.5
            || parts.iter().any(|e| e.abs() > 1.)
            || dc.abs() > 0.01
            || dt.abs() > 0.05
            || db.abs() > 0.01
            || ds.abs() > 0.15
            || du.abs() > 0.5
            || dr.abs() > 10.
        {
            failures.push((hero, row[1], row[2]));
        }
    }
    assert_eq!(count, 12);
    assert!(failures.is_empty(), "{failures:?}");
}
