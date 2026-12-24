use retail_combat::{Event, Ms, Sink};
mod support;
#[derive(Default)]
struct Log {
    sum: f64,
    hands: [f64; 2],
    hits: [usize; 2],
}
impl Sink for Log {
    fn record(&mut self, _: Ms, e: Event) {
        self.sum += e.amount;
        let hand = match e.spell {
            280849 => 0,
            163558 => 1,
            _ => return,
        };
        self.hands[hand] += e.amount;
        self.hits[hand] += 1;
    }
}

#[test]
fn execute_rotations() {
    let mut failures = Vec::new();
    for line in include_str!("execute.csv").lines().skip(1) {
        let row: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        let mask = row[0] as u8;
        let (fight, model) = support::control(&row, &[], false);
        let duration = (row[1] * 1000.) as u64;
        let mut log = Log::default();
        let (mut casts, mut spent, mut uptime, mut procs, mut rage) = (0, 0., 0, 0, 0.);
        let trials = 10000;
        for i in 0..trials {
            let mut a = model.start(963405, i);
            fight.run(&mut a, &mut log).unwrap();
            assert!((a.gained - a.rage - 80. * a.rampages as f64 - a.execute.spent).abs() < 1e-7);
            casts += a.execute.casts;
            spent += a.execute.spent;
            uptime += a.execute.uptime_ms;
            procs += a.execute.procs;
            rage += a.gained;
        }
        assert_eq!(log.hits, [casts; 2]);
        let n = trials as f64;
        let dps = log.sum / n / row[1];
        let error = 100. * (dps / row[4] - 1.);
        let hand = [0, 1].map(|i| 100. * (log.hands[i] / n / row[1] / row[19 + i] - 1.));
        let dc = casts as f64 / n - row[21];
        let ds = spent / n - row[22];
        let du = 100. * uptime as f64 / n / duration as f64 - row[23];
        let dp = procs as f64 / n - row[24];
        let dr = rage / n - row[7];
        println!("{mask} +{} DPS {dps:.3} {error:+.4}% hands {hand:.3?} casts {dc:.4} spent {ds:.3} uptime {du:.4} procs {dp:.4} rage {dr:.3}",row[2]);
        if error.abs() > 0.5
            || hand.iter().any(|e| e.abs() > 1.)
            || dc.abs() > 0.15
            || ds.abs() > 5.
            || du.abs() > 0.2
            || dp.abs() > 0.1
            || dr.abs() > 10.
        {
            failures.push((mask, row[2]));
        }
    }
    assert!(failures.is_empty(), "{failures:?}");
}
