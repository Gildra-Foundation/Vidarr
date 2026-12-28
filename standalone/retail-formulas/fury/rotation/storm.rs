//! Avatar of the Storm: a deterministic reserve of aura time in the
//! joint law, including a possible carry across the manual renewal cut.
use super::{Effect, Failure, Model, Outcome, Reward, State, TERMS};
use crate::{Error, Ms};

/// sc_warrior.cpp:2386–2389,4026–4045. Both Lightning executions test
/// the original aura before either scheduled background cast applies.
/// Capacitance tests the same aura. Only *then* does the new window begin.
pub(super) fn split(effect: Effect, q: f64) -> impl Iterator<Item = (Effect, u8)> {
    let no = 1. - q;
    let weights = match effect.bolts {
        0 => [1., 0., 0.],
        1 => [no, q, 0.],
        2 => [no * no, 2. * no * q, q * q],
        _ => unreachable!("one ordinary check and at most one Flashing Skies bolt"),
    };
    weights.into_iter().enumerate().filter_map(move |(n, w)| {
        (w > 0.).then_some((
            Effect {
                probability: effect.probability * w,
                ..effect
            },
            n as u8,
        ))
    })
}

// Time is measured in thirds of a microsecond, like the exponents of
// the Thane product. The common 20s prefix is implicit, not replicated
// in every state. Its end releases the reserve, even inside a holding
// interval. The next hard cast adds its prefix to any surviving balance.
#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash, Debug)]
pub(super) struct Reserve(pub u32);

#[derive(Clone, Copy)]
pub(super) struct Window<'a> {
    pub active: &'a Model,
    pub prefix: u64,
    pub proc_us: u64,
    pub extension_us: u64,
}

impl Reserve {
    fn after(self, prefix: u64, elapsed: u64, grant_us: u64) -> Result<Self, Error> {
        let left =
            (u64::from(self.0) + 3 * grant_us).saturating_sub(elapsed.saturating_sub(prefix));
        Ok(Reserve(left.try_into().map_err(|_| Error::Overflow)?))
    }
}

impl Window<'_> {
    pub fn remaining(
        &self,
        before: Reserve,
        delta: Ms,
        procs: u8,
        extends: bool,
    ) -> Result<Reserve, Error> {
        let t = &self.active.strikes;
        if 3 * delta % t.gcd_ms != 0 || (procs > 0 && extends) {
            return Err(Error::Stats);
        }
        let elapsed = (3 * delta / t.gcd_ms) * t.gcd_us;
        let add = self.proc_us * u64::from(procs) + self.extension_us * u64::from(extends);
        before.after(self.prefix, elapsed, add)
    }
}

/// Remove the redundant reserve key only after checking that the
/// conditional distribution of grants is the same at every destination.
/// The caller keeps all immediate rewards, including auto-attack damage
/// from the remainder of an interval that started with a successful bolt.
pub(super) fn separate(row: &mut [Outcome<State, TERMS>]) -> Result<(), Failure> {
    let mut groups: Vec<(State, [f64; 3])> = Vec::new();
    let mut total = [0.; 3];
    for e in row {
        let value = e.rewards[Reward::StormProcs as usize];
        let n = value as usize;
        if n >= total.len()
            || n as f64 != value
            || e.rewards[Reward::StormStarted as usize] != f64::from(n > 0)
        {
            return Err(crate::markov::Error::InvalidLaw.into());
        }
        e.next.storm = Reserve::default();
        total[n] += e.probability;
        match groups.iter_mut().find(|(state, _)| *state == e.next) {
            Some((_, v)) => v[n] += e.probability,
            None => {
                let mut v = [0.; 3];
                v[n] = e.probability;
                groups.push((e.next, v));
            }
        }
    }
    for (_, v) in groups {
        let p = v.iter().sum::<f64>();
        for (x, y) in v.into_iter().zip(total) {
            if (x - p * y).abs() > 1e-12 * p {
                return Err(crate::markov::Error::InvalidLaw.into());
            }
        }
    }
    Ok(())
}

pub(super) fn grants(rewards: &[f64; TERMS]) -> [f64; 2] {
    let starts = rewards[Reward::StormStarted as usize];
    let double = rewards[Reward::StormProcs as usize] - starts;
    [starts - double, double]
}

#[cfg(test)]
mod tests {
    use super::*;
    fn outcome(bt: Ms, n: u8, probability: f64) -> Outcome<State, TERMS> {
        let mut rewards = [0.; TERMS];
        rewards[Reward::StormProcs as usize] = f64::from(n);
        rewards[Reward::StormStarted as usize] = f64::from(n > 0);
        Outcome {
            next: State {
                bt,
                storm: Reserve(12_000_000 * u32::from(n)),
                ..Default::default()
            },
            probability,
            seconds: 1.,
            rewards,
        }
    }

    #[test]
    fn separate_only_when_each_successor_has_the_same_grant_law() {
        let mut independent = [
            outcome(0, 0, 0.6),
            outcome(0, 1, 0.15),
            outcome(1, 0, 0.2),
            outcome(1, 1, 0.05),
        ];
        separate(&mut independent).unwrap();
        assert!(independent
            .iter()
            .all(|e| e.next.storm == Reserve::default()));
        // Same marginal successor and grant laws, different coupling.
        let mut joint = [
            outcome(0, 0, 0.75),
            outcome(1, 0, 0.05),
            outcome(1, 1, 0.20),
        ];
        assert!(separate(&mut joint).is_err());
        assert!(separate(&mut [outcome(0, 3, 1.)]).is_err());
        let mut wrong = outcome(0, 1, 1.);
        wrong.rewards[Reward::StormStarted as usize] = 0.;
        assert!(separate(&mut [wrong]).is_err());
    }

    #[test]
    fn hard_cast_adds_its_full_duration_to_a_live_short_window() {
        let gcd = 1_234_567;
        let carry = Reserve::default().after(0, 3 * gcd, 4_000_000).unwrap();
        assert_eq!(carry, Reserve(3 * (4_000_000 - gcd) as u32));
        // A Blast during the manual prefix adds to the old balance.
        let longer = carry.after(3 * gcd, 3 * gcd, 2_000_000).unwrap();
        assert_eq!(longer.0, carry.0 + 6_000_000);
        // Keep the fractional remainder even if expiry cuts a decision.
        let left = longer.after(1_000_001, 3 * gcd, 0).unwrap();
        assert_eq!(u64::from(left.0), u64::from(longer.0) - 3 * gcd + 1_000_001);
        assert_eq!(
            left.after(0, u64::from(left.0), 0).unwrap(),
            Reserve::default()
        );
    }

    #[test]
    fn both_checks_precede_both_background_casts() {
        let effect = Effect {
            probability: 0.25,
            bolts: 2,
            ..Default::default()
        };
        let mut p = [0.; 3];
        for (e, k) in split(effect, 0.10) {
            assert_eq!(e.bolts, 2);
            p[k as usize] += e.probability;
        }
        for (actual, expected) in p.into_iter().zip([0.2025, 0.045, 0.0025]) {
            assert!((actual - expected).abs() < 1e-14);
        }
        assert_eq!(split(effect, 0.).count(), 1);
    }
}
