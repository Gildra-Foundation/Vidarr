mod support;
use retail_combat::{Event, Ms, Sink};

#[derive(Default)]
struct Log {
    total: f64,
    blows: f64,
    rampage: f64,
}
impl Sink for Log {
    fn record(&mut self, _: Ms, e: Event) {
        self.total += e.amount;
        match e.spell {
            96103 | 85384 | 335098 | 335100 => self.blows += e.amount,
            184707 | 184709 | 201364 | 201363 => self.rampage += e.amount,
            _ => (),
        }
    }
}

#[test]
fn ranked_crit_and_execute_buff() {
    let rows: Vec<_> = include_str!("wrath.csv").lines().skip(1).collect();
    assert_eq!(rows.len(), 8);
    let mut gain_error = 0.;
    for pair in rows.chunks_exact(2) {
        let mut base = None;
        for &line in pair {
            let v: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
            let mut entries = support::bleed_build(7);
            let rank = v[10] as u8;
            let wrath = v[11] as u8;
            if rank > 0 {
                entries.push((112296, rank));
            }
            if wrath > 0 {
                entries.push((136453, wrath));
            }
            let (fight, plan) = support::control(&v, &entries, true);
            let mut log = Log::default();
            let mut rage = 0.;
            let mut casts = 0.;
            let trials = 10000;
            for i in 0..trials {
                let mut actor = plan.start(2260057, i);
                fight.run(&mut actor, &mut log).unwrap();
                rage += actor.gained;
                casts += actor.rampages as f64;
            }
            let seconds = v[1] * trials as f64;
            let dps = log.total / seconds;
            let error = 100. * (dps / v[4] - 1.);
            let resources = rage / trials as f64 - v[6];
            let blows = 100. * (log.blows / seconds / v[7] - 1.);
            let rampage = 100. * (log.rampage / seconds / v[8] - 1.);
            let count = casts / trials as f64 - v[9];
            println!("rank {rank} wrath {wrath} rating {} DPS {error:.5}% rage {resources:.4} blows {blows:.5}% rampage {rampage:.5}% casts {count:.4}",v[2]);
            if let Some((r, w, model, sim)) = base {
                assert_eq!((r, w, 550.), (rank, wrath, v[2]));
                let diff: f64 = 100. * (dps / model - v[4] / sim);
                println!("gain {diff:.6}");
                gain_error += diff.abs();
            } else {
                assert_eq!(v[2], 0.);
                base = Some((rank, wrath, dps, v[4]));
            }
            assert!(error.abs() <= 0.5 && resources.abs() <= 5.);
            assert!(blows.abs() <= 1. && rampage.abs() <= 1. && count.abs() <= 0.1);
        }
    }
    println!("mean gain error {:.6}", gain_error / 4.);
    assert!(gain_error / 4. <= 0.2);
}
