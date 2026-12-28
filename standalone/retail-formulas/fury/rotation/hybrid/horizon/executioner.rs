//! Finite Slayer state at each third of a fixed GCD, before Execute's main hand.
use crate::{fury::dominance::DominanceOutcome, Error};

// A 12 s Executioner window can overlap at most three Bladestorms on
// this list. Between successive casts less than 12 s apart, the 90 s
// cooldown requires >=4 Executes (at most 25 s off per spend). Four
// overlapping casts would therefore require 12 GCDs and two full locks
// within 12 s, impossible even at 750 ms. At most four odd ticks per cast.
const EXTRA: usize = 3 * 4;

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
    // Unhinged can apply between lattice points. Sorted remaining times
    // in thirds of a microsecond, with zero padding after the last entry.
    extra: [u32; EXTRA],
}

impl Tracker {
    pub(super) fn count(self) -> u8 {
        self.stacks
    }

    fn expire(&mut self, n: u8) {
        if n == 0 {
            return;
        }
        self.stacks = self.stacks.saturating_sub(n);
        if self.stacks == 0 {
            // M70 buff.cpp:2254,2897 cancels all remaining expirations.
            self.timers = [0; 2];
            self.extra = [0; EXTRA];
        }
    }

    fn advance_extra(&mut self, delta: u64) -> u8 {
        if self.extra[0] == 0 {
            return 0;
        }
        let mut due = 0;
        let mut n = 0;
        while n < EXTRA && self.extra[n] != 0 {
            let left = u64::from(self.extra[n]).saturating_sub(delta);
            if left == 0 {
                due += 1;
            } else {
                self.extra[n - due] = left as u32;
            }
            n += 1;
        }
        self.extra[n - due..n].fill(0);
        due as u8
    }

    // Lane i's exact deadlines share the residue of deadlines[i].
    // Remove all timers at or before cut, without shifting the origin.
    fn through(&mut self, cut: u64, gcd_us: u64, deadlines: [u64; 2]) -> u8 {
        let mut due = 0;
        for (lane, end) in self.timers.iter_mut().zip(deadlines) {
            let through = (cut / gcd_us).min(64) + u64::from((end - 1) % gcd_us < cut % gcd_us);
            let mask = if through >= 64 {
                u64::MAX
            } else {
                (1u64 << through) - 1
            };
            due += (*lane & mask).count_ones() as u8;
            *lane &= !mask;
        }
        due
    }

    fn elapse_icd(&mut self, elapsed: u64) {
        let left = u64::from(self.icd_ms) * 3000 - u64::from(self.icd_pad);
        let left = left.saturating_sub(elapsed);
        self.icd_ms = left.div_ceil(3000) as u16;
        self.icd_pad = (u64::from(self.icd_ms) * 3000 - left) as u16;
    }

    fn award(&mut self, demise: bool) -> bool {
        self.stacks = (self.stacks + 1).min(5);
        if !demise {
            return false;
        }
        self.strikes = (self.strikes + 1) % 3;
        self.strikes == 0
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
        self.elapse_icd(elapsed);
        let due = self.shift(degrees) + self.advance_extra(elapsed);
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
        // Even an Unhinged lockout has expired by the end of a new
        // foreground GCD. Only a new Rampage proc can leave an ICD here.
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
        let mut cut = 0;
        if outcome.proc && delayed {
            // At equality the old aura has already expired. In particular
            // a last expiration can cancel overflow timers before the grant.
            cut = 3 * rampage_us;
            let due = self.through(cut, gcd_us, deadlines) + self.advance_extra(cut);
            self.expire(due);
        }
        let mut due = self.shift(3) + self.advance_extra(gcd_us.saturating_mul(3) - cut);
        let mut grant = false;
        if outcome.proc {
            grant = self.award(demise);
            // M70 sc_warrior.cpp:8517–8519 keeps even the sixth timer.
            let lane = usize::from(delayed);
            match (deadlines[lane] - 1) / gcd_us {
                0..=2 => due += 1,
                n => self.timers[lane] |= 1 << (n - 3),
            }
        }
        self.expire(due);
        Ok((self, grant))
    }

