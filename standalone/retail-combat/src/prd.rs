//! Increasing per-attempt probability. Prepare once, reuse on all trajectories.
use crate::{Error, Ms};

#[derive(Clone, Copy, Debug)]
pub struct LinearProc {
    step: f64,
    cooldown: Ms,
}

fn mean_attempts(step: f64) -> f64 {
    let (mut alive, mut sum) = (1., 0.);
    for n in 1..=100_000 {
        sum += alive;
        alive *= (1. - step * n as f64).max(0.);
        if alive < 1e-16 {
            break;
        }
    }
    sum
}

impl LinearProc {
    pub fn new(rate: f64, cooldown: Ms) -> Result<Self, Error> {
        if !(0.0005..=1.).contains(&rate) {
            return Err(Error::InvalidAmount);
        }
        let (mut low, mut high) = (0., rate);
        for _ in 0..55 {
            let mid = (low + high) * 0.5;
            if mean_attempts(mid) > 1. / rate {
                low = mid;
            } else {
                high = mid;
            }
        }
        Ok(Self {
            step: high,
            cooldown,
        })
    }
}

#[derive(Default)]
pub struct Attempts {
    failures: u32,
    ready: Ms,
}

impl Attempts {
    pub fn attempt(&mut self, plan: &LinearProc, now: Ms, roll: impl FnOnce(f64) -> bool) -> bool {
        if now < self.ready {
            return false;
        }
        self.failures += 1;
        if roll((plan.step * f64::from(self.failures)).min(1.)) {
            self.failures = 0;
            self.ready = now.saturating_add(plan.cooldown);
            return true;
        }
        false
    }
}

#[test]
fn calibrates_mean_and_suppresses_duplicate_hits_during_icd() {
    let p = LinearProc::new(0.15, 500).unwrap();
    assert!((p.step - 0.0322209143730877).abs() < 1e-10);
    for rate in [0.001, 0.15, 0.25, 0.99, 1.] {
        let c = LinearProc::new(rate, 0).unwrap();
        assert!((mean_attempts(c.step) * rate - 1.).abs() < 1e-10);
    }
    let mut a = Attempts::default();
    assert!(!a.attempt(&p, 100, |x| x > 0.04));
    assert!(a.attempt(&p, 100, |x| x > 0.04));
    assert!(!a.attempt(&p, 599, |_| panic!()));
    assert!(!a.attempt(&p, 600, |x| x > 0.04));
}
