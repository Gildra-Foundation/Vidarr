use retail_combat::{Event, Ms, Sink};

#[derive(Default)]
struct Log {
    sum: f64,
    parts: [f64; 3],
    casts: usize,
    ticks: usize,
    first: Option<Ms>,
}

impl Sink for Log {
    fn record(&mut self, time: Ms, e: Event) {
        self.sum += e.amount;
        match e.spell {
            // The first main-hand hit and its bleed share an ID. The second
            // main-hand hit is synchronous with the first and never ticks.
            385060 => {
                if self.first.is_some_and(|start| time <= start + 4000) {
                    let elapsed = time - self.first.unwrap();
                    assert!(elapsed > 0 && elapsed % 1000 == 0);
                    self.ticks += 1;
                    self.parts[2] += e.amount;
                } else {
                    self.casts += 1;
                    self.first = Some(time);
                    self.parts[0] += e.amount;
                }
            }
            385062 | 385061 => {
                assert_eq!(self.first, Some(time));
                self.parts[usize::from(e.spell == 385061)] += e.amount;
            }
            _ => {}
        }
    }
}

#[test]
fn odyn_rotations() {
    let mut failures = Vec::new();
    let mut count = 0;
    for line in include_str!("odyn.csv").lines().skip(1) {
        count += 1;
        let row: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        let mask = row[0] as u8;
        let (fight, model) = support::control(&row, &[(136735, 1)], false);
        let mut log = Log::default();
        let mut rage = 0.;
        let trials = 10000;
        for i in 0..trials {
            log.first = None;
            let mut a = model.start(974506, i);
            fight.run(&mut a, &mut log).unwrap();
            rage += a.gained;
            assert!((a.gained - a.rage - 80. * a.rampages as f64 - a.execute.spent).abs() < 1e-7);
        }
        let n = trials as f64;
        let dps = log.sum / n / row[1];
        let error = 100. * (dps / row[4] - 1.);
        let parts = [0, 1, 2].map(|i| 100. * (log.parts[i] / n / row[1] / row[25 + i] - 1.));
        let dc = log.casts as f64 / n - row[28];
        let dt = log.ticks as f64 / n - row[29];
        let dr = rage / n - row[7];
        println!("{mask} {}s +{} DPS {dps:.3} {error:+.4}% parts {parts:.3?} casts {dc:.4} ticks {dt:.4} rage {dr:.3}",row[1],row[2]);
        if error.abs() > 0.5
            || parts.iter().any(|e| e.abs() > 1.)
            || dc.abs() > 0.03
            || dt.abs() > 0.1
            || dr.abs() > 10.
        {
            failures.push((mask, row[1], row[2]));
        }
    }
    assert_eq!(count, 8);
    assert!(failures.is_empty(), "{failures:?}");
}
mod support;
