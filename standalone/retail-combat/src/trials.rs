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
    /// Exponential waiting time, truncated to whole milliseconds.
    pub fn exponential(&mut self, mean: Ms) -> Ms {
        (-(1. - self.uniform()).ln() * mean as f64) as Ms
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

/// Sample mean and standard error, accumulated in trajectory order.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Estimate {
    pub mean: f64,
    pub se: f64,
    pub count: u64,
}
/// Online sample moments for models scoring several candidates in one trajectory.
#[derive(Default, Debug, Clone, Copy)]
pub struct Accumulator {
    mean: f64,
    m2: f64,
    count: u64,
}
impl Accumulator {
    pub fn push(&mut self, value: f64) -> Result<(), crate::Error> {
        if !value.is_finite() {
            return Err(crate::Error::InvalidAmount);
        }
        self.count = self.count.checked_add(1).ok_or(crate::Error::TrialCount)?;
        let delta = value - self.mean;
        self.mean += delta / (self.count as f64);
        self.m2 += delta * (value - self.mean);
        Ok(())
    }
    pub fn finish(self) -> Result<Estimate, crate::Error> {
        let Self { mean, m2, count } = self;
        if count < 2 {
            return Err(crate::Error::TrialCount);
        }
        let se = (m2 / ((count - 1) as f64) / count as f64).sqrt();
        if !se.is_finite() {
            return Err(crate::Error::InvalidAmount);
        }
        Ok(Estimate { mean, se, count })
    }
}
pub fn estimate(
    count: u64,
    mut trial: impl FnMut(u64) -> Result<f64, crate::Error>,
) -> Result<Estimate, crate::Error> {
    if count < 2 {
        return Err(crate::Error::TrialCount);
    }
    let mut moments = Accumulator::default();
    for i in 0..count {
        moments.push(trial(i)?)?;
    }
    moments.finish()
}
#[test]
fn estimate_rejects_bad_trials_and_uses_sample_variance() {
    let x = estimate(3, |i| Ok(10. + 3. * i as f64)).unwrap();
    assert_eq!(x.mean, 13.);
    assert_eq!(x.se, 3f64.sqrt());
    assert_eq!(estimate(1, |_| Ok(0.)), Err(crate::Error::TrialCount));
    assert_eq!(
        estimate(2, |_| Ok(f64::NAN)),
        Err(crate::Error::InvalidAmount)
    );
    assert_eq!(
        estimate(3, |_| Err(crate::Error::Unsupported)),
        Err(crate::Error::Unsupported)
    );
}

#[test]
fn exponential_waits_have_expected_tail() {
    let mut stream = Stream::new(4, 17);
    let tail = (0..100_000)
        .filter(|_| stream.exponential(150) >= 300)
        .count();
    assert!((tail as f64 / 100_000. - (-2_f64).exp()).abs() < 0.005);
}

/// Random stream for one proc source. A trace can replace just the binary
/// outcomes while still sampling secondary effects (e.g. reaction time).
pub struct ProcStream<'a> {
    pub rng: Stream,
    replay: Option<&'a [bool]>,
}

impl<'a> ProcStream<'a> {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self {
            rng: Stream::new(seed, trial),
            replay: None,
        }
    }

    pub fn replay(&mut self, rolls: &'a [bool]) {
        self.replay = Some(rolls);
    }

    pub fn roll(&mut self, chance: f64) -> Result<bool, crate::Error> {
        if let Some(rolls) = self.replay {
            let (roll, rest) = rolls.split_first().ok_or(crate::Error::Unavailable)?;
            self.replay = Some(rest);
            Ok(*roll)
        } else {
            Ok(self.rng.roll(chance))
        }
    }
}

#[test]
fn replay_does_not_consume_random_numbers_or_fall_back_on_exhaustion() {
    let mut source = ProcStream::new(1, 2);
    source.replay(&[true, false]);
    assert!(source.roll(0.).unwrap());
    assert!(!source.roll(1.).unwrap());
    assert!(matches!(source.roll(0.5), Err(crate::Error::Unavailable)));
    assert_eq!(source.rng.uniform(), Stream::new(1, 2).uniform());
}