    pub(super) fn contacts(self, gcd_us: u64, rampage_us: u64, duration_us: u64) -> Contacts {
        let duration = duration_us.saturating_mul(3);
        let delayed = duration.saturating_add(rampage_us.saturating_mul(3));
        Contacts {
            tracker: self,
            elapsed: 0,
            gcd_us,
            deadlines: [duration, delayed],
            invalid: gcd_us == 0
                || rampage_us > gcd_us
                || duration == 0
                || duration > u64::from(u32::MAX)
                || delayed > gcd_us.saturating_mul(67),
        }
    }
}

/// Within one locked interval, keep the exact clock through all of
/// Unhinged's ordered Bloodthirst contacts. Only finish rebases the lanes.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Contacts {
    tracker: Tracker,
    elapsed: u64,
    gcd_us: u64,
    deadlines: [u64; 2],
    invalid: bool,
}

impl Contacts {
    pub(super) fn advance(&mut self, delta: u64) {
        if self.invalid {
            return;
        }
        let Some(elapsed) = self.elapsed.checked_add(delta) else {
            self.invalid = true;
            return;
        };
        self.elapsed = elapsed;
        self.tracker.elapse_icd(delta);
        let due = self.tracker.through(elapsed, self.gcd_us, self.deadlines)
            + self.tracker.advance_extra(delta);
        self.tracker.expire(due);
    }

    pub(super) fn ready(&self) -> bool {
        !self.invalid && self.tracker.icd_ms == 0
    }

    pub(super) fn failures(&self) -> u8 {
        self.tracker.failures
    }

    /// Called only on Bloodthirst. Bloodbath cannot roll Dominance.
    /// Blocked contacts do not advance the failure or strike counters.
    pub(super) fn strike(&mut self, proc: bool, icd_ms: u64, demise: bool) -> bool {
        if !self.ready() {
            return false;
        }
        if !proc {
            if let Some(next) = self.tracker.failures.checked_add(1) {
                self.tracker.failures = next;
            } else {
                self.invalid = true;
            }
            return false;
        }
        let (Ok(icd), Some(next)) = (
            u16::try_from(icd_ms),
            self.tracker.extra.iter_mut().find(|t| **t == 0),
        ) else {
            self.invalid = true;
            return false;
        };
        *next = self.deadlines[0] as u32;
        self.tracker.failures = 0;
        self.tracker.icd_ms = icd;
        self.tracker.icd_pad = 0;
        self.tracker.award(demise)
    }

