//! Finite Slayer state at each third of a fixed GCD, before Execute's main hand.
use crate::{fury::dominance::DominanceOutcome, Error};

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Default)]
pub(super) struct Tracker {
    pub failures: u8,
    pub icd_ms: u16,
    // The whole-ms PRD law rounds the remaining ICD up. Subtract this
    // many thirds of a microsecond to recover the exact remaining time.
    icd_pad: u16,
    strikes: u8,
    stacks: u8,
    // One lane per impact offset (immediate, fourth Rampage hit). Bit i
    // expires in (i * gcd / 3, (i + 1) * gcd / 3]. There is at most
    // one grant per lane and interval, including across idle waits.
    timers: [u64; 2],
}

impl Tracker {
    pub(super) fn count(self) -> u8 {
        self.stacks
    }

    fn expire(&mut self, n: u8) {
        self.stacks = self.stacks.saturating_sub(n);
        if self.stacks == 0 {
            // M70 buff.cpp:2254,2897 cancels all remaining expirations.
            self.timers = [0; 2];
        }
    }

    fn shift(&mut self, degrees: u64) -> u8 {
        let mask = (1u64 << degrees) - 1;
        let mut due = 0;
        for lane in &mut self.timers {
            due += (*lane & mask).count_ones() as u8;
            *lane >>= degrees;
        }
        due
    }

    /// No eligible attacks during these GCD thirds. Failed attempts and
    /// the Imminent Demise strike count survive even a full aura expiry.
    pub(super) fn idle(mut self, degrees: u64, gcd_us: u64) -> Result<Self, Error> {
        if !(1..=3).contains(&degrees) || gcd_us == 0 {
            return Err(Error::Stats);
        }
        let elapsed = degrees.checked_mul(gcd_us).ok_or(Error::Overflow)?;
        let left = u64::from(self.icd_ms) * 3000 - u64::from(self.icd_pad);
        let left = left.saturating_sub(elapsed);
        self.icd_ms = left.div_ceil(3000) as u16;
        self.icd_pad = (u64::from(self.icd_ms) * 3000 - left) as u16;
        let due = self.shift(degrees);
        self.expire(due);
        Ok(self)
    }

