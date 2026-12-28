//! Finite Slayer state at each fixed GCD boundary, before Execute's main hand.
use crate::{fury::dominance::DominanceOutcome, Error};

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Default)]
pub(super) struct Tracker {
    pub failures: u8,
    pub icd_ms: u16,
    strikes: u8,
    stacks: u8,
    // One lane per impact offset (immediate, fourth Rampage hit). Bit i
    // expires in (i * gcd, (i + 1) * gcd]. A lane can have at most one
    // expiration per interval since its grants are a full GCD apart.
    timers: [u32; 2],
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
        let deadlines = [
            duration_us,
            duration_us.checked_add(rampage_us).ok_or(Error::Overflow)?,
        ];
        if outcome.proc && delayed {
            // At equality the old aura has already expired. In particular
            // a last expiration can cancel overflow timers before the grant.
            for (i, end) in deadlines.iter().enumerate() {
                if self.timers[i] & 1 != 0 && (end - 1) % gcd_us < rampage_us {
                    self.timers[i] &= !1;
                    self.expire(1);
                }
            }
        }
        let mut due = ((self.timers[0] & 1) + (self.timers[1] & 1)) as u8;
        self.timers = self.timers.map(|bits| bits >> 1);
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
                0 => due += 1,
                n @ 1..=32 => self.timers[lane] |= 1 << (n - 1),
                _ => return Err(Error::Stats),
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
