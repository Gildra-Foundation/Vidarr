mod support;
use retail_combat::{Event, Ms, Sink};
#[derive(Default)]
struct Log([f64; 4]);
impl Sink for Log {
    fn record(&mut self, _: Ms, e: Event) {
        self.0[0] += e.amount;
        match e.spell {
            385042 => self.0[1] += e.amount,
            262115 => self.0[2] += e.amount,
            113344 => self.0[3] += e.amount,
            _ => (),
        }
    }
}
#[test]
fn bleed_controls() {
    let rows: Vec<_> = include_str!("bleeds.csv").lines().skip(1).collect();
    assert_eq!(rows.len(), 12);
    let mut gain_error = 0.;
    for pair in rows.chunks_exact(2) {
        let mut base = None;
        for &line in pair {
            let v: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
            let mut extra: Vec<_> = [
                136735, 112198, 112284, 117417, 117383, 117381, 117407, 117385, 117406, 136074,
                123770, 117398, 136076, 112245, 112216, 112275, 112267, 112268, 112272, 136449,
            ]
            .into_iter()
            .map(|id| (id, 1))
            .collect();
            for (i, id) in [112271, 112270, 136451].into_iter().enumerate() {
                if v[10] as u8 & (1 << i) != 0 {
                    extra.push((id, 1));
                }
            }
            let (fight, plan) = support::control(&v, &extra, true);
            let mut log = Log::default();
            let mut rage = 0.;
            let trials = 10000;
            for i in 0..trials {
                let mut a = plan.start(2160057, i);
                fight.run(&mut a, &mut log).unwrap();
                rage += a.gained;
            }
            let d = log.0.map(|x| x / (v[1] * trials as f64));
            let error = 100. * (d[0] / v[4] - 1.);
            let resource = rage / trials as f64 - v[6];
            let delta = [d[1] - v[7], d[2] - v[8], d[3] - v[9]];
            println!(
                "case {} {} {} {:.6} {error:.6} {resource:.4} {:.4} {:.4} {:.4}",
                v[10], v[1], v[2], d[0], delta[0], delta[1], delta[2]
            );
            assert!(error.abs() <= 0.5 && resource.abs() <= 5.);
            for (i, diff) in delta.into_iter().enumerate() {
                let reference = v[7 + i];
                assert!(diff.abs() <= reference * 0.02);
            }
            if let Some((mask, seconds, model, sim)) = base {
                assert_eq!((mask, seconds, 550.), (v[10], v[1], v[2]));
                let diff: f64 = 100. * (d[0] / model - v[4] / sim);
                println!("gain {diff:.6}");
                gain_error += diff.abs();
            } else {
                assert_eq!(v[2], 0.);
                base = Some((v[10], v[1], d[0], v[4]));
            }
        }
    }
    println!("mean gain error {:.6}", gain_error / 6.);
    assert!(gain_error / 6. <= 0.2);
}
