//! Deterministic phase at fixed attack speed. No time steps, phase bins,
//! sampled swing times or extra coordinates in the Markov state.
use super::{Error, Rage, WeaponWindow};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(in crate::fury) struct Schedule {
    period: [u64; 2],
    first: Arrivals,
}

/// Offsets in thirds of a microsecond. At most one attack per hand
/// in a holding interval, guaranteed by Schedule::new.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(in crate::fury) struct Arrivals([u64; 2]);

impl Schedule {
    pub fn new(window: &WeaponWindow, off_hand_us: u64, max_interval: u64) -> Result<Self, Error> {
        let mut period = [0; 2];
        for (ticks, hand) in period.iter_mut().zip(window.hands) {
            let micros = (hand.period * 1e6).round();
            if !micros.is_finite() || micros < 1. {
                return Err(Error::Stats);
            }
            *ticks = (micros as u64).checked_mul(3).ok_or(Error::Overflow)?;
            if *ticks < max_interval {
                return Err(Error::Stats);
            }
        }
        let delay = off_hand_us.checked_mul(3).ok_or(Error::Overflow)?;
        if delay >= period[1] {
            return Err(Error::Stats);
        }
        Ok(Self {
            period,
            first: Arrivals([0, delay]),
        })
    }

    pub fn off_period_us(self) -> u64 {
        self.period[1] / 3
    }

    pub fn delayed(mut self, ms: u64) -> Result<Self, Error> {
        let delay = ms.checked_mul(3000).ok_or(Error::Overflow)?;
        if delay == 0 || delay >= self.period[1] || self.first.0[1] == 0 {
            return Err(Error::Stats);
        }
        self.first.0[1] = delay;
        Ok(self)
    }

    pub fn first(self) -> Arrivals {
        self.first
    }

    /// The opener owns t=0. Each following interval owns (t, t+dt].
    /// At equality a swing was paid in the preceding interval.
    pub fn after(self, elapsed: u64) -> Arrivals {
        Arrivals(std::array::from_fn(|i| {
            let period = self.period[i];
            let phase = elapsed % period;
            let first = self.first.0[i];
            if phase < first {
                first - phase
            } else {
                period - (phase - first)
            }
        }))
    }
}

impl Arrivals {
    pub fn next(self) -> u64 {
        self.0[0].min(self.0[1])
    }

    /// Each attack uses the stat snapshot at its own impact, including
    /// any change in Berserk stacks between the hands.
    pub fn damage<'a>(self, length: u64, enrage: u64, at: impl Fn(u64) -> &'a WeaponWindow) -> f64 {
        let mut damage = 0.;
        for (i, t) in self.0.into_iter().enumerate() {
            if t <= length {
                damage += at(t).damage[i][usize::from(t < enrage)];
            }
        }
        damage
    }

    /// Conditional on the same aura history, hits are independent.
    /// The four joint outcomes retain which hand generated the rage.
    pub fn terms<'a>(
        self,
        length: u64,
        enrage: u64,
        at: impl Fn(u64) -> &'a WeaponWindow,
    ) -> Result<(f64, [(Rage, f64); 4]), Error> {
        let mut damage = 0.;
        let mut hit = [0.; 2];
        let mut gain = [Rage::default(); 4];
        for (i, t) in self.0.into_iter().enumerate() {
            if t <= length {
                let w = at(t);
                let k = usize::from(t < enrage);
                damage += w.damage[i][k];
                hit[i] = w.hands[i].hit[k];
                gain[i + 1] = w.gains[i + 1];
            }
        }
        if !(damage.is_finite() && damage >= 0.) || hit.iter().any(|p| !(0. ..=1.).contains(p)) {
            return Err(Error::Stats);
        }
        gain[3] = Rage::from_units(
            gain[1]
                .units()
                .checked_add(gain[2].units())
                .ok_or(Error::Overflow)?,
        );
        let probabilities = WeaponWindow::pair_probabilities(hit[0], hit[1]);
        Ok((damage, std::array::from_fn(|i| (gain[i], probabilities[i]))))
    }
}

#[cfg(test)]
mod tests {
    use super::super::phase_tests::synced;
    use super::*;
    #[test]
    fn one_pair_per_period_including_ties_and_start() {
        let w = synced();
        let period = 10_800_000;
        let sync = Schedule::new(&w, 0, period).unwrap();
        assert_eq!(
            sync.first().terms(0, 0, |_| &w).unwrap(),
            w.opening_pair().unwrap()
        );
        assert_eq!(sync.after(0), Arrivals([period; 2]));
        assert_eq!(sync.after(period), sync.after(0));
        assert_eq!(sync.after(101 * period - 1), Arrivals([1; 2]));
        assert!(Schedule::new(&w, 3_600_000, period).is_err());
        assert!(Schedule::new(&w, 0, period + 1).is_err());
        assert!(Schedule::new(&w, u64::MAX, period).is_err());
    }

    #[test]
    fn staggered_hit_uses_its_own_rage_crit_and_aura_state() {
        let before = synced();
        let mut after = synced();
        after.gains[2] = Rage::from_points(3.).unwrap();
        after.damage[1] = [10., 15.];
        let clock = Schedule::new(&before, 50_000, 9_000_000).unwrap();
        let (open, gains) = clock.first().terms(0, 0, |_| &before).unwrap();
        assert_eq!(open, 24.);
        assert_eq!(gains[1], (Rage::from_points(4.).unwrap(), 0.81));
        assert_eq!(gains[2].1 + gains[3].1, 0.);
        let first = clock.after(0);
        assert_eq!(first.next(), 150_000);
        assert_eq!(first.damage(149_999, 0, |_| &before), 0.);
        assert_eq!(first.damage(150_000, 0, |_| &before), 12.);
        assert_eq!(clock.after(150_000).next(), 10_650_000);
        let both = clock.after(10_799_999);
        let lookup = |t| if t < 150_001 { &before } else { &after };
        let (damage, law) = both.terms(150_001, 150_001, lookup).unwrap();
        assert_eq!(damage, 36. + 10.);
        assert_eq!(damage, both.damage(150_001, 150_001, lookup));
        assert_eq!(law[0].1 + law[2].1, 0.);
        assert_eq!(law[3], (Rage::from_points(7.).unwrap(), 0.81));
        assert_eq!(law[1].1, 1. - 0.81);
    }

    #[test]
    fn unequal_hands_do_not_accumulate_phase_drift() {
        let mut w = synced();
        w.hands[1].period = 3.2;
        let clock = Schedule::new(&w, 50_000, 9_000_000).unwrap();
        let mut elapsed = 0;
        let mut hits = [1, 0];
        for i in 0..10_000 {
            let dt = 1_234_567 * (1 + i % 6);
            let a = clock.after(elapsed);
            elapsed += dt;
            for k in 0..2 {
                hits[k] += u64::from(a.0[k] <= dt);
            }
            assert_eq!(
                hits,
                [
                    1 + elapsed / 10_800_000,
                    1 + (elapsed - 150_000) / 9_600_000
                ]
            );
        }
    }
}
