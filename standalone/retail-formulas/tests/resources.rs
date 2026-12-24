mod support;
use retail_combat::{Event, Ms, Sink};

#[derive(Default)]
struct Damage(f64);
impl Sink for Damage {
    fn record(&mut self, _: Ms, event: Event) {
        self.0 += event.amount;
    }
}

#[test]
fn live_rage_cap_and_rampage_refunds() {
    let mut cases = 0;
    for line in include_str!("resources.csv").lines().skip(1) {
        let v: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        let mask = v[11] as u8;
        let mut extra: Vec<_> = [
            136735, 112198, 112284, 117417, 117383, 117381, 117407, 117385, 117406, 136074, 123770,
            117398,
        ]
        .into_iter()
        .map(|id| (id, 1))
        .collect();
        for (i, key) in [112245, 112216].into_iter().enumerate() {
            if mask & (1 << i) != 0 {
                extra.push((key, 1));
            }
        }
        let (fight, plan) = support::control(&v, &extra, true);
        assert_eq!(plan.capacity, v[8]);
        let mut damage = Damage::default();
        let (mut gain, mut count, mut overflow, mut refunds) = (0., 0., 0., 0.);
        let trials = 10000;
        for i in 0..trials {
            let mut a = plan.start(1970021, i);
            fight.run(&mut a, &mut damage).unwrap();
            assert!((0.0..=plan.capacity).contains(&a.rage));
            assert!((a.gained - a.rage - 80. * a.rampages as f64 - a.execute.spent).abs() < 1e-7);
            assert_eq!(a.refunded % 8., 0.);
            assert!(a.refunded <= 8. * a.rampages as f64);
            gain += a.gained;
            count += a.rampages as f64;
            overflow += a.overflow;
            refunds += a.refunded;
        }
        let n = trials as f64;
        let dps = 100. * (damage.0 / n / v[1] / v[4] - 1.);
        let deltas = [
            gain / n - v[6],
            count / n - v[7],
            overflow / n - v[9],
            refunds / n - v[10],
        ];
        println!(
            "mask={mask} rating={} dps={dps:+.4}% deltas={deltas:.4?}",
            v[2]
        );
        assert!(dps.abs() <= 0.5);
        assert!(deltas
            .into_iter()
            .zip([10., 0.15, 5., 1.5])
            .all(|(d, t)| d.abs() <= t));
        if mask & 2 == 0 {
            assert_eq!(refunds, 0.)
        } else {
            assert!((refunds / count / 8. - 0.2).abs() < 0.005)
        }
        cases += 1;
    }
    assert_eq!(cases, 8);
}