    pub(super) fn finish(mut self) -> Result<Tracker, Error> {
        if self.invalid || !self.elapsed.is_multiple_of(self.gcd_us) {
            return Err(Error::Stats);
        }
        let degrees = self.elapsed / self.gcd_us;
        for lane in &mut self.tracker.timers {
            *lane = lane.checked_shr(degrees.min(64) as u32).unwrap_or(0);
        }
        // A contact can land exactly on an ordinary lane, e.g. at the
        // last tick. Normalize equivalent histories to the same map key.
        let mut retained = 0;
        for left in self.tracker.extra {
            if left == 0 {
                break;
            }
            let end = u64::from(left) - 1;
            let degree = end / self.gcd_us;
            if degree < 64 {
                let bit = 1 << degree;
                if let Some(i) = (0..2).find(|&i| {
                    (self.deadlines[i] - 1) % self.gcd_us == end % self.gcd_us
                        && self.tracker.timers[i] & bit == 0
                }) {
                    self.tracker.timers[i] |= bit;
                    continue;
                }
            }
            self.tracker.extra[retained] = left;
            retained += 1;
        }
        self.tracker.extra[retained..].fill(0);
        Ok(self.tracker)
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
    fn contacts_match_both_foreground_phases_and_preserve_fractional_icd() {
        let unit = 1_000_001;
        let duration = 12 * GCD;
        for delayed in [false, true] {
            let delay = if delayed { 3 * DELAY } else { 0 };
            let mut contacts = Tracker::default().contacts(unit, DELAY, duration);
            contacts.advance(delay);
            assert!(!contacts.strike(true, 500, true));
            contacts.advance(3 * unit - delay);
            let end = contacts.finish().unwrap();
            let icd_ms = if delayed { 400 } else { 0 };
            let expected = Tracker::default()
                .advance(
                    DominanceOutcome { icd_ms, ..HIT },
                    delayed,
                    unit,
                    DELAY,
                    duration,
                    true,
                )
                .unwrap()
                .0;
            assert_eq!(end, expected);
            assert_eq!(end.extra, [0; EXTRA]);
            let mut next = end.contacts(unit, DELAY, duration);
            if delayed {
                next.advance(1_199_996);
                assert!(!next.ready());
                assert!(!next.strike(false, 500, true));
                assert_eq!(next.failures(), 0);
                next.advance(1);
            }
            assert!(next.ready());
            assert!(!next.strike(false, 500, true));
            assert_eq!(next.failures(), 1);
        }
    }

    #[test]
    fn off_lattice_grant_propagates_through_idle_and_delayed_foreground_boundaries() {
        let duration = 12 * GCD;
        let mut contacts = Tracker::default().contacts(GCD, DELAY, duration);
        contacts.advance(437_021);
        assert!(!contacts.strike(true, 500, true));
        contacts.advance(GCD - 437_021);
        let s = contacts.finish().unwrap();
        assert_eq!(s.count(), 1);
        assert_eq!(s.extra[0], 35_437_021);
        assert_eq!(s.icd_ms, 313);
        let mut mixed = s.idle(1, GCD).unwrap();
        assert_eq!(mixed.icd_ms, 0);
        mixed = mixed
            .advance(HIT, true, GCD, DELAY, duration, false)
            .unwrap()
            .0;
        assert_eq!(mixed.extra[0], 31_437_021);
        assert_eq!(mixed.count(), 2);
        let mut next = mixed.contacts(GCD, DELAY, duration);
        next.advance(31_437_020);
        assert_eq!(next.tracker.count(), 2);
        next.advance(1);
        assert_eq!(next.tracker.count(), 1);
        next.advance(35_700_000 - 31_437_021);
        assert_eq!(next.tracker.count(), 0);
        next.advance(300_000);
        let expected = (0..12).fold(mixed, |s, _| s.idle(3, GCD).unwrap());
        assert_eq!(next.finish().unwrap(), expected);
    }

    #[test]
    fn third_background_strike_grants_once_and_overflow_expires_in_order() {
        let mut contacts = Tracker::default().contacts(GCD, DELAY, 12 * GCD);
        for i in 1..=6 {
            contacts.advance(1_500_001);
            assert!(contacts.ready());
            assert_eq!(contacts.strike(true, 500, true), i % 3 == 0);
            assert!(!contacts.strike(true, 500, true));
        }
        assert_eq!(contacts.tracker.count(), 5);
        contacts.advance(999_994);
        let s = contacts.finish().unwrap();
        assert_eq!(s.extra.iter().filter(|&&t| t > 0).count(), 6);
        let mut next = s.contacts(GCD, DELAY, 12 * GCD);
        next.advance(27_500_000);
        assert_eq!(next.tracker.count(), 5);
        next.advance(1);
        assert_eq!(next.tracker.count(), 4);
        next.advance(4 * 1_500_001);
        assert_eq!(next.tracker.count(), 0);
        assert_eq!(next.tracker.extra, [0; EXTRA]);
    }

    #[test]
    fn contacts_cannot_finish_on_a_partial_third_or_invalid_clock() {
        let s = Tracker::default();
        for (unit, delay, duration) in [(0, 0, GCD), (GCD, DELAY, 0), (GCD, 2 * GCD, GCD)] {
            assert_eq!(
                s.contacts(unit, delay, duration).finish(),
                Err(Error::Stats)
            );
        }
        let mut contacts = s.contacts(GCD, DELAY, 12 * GCD);
        contacts.advance(GCD - 1);
        assert_eq!(contacts.finish(), Err(Error::Stats));
        contacts.advance(1);
        assert_eq!(contacts.finish().unwrap(), s);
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
