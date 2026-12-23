//! Reproducible Monte Carlo streams. A trajectory uses its own trial index,
//! independent of worker assignment and of the order in which gear is scored.
use crate::Ms;

pub struct Stream(u64);
impl Stream {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self(mix(
            seed.wrapping_add(trial.wrapping_mul(0x9e3779b97f4a7c15))
        ))
    }
    fn uniform(&mut self) -> f64 {
        self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
        (mix(self.0) >> 11) as f64 / 9007199254740992.
    }
    pub fn roll(&mut self, chance: f64) -> bool {
        debug_assert!((0.0..=1.0).contains(&chance));
        self.uniform() < chance
    }
    pub fn delay(&mut self, mean: Ms, sd: Ms, min: Ms, max: Ms) -> Ms {
        assert!(min <= mean && mean <= max && sd > 0 && min < max);
        loop {
            let u = self.uniform().max(f64::MIN_POSITIVE);
            let z = (-2. * u.ln()).sqrt() * (std::f64::consts::TAU * self.uniform()).cos();
            let t = mean as f64 + sd as f64 * z;
            if t >= min as f64 && t <= max as f64 {
                return t as Ms;
            }
        }
    }
}

fn mix(mut x: u64) -> u64 {
    x = (x ^ (x >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94d049bb133111eb);
    x ^ (x >> 31)
}

#[test]
fn same_trials_on_one_and_many_workers() {
    use crate::batch::evaluate;
    let input: Vec<_> = (0..128).collect();
    let run = |n: usize| {
        evaluate(&input, n.try_into().unwrap(), |&trial| {
            let mut r = Stream::new(0, trial);
            Ok::<_, ()>([
                r.delay(50, 25, 10, 1800),
                r.delay(5, 2, 0, 50),
                r.roll(0.19) as Ms,
            ])
        })
        .unwrap()
    };
    let x = run(1);
    assert_eq!(x, run(4));
    assert_ne!(x[0], x[1]);
    assert!(x.iter().all(|v| v[0] >= 10 && v[0] <= 1800));
}
