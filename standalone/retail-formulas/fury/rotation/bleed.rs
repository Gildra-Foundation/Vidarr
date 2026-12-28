//! Bloodbath adds a full multiple of the tick period. Keeping the time
//! to the *last* tick therefore determines both the next tick phase and
//! the number remaining, including after any number of extensions.
//! Durations here are in microseconds times the lattice divisor.
use super::{Action, Failure, Model, Reward, State, TERMS};
use crate::Error;

#[derive(Clone, Copy)]
struct Span {
    left: u64,
    period: u64,
    length: u64,
}

impl Span {
    // All full ticks in (0, end], including the last tick of a bleed.
    fn count(self, end: u64) -> f64 {
        let after = self.left.saturating_sub(end.min(self.length));
        (self.left.div_ceil(self.period) - after.div_ceil(self.period)) as f64
    }

    fn damage(self, enrage: u64, change: u64, before: [f64; 2], after: [f64; 2]) -> f64 {
        // Timers are inactive on their right boundary. Split the four
        // intersections by differences of the cumulative tick function.
        let up = enrage.saturating_sub(1);
        let early = change.saturating_sub(1);
        let both = self.count(early.min(up));
        let active = self.count(up);
        let old = self.count(early);
        both * before[1]
            + (old - both) * before[0]
            + (active - both) * after[1]
            + (self.count(self.length) - old - active + both) * after[0]
    }
}

impl Model {
    /// Conditional expectation for one row of the lifted product. The
    /// attack is fixed by the row, while Enrage can be random. Every
    /// possible immediate effect on that timer has its original weight.
    pub(super) fn bleed_reward(
        &self,
        s: State,
        r: &[f64; TERMS],
        left: u64,
        length: u64,
        divisor: u64,
        expiry: Option<(&Self, u64)>,
    ) -> Result<(u64, [f64; 2]), Failure> {
        let applied = r[Reward::BloodbathPerSecond as usize] > 0.;
        if !applied && left == 0 {
            return Ok((0, [0., 0.]));
        }
        let current = self.bleed.ok_or(Error::Entry)?;
        let extra = if applied {
            current.duration_us * divisor
        } else {
            0
        };
        let span = Span {
            left: left.checked_add(extra).ok_or(Error::Overflow)?,
            period: current.period_us * divisor,
            length,
        };
        let remaining = span.left.saturating_sub(length);
        let ticks = span.count(length);
        if ticks == 0. {
            return Ok((remaining, [0., 0.]));
        }
        let (change, after) = match expiry {
            Some((other, us)) => (us * divisor, other.bleed.ok_or(Error::Entry)?.damage),
            None => (u64::MAX, current.damage),
        };
        let strike = applied || r[Reward::BloodthirstPerSecond as usize] > 0.;
        let (end, bonus) = self.blood.periodic(s.blood, strike, |ms| self.elapsed(ms));
        let active = Span {
            length: length.min((end * divisor).saturating_sub(1)),
            ..span
        };
        let damage = |enrage| {
            let at = |part: Span| part.damage(enrage * divisor, change, current.damage, after);
            at(span)
                + if active.length > 0 {
                    bonus * at(active)
                } else {
                    0.
                }
        };
        let amount = if strike {
            let action = if applied {
                Action::Bloodbath
            } else {
                Action::Bloodthirst
            };
            self.effects(s, Some(action), None)?
                .iter()
                .map(|e| e.probability * damage(e.enrage))
                .sum()
        } else if r[Reward::RampagePerSecond as usize] > 0. {
            damage(1000 * self.rampage.enrage_ms)
        } else {
            damage(s.enrage)
        };
        Ok((remaining, [amount, ticks]))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn refresh_extends_without_restarting_the_phase() {
        let first = Span {
            left: 6,
            period: 3,
            length: 4,
        };
        assert_eq!(first.count(4), 1.);
        let extension = Span {
            left: 6 + first.left - first.length,
            period: 3,
            length: 10,
        };
        // Remaining ticks after the second application: 2, 5 and 8.
        assert_eq!(
            [1, 2, 4, 5, 7, 8, 9].map(|t| extension.count(t)),
            [0., 1., 1., 2., 2., 3., 3.]
        );
        let value = |enrage, change| extension.damage(enrage, change, [1., 2.], [10., 20.]);
        assert_eq!(value(5, 8), 2. + 1. + 10.);
        assert_eq!(value(8, 5), 2. + 20. + 10.);
        assert_eq!(value(0, 0), 30.);
        assert_eq!(value(8, 8), 14.);
        assert_eq!(value(9, 9), 6.);
    }
}