    /// Advance the same Dominance branch used for damage. Only a third
    /// successful Strike with Imminent Demise and Sudden Death grants SD.
    pub(super) fn advance(
        mut self,
        outcome: DominanceOutcome,
        delayed: bool,
        gcd_us: u64,
        rampage_us: u64,
        duration_us: u64,
        demise: bool,
    ) -> Result<(Self, bool), Error> {
        if gcd_us == 0 || rampage_us > gcd_us || duration_us == 0 {
            return Err(Error::Stats);
        }
        self.failures = outcome.failures;
        self.icd_ms = u16::try_from(outcome.icd_ms).map_err(|_| Error::Overflow)?;
        // Only a new Rampage proc can leave a nonzero ICD after a full
        // GCD. Dominance::outcomes receives floor(gcd_us / 1000).
        self.icd_pad = if self.icd_ms == 0 {
            0
        } else {
            (3 * (gcd_us % 1000)) as u16
        };
        let latest = duration_us
            .checked_add(rampage_us)
            .and_then(|d| d.checked_mul(3))
            .ok_or(Error::Overflow)?;
        // Three degrees elapse now, leaving up to 64 at the next boundary.
        if latest > gcd_us.saturating_mul(67) {
            return Err(Error::Stats);
        }
        let deadlines = [3 * duration_us, latest];
        if outcome.proc && delayed {
            // At equality the old aura has already expired. In particular
            // a last expiration can cancel overflow timers before the grant.
            let cut = 3 * rampage_us;
            let mut due = 0;
            for (i, end) in deadlines.iter().enumerate() {
                // Every grant in this lane has the same offset within
                // its expiry degree, regardless of earlier idle waits.
                let through = cut / gcd_us + u64::from((end - 1) % gcd_us < cut % gcd_us);
                let mask = (1u64 << through) - 1;
                due += (self.timers[i] & mask).count_ones() as u8;
                self.timers[i] &= !mask;
            }
            self.expire(due);
        }
        let mut due = self.shift(3);
        let mut grant = false;
        if outcome.proc {
            if demise {
                self.strikes = (self.strikes + 1) % 3;
                grant = self.strikes == 0;
            }
            // M70 sc_warrior.cpp:8517–8519 keeps even the sixth timer.
            self.stacks = (self.stacks + 1).min(5);
            let lane = usize::from(delayed);
            match (deadlines[lane] - 1) / gcd_us {
                0..=2 => due += 1,
                n => self.timers[lane] |= 1 << (n - 3),
            }
        }
        self.expire(due);
        Ok((self, grant))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const HIT: DominanceOutcome = DominanceOutcome {
        probability: 1.,
        failures: 0,
        icd_ms: 0,
        proc: true,
    };
    const MISS: DominanceOutcome = DominanceOutcome {
        failures: 2,
        proc: false,
        ..HIT
    };
    const GCD: u64 = 1_000_000;
    const DELAY: u64 = 900_000;

    fn steps(mut s: Tracker, n: usize, hit: DominanceOutcome, duration: u64) -> Tracker {
        for _ in 0..n {
            s = s
                .advance(hit, false, GCD, DELAY, duration, false)
                .unwrap()
                .0;
        }
        s
    }

    #[test]
    fn third_strike_survives_expiry_and_misses() {
        let mut s = Tracker::default();
        let delayed = DominanceOutcome { icd_ms: 400, ..HIT };
        for (i, hit) in [HIT, MISS, HIT, delayed, HIT, HIT, HIT]
            .into_iter()
            .enumerate()
        {
            let (next, grant) = s.advance(hit, i == 3, GCD, DELAY, GCD, true).unwrap();
            assert_eq!(grant, i == 3 || i == 6);
            assert_eq!(next.failures, hit.failures);
            assert_eq!(u64::from(next.icd_ms), hit.icd_ms);
            assert_eq!(next.count(), u8::from(i == 3));
            s = next;
        }
        assert_eq!(steps(Tracker::default(), 3, HIT, GCD), Tracker::default());
    }

    #[test]
    fn overflow_decrements_at_original_deadlines_and_clears_at_zero() {
        let d = 12 * GCD;
        let full = steps(Tracker::default(), 6, HIT, d);
        assert_eq!(full.count(), 5);
        let first = steps(full, 6, MISS, d);
        assert_eq!(first.count(), 4);
        // A seventh grant keeps the aura alive past the fifth deadline.
        // The sixth expiration is still pending and decrements it at 17s.
        let renewed = steps(first, 1, HIT, d);
        assert_eq!(steps(renewed, 3, MISS, d).count(), 1);
        assert_eq!(steps(renewed, 4, MISS, d).count(), 0);
        // Without renewal the fifth deadline clears the sixth timer.
        let empty = steps(first, 4, MISS, d);
        assert_eq!(empty.count(), 0);
        assert_eq!(steps(empty, 1, HIT, d).count(), 1);
    }

    #[test]
    fn expiration_at_fourth_hit_frees_a_stack_before_application() {
        for (extra, expected) in [(0, 5), (1, 4)] {
            let duration = 12 * GCD + DELAY + extra;
            let full = steps(Tracker::default(), 5, HIT, duration);
            let before = steps(full, 7, MISS, duration);
            let (next, _) = before
                .advance(HIT, true, GCD, DELAY, duration, false)
                .unwrap();
            assert_eq!(next.count(), expected);
        }
    }

    #[test]
    fn fractional_wait_uses_the_real_expiry_and_preserves_attempt_history() {
        let unit = 1_000_001;
        // Four thirds of this GCD are 1,333,334 and 2/3 microseconds.
        for (duration, count) in [(1_333_334, 0), (1_333_335, 1)] {
            let advance = |s: Tracker, o| s.advance(o, false, unit, DELAY, duration, true).unwrap();
            let first = advance(Tracker::default(), HIT).0;
            let cut = first.idle(1, unit).unwrap();
            assert_eq!(cut.count(), count);
            assert_eq!(cut.idle(2, unit).unwrap(), first.idle(3, unit).unwrap());
            let second = advance(cut, HIT).0;
            let missed = advance(second, MISS).0;
            let waiting = missed.idle(1, unit).unwrap();
            assert_eq!(waiting.failures, MISS.failures);
            assert_eq!(waiting.count(), 0);
            assert!(advance(waiting, HIT).1);
        }
    }

    #[test]
    fn lockout_at_four_thirds_rounds_only_after_waiting() {
        for (unit, left) in [(1_049_999, 1), (1_050_000, 0), (1_050_001, 0)] {
            let proc = DominanceOutcome {
                icd_ms: 1400 - unit / 1000,
                ..HIT
            };
            let (s, _) = Tracker::default()
                .advance(proc, true, unit, DELAY, 12 * GCD, false)
                .unwrap();
            let after = s.idle(1, unit).unwrap();
            assert_eq!(after.icd_ms, left);
            assert_eq!(after.idle(1, unit).unwrap(), s.idle(2, unit).unwrap());
        }
    }

    #[test]
    fn both_expiry_lanes_retain_their_phase_after_a_partial_wait() {
        let unit = 1_200_000;
        for delayed in [false, true] {
            for (extra, count) in [(0, 5), (1, 4)] {
                let duration = 10 * unit + unit / 3 + if delayed { 0 } else { DELAY } + extra;
                let mut s = Tracker::default();
                for i in 0..10 {
                    s = s
                        .advance(
                            if i < 5 { HIT } else { MISS },
                            delayed,
                            unit,
                            DELAY,
                            duration,
                            false,
                        )
                        .unwrap()
                        .0;
                }
                s = s.idle(1, unit).unwrap();
                let (next, _) = s.advance(HIT, true, unit, DELAY, duration, false).unwrap();
                assert_eq!(next.count(), count);
            }
        }
    }

    #[test]
    fn sixty_fourth_degree_and_invalid_waits() {
        let s = Tracker::default();
        let unit = 1_200_000;
        let duration = 67 * (unit / 3) - DELAY;
        let (mut alive, _) = s.advance(HIT, true, unit, DELAY, duration, false).unwrap();
        for _ in 0..21 {
            alive = alive.idle(3, unit).unwrap();
        }
        assert_eq!(alive.count(), 1);
        assert_eq!(alive.idle(1, unit).unwrap(), s);
        assert_eq!(
            s.advance(HIT, true, unit, DELAY, duration + 1, false),
            Err(Error::Stats)
        );
        assert_eq!(s.idle(0, unit), Err(Error::Stats));
        assert_eq!(s.idle(4, unit), Err(Error::Stats));
        assert_eq!(s.idle(2, 0), Err(Error::Stats));
    }

    #[test]
    fn rejects_crossing_impacts_and_unrepresentable_timers() {
        let s = Tracker::default();
        assert_eq!(
            s.advance(HIT, true, DELAY - 1, DELAY, GCD, false),
            Err(Error::Stats)
        );
        assert_eq!(
            s.advance(HIT, true, GCD, DELAY, 33 * GCD, false),
            Err(Error::Stats)
        );
    }
}
