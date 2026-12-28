//! Shared cooldown in units of unhasted milliseconds times gcd_us.
//! Multiplying instead of dividing keeps the fractional progress when
//! Avatar ends inside a holding interval. Only idle decisions require a
//! projection onto the cycle's time grid, never the remaining work.
use super::{spell, Error, Ms, StrikeTerms, ThunderBlast, ThunderClap};

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash, Debug)]
pub(super) struct Remaining(u64);

impl Remaining {
    pub fn ready(self) -> bool {
        self.0 == 0
    }
}

#[derive(Clone, Copy)]
pub(super) struct Clock {
    pub full: Remaining,
    speed: u64,
    gcd_us: u64,
    gcd_ms: Ms,
}

impl Clock {
    pub fn new(
        strikes: &StrikeTerms,
        clap: Option<&[ThunderClap; 2]>,
        blast: Option<&[ThunderBlast; 2]>,
    ) -> Result<Self, Error> {
        let mut clock = Self {
            full: Remaining::default(),
            speed: 1,
            gcd_us: strikes.gcd_us,
            gcd_ms: strikes.gcd_ms,
        };
        let Some(c) = clap else {
            return if blast.is_none() {
                Ok(clock)
            } else {
                Err(Error::Entry)
            };
        };
        // Both spells use the same cooldown in sc_warrior.cpp:3960,4095.
        // Avatar #10 changes the multiplier, not the amount of work.
        let base = spell(6343)
            .and_then(|s| s.timing.cooldown_ms)
            .ok_or(Error::Entry)?;
        let effective = c[0].base_cooldown_ms;
        if effective == 0
            || !matches!(base / effective, 1 | 2)
            || base % effective != 0
            || c[1].base_cooldown_ms != effective
            || blast.is_some_and(|b| b.iter().any(|v| v.base_cooldown_ms != effective))
            || strikes.gcd_ms % 3 != 0
        {
            return Err(Error::Entry);
        }
        clock.speed = base / effective;
        clock.full = Remaining(base.checked_mul(strikes.gcd_us).ok_or(Error::Overflow)?);
        Ok(clock)
    }

    pub fn interval(self, expiry: Option<(Clock, u64)>) -> Interval {
        // parse_effects.cpp:2030–2077 and cooldown.cpp:143–168. The same
        // state represents a half-duration remainder on entering Avatar.
        let (cut, after) = match expiry {
            Some((other, us)) if other.speed != self.speed => (us * self.gcd_ms, other.speed),
            _ => (0, self.speed),
        };
        Interval {
            clock: self,
            cut,
            after,
        }
    }
}

pub(super) struct Interval {
    clock: Clock,
    cut: u64,
    after: u64,
}

impl Interval {
    pub fn advance(&self, work: Remaining, delta: Ms) -> Remaining {
        let span = delta * self.clock.gcd_us;
        let before = span.min(self.cut);
        let done = before * self.clock.speed + (span - before) * self.after;
        Remaining(work.0.saturating_sub(done))
    }

    /// The other candidate is a strike already on the grid. Return
    /// the earlier legal decision and the delay attributable to rounding
    /// the Thunder readiness alone, in wall seconds.
    pub fn idle(&self, work: Remaining, strike: Ms) -> (Ms, f64) {
        let c = self.clock;
        let left = work.0.saturating_sub(self.cut * c.speed);
        let ready = if left > 0 {
            self.cut + left.div_ceil(self.after)
        } else {
            work.0.div_ceil(c.speed)
        };
        if ready >= strike * c.gcd_us {
            return (strike, 0.);
        }
        let step = c.gcd_ms / 3;
        let wait = (ready.div_ceil(step * c.gcd_us) * step).min(strike);
        let late = (wait * c.gcd_us - ready) as f64 / (c.gcd_ms as f64 * 1e6);
        (wait, late)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const NORMAL: Clock = Clock {
        full: Remaining(6000 * 1_200_000),
        speed: 1,
        gcd_ms: 1500,
        gcd_us: 1_200_000,
    };
    const SURGE: Clock = Clock { speed: 2, ..NORMAL };

    #[test]
    fn halfway_progress_survives_both_avatar_boundaries() {
        let normal = NORMAL.interval(None);
        let fast = SURGE.interval(None);
        let half = normal.advance(NORMAL.full, 3000);
        assert_eq!(fast.idle(half, 3000), (1500, 0.));
        assert_eq!(fast.advance(half, 1000), normal.advance(NORMAL.full, 5000));
        assert!(fast.advance(half, 1500).ready());
        let leaving = SURGE.interval(Some((NORMAL, 400_000)));
        assert_eq!(leaving.advance(half, 1500), fast.advance(half, 1000));
        assert_eq!(leaving.idle(half, 3000), (2500, 0.));
        assert!(leaving.advance(half, 2500).ready());
        assert!(leaving.advance(Remaining::default(), 1500).ready());
    }

    #[test]
    fn fractional_boundary_preserves_work_and_only_rounds_idle_time() {
        let first = SURGE.interval(Some((NORMAL, 350_001)));
        let rest = first.advance(NORMAL.full, 1500);
        assert_eq!(rest.0, 4500 * NORMAL.gcd_us - 350_001 * 1500);
        let normal = NORMAL.interval(None);
        assert_eq!(first.advance(NORMAL.full, 3000), normal.advance(rest, 1500));
        let near = normal.advance(rest, 3000);
        let (wait, late) = normal.idle(near, 2500);
        assert_eq!(wait, 1500);
        assert!((late - 0.350001).abs() < 1e-12);
        assert_eq!(normal.idle(near, 1000), (1000, 0.));
        assert!(!normal.advance(near, 1000).ready());
        assert!(normal.advance(near, wait).ready());
        let quarter = normal.advance(NORMAL.full, 4500);
        assert_eq!(SURGE.interval(None).idle(quarter, 1500), (1000, 0.2));
    }
}
