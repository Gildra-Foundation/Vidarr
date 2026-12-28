//! Asynchronous Berserk packets on the Thane decision lattice. A degree
//! lasts one third of a GCD. All offsets are thirds of a microsecond.
use crate::{fury::analytical::Failure, markov, spell, Error, Lifetime};

// sc_warrior.cpp:5793-5796. The first hit lands before the grant.
const LAG: u64 = 3_000;

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash, Debug)]
pub(in crate::fury::rotation) struct Mark {
    // Bit k represents Rampage (k + 1) degrees ago. The grant's age
    // is (k + 1) * unit - LAG. At 750 ms per GCD exactly 32 bits suffice.
    prior: u32,
    // At most one manual packet may be alive across decision boundaries.
    manual_left: u32,
}

#[derive(Clone, Copy)]
pub(in crate::fury::rotation) struct Clock {
    unit: u64,
    pub(in crate::fury::rotation) duration: u64,
    cap: u8,
    manual: u8,
    icd: u64,
    keep: u32,
}

#[derive(Clone, Copy)]
pub(in crate::fury::rotation) struct Window {
    clock: Clock,
    origin: u64,
    mark: Mark,
    delayed: bool,
    pub(in crate::fury::rotation) granted: u8,
}

impl Clock {
    pub(in crate::fury::rotation) fn new(unit: u64, manual: u8) -> Result<Self, Failure> {
        let buff = spell(1269349).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(ms)) = buff.timing.duration else {
            return Err(Error::Entry.into());
        };
        let duration = ms.checked_mul(3000).ok_or(Error::Overflow)?;
        let cap = u8::try_from(buff.max_stacks.ok_or(Error::Entry)?).map_err(|_| Error::Entry)?;
        let icd = spell(1269308)
            .and_then(|s| s.timing.internal_ms)
            .ok_or(Error::Entry)?
            .checked_mul(3000)
            .ok_or(Error::Overflow)?;
        // A previous Rampage takes a full GCD. Even its delayed grant
        // clears the shared ICD before the next possible manual cast.
        if unit <= LAG
            || duration > u64::from(u32::MAX)
            || unit >= duration
            || icd <= LAG
            || icd >= duration
            || 3 * unit < icd + LAG
            || cap == 0
            || manual > cap
        {
            return Err(Error::Stats.into());
        }
        let ages = (duration + LAG - 1) / unit;
        if ages > u64::from(u32::BITS) {
            return Err(Error::Stats.into());
        }
        Ok(Self {
            unit,
            duration,
            cap,
            manual,
            icd,
            keep: ((1u64 << ages) - 1) as u32,
        })
    }

    // Successive delayed grants are at least one full GCD apart. Their
    // equal lag cancels. In a half-open lifetime the maximum number is
    // ceil(duration / GCD), plus at most one manual package.
    pub(in crate::fury::rotation) fn levels(self) -> u8 {
        (self.duration.div_ceil(3 * self.unit) + u64::from(self.manual)).min(u64::from(self.cap))
            as u8
    }

    // One old manual grant can suppress a new delayed grant during the
    // ICD. The latter's entire lifetime must also have elapsed.
    pub(in crate::fury::rotation) fn memory(self) -> usize {
        (self.duration + LAG + self.icd).div_ceil(self.unit) as usize
    }

    pub(in crate::fury::rotation) fn interval(
        self,
        mut mark: Mark,
        first: bool,
        rampage: bool,
    ) -> Result<Window, Failure> {
        // A Rampage always holds for at least three degrees. Shorter
        // gaps are allowed after a manual grant followed by an idle wait.
        if mark.prior & 3 != 0 {
            return Err(markov::Error::InvalidLaw.into());
        }
        let manual = if first { self.manual } else { 0 };
        if manual > 0 {
            if mark.manual_left > 0 {
                return Err(markov::Error::InvalidLaw.into());
            }
            mark.manual_left = self.duration as u32;
        }
        // buff.cpp:822-824,2092-2098. Check readiness at the actual
        // delayed trigger, including equality at the end of the ICD.
        let delayed = rampage && u64::from(mark.manual_left) + self.icd <= self.duration + LAG;
        let window = Window {
            clock: self,
            origin: 0,
            mark,
            delayed,
            granted: manual + u8::from(delayed),
        };
        if window.count(0) > self.cap || (delayed && window.count(LAG) > self.cap) {
            // Overflow would replace the oldest packets in the game.
            // This clock admits only laws that stay within the cap.
            return Err(Error::Stats.into());
        }
        Ok(window)
    }
}

impl Mark {
    pub(in crate::fury::rotation) fn pending(self, clock: Clock) -> u64 {
        let mut left = u64::from(self.manual_left) * u64::from(clock.manual);
        let mut bits = self.prior;
        while bits != 0 {
            let age = u64::from(bits.trailing_zeros() + 1);
            left += clock.duration + LAG - age * clock.unit;
            bits &= bits - 1;
        }
        left
    }
}

impl Window {
    /// A subinterval observes the same delayed grant and deadlines.
    /// Only the parent advances the persistent mark.
    pub(in crate::fury::rotation) fn shifted(mut self, offset: u64) -> Self {
        self.origin += offset;
        self
    }

    pub(in crate::fury::rotation) fn count(self, t: u64) -> u8 {
        let t = self.origin + t;
        let end = self.clock.duration + LAG;
        let old = if t == 0 || self.mark.prior == 0 {
            self.mark.prior
        } else {
            let ages = (end - 1).saturating_sub(t) / self.clock.unit;
            self.mark.prior & ((1u64 << ages) - 1) as u32
        };
        old.count_ones() as u8
            + self.clock.manual * u8::from(t < u64::from(self.mark.manual_left))
            + u8::from(self.delayed && (LAG..end).contains(&t))
    }

    pub(in crate::fury::rotation) fn next(self, degree: u64) -> Mark {
        debug_assert_eq!(self.origin, 0);
        debug_assert!((1..=6).contains(&degree));
        let prior = (self.mark.prior << degree) | (u32::from(self.delayed) << (degree - 1));
        Mark {
            prior: prior & self.clock.keep,
            manual_left: u64::from(self.mark.manual_left).saturating_sub(degree * self.clock.unit)
                as u32,
        }
    }

    // Merge the already ordered expirations with the three other
    // boundaries. Coalesce coincident grants and expiries before emitting
    // a change. All deadlines use half-open [grant, expiry) semantics.
    fn cuts(self, length: u64) -> impl Iterator<Item = (u64, u8)> {
        let mut old = self.mark.prior;
        let mut manual = if self.mark.manual_left > 0 {
            u64::from(self.mark.manual_left)
        } else {
            length
        };
        let mut start = if self.delayed { LAG } else { length };
        let mut stop = if self.delayed {
            self.clock.duration + LAG
        } else {
            length
        };
        let mut count = self.count(0);
        std::iter::from_fn(move || loop {
            let age = u32::BITS - old.leading_zeros();
            let expiry = if age > 0 {
                self.clock.duration + LAG - u64::from(age) * self.clock.unit
            } else {
                length
            };
            let t = expiry.min(manual).min(start).min(stop);
            if t >= length {
                return None;
            }
            let before = count;
            if t == expiry {
                old ^= 1 << (age - 1);
                count -= 1;
            }
            if t == manual {
                manual = length;
                count -= self.clock.manual;
            }
            if t == start {
                start = length;
                count += 1;
            }
            if t == stop {
                stop = length;
                count -= 1;
            }
            if before != count {
                return Some((t, count));
            }
        })
    }

    pub(in crate::fury::rotation) fn changes(self, length: u64) -> impl Iterator<Item = u64> {
        self.cuts(length).map(|(t, _)| t)
    }

    pub(in crate::fury::rotation) fn integrals(self, length: u64) -> [u64; 2] {
        let mut stacks = 0;
        let mut active = 0;
        let mut left = 0;
        let mut n = self.count(0);
        for (t, after) in self.cuts(length).chain(std::iter::once((length, 0))) {
            stacks += (t - left) * u64::from(n);
            active += (t - left) * u64::from(n > 0);
            left = t;
            n = after;
        }
        [stacks, active]
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shifted_window_keeps_original_expiry_even_at_equality() {
        let c = Clock::new(1_333_333, 2).unwrap();
        let base = c.interval(Mark::default(), true, false).unwrap();
        let offset = 1_714_299;
        let part = base.shifted(offset);
        assert_eq!(part.count(c.duration - offset - 1), 2);
        assert_eq!(part.count(c.duration - offset), 0);
        assert_eq!(part.shifted(3).count(5), base.count(offset + 8));
    }

    #[test]
    fn bound_uses_half_open_intervals_and_caps_extreme_haste() {
        for (unit, ordinary, manual) in [
            (1_500_000, 6, 9),
            (1_333_334, 6, 9),
            (1_333_333, 7, 10),
            (1_000_000, 8, 10),
            (750_000, 10, 10),
        ] {
            assert_eq!(Clock::new(unit, 0).unwrap().levels(), ordinary);
            assert_eq!(Clock::new(unit, 3).unwrap().levels(), manual);
        }
    }

    #[test]
    fn exact_icd_boundary_including_a_short_idle_after_activation() {
        for unit in [1_496_999, 1_497_000, 1_497_001] {
            let clock = Clock::new(unit, 3).unwrap();
            assert_eq!(
                (clock.cap, clock.duration, clock.icd),
                (10, 24_000_000, 1_500_000)
            );
            let hit = clock.interval(Mark::default(), true, true).unwrap();
            assert_eq!(hit.granted, 3);
            assert_eq!(hit.count(LAG), 3);
            let wait = clock.interval(Mark::default(), true, false).unwrap();
            let next = clock.interval(wait.next(1), false, true).unwrap();
            let delayed = u8::from(unit >= 1_497_000);
            assert_eq!(next.granted, delayed);
            assert_eq!(next.count(LAG - 1), 3);
            assert_eq!(next.count(LAG), 3 + delayed);
        }
    }

    #[test]
    fn simultaneous_grant_and_expiry_have_no_net_cut() {
        let c = Clock::new(1_000_000, 0).unwrap();
        let mark = Mark {
            prior: 1 << 23,
            manual_left: 0,
        };
        let w = c.interval(mark, false, true).unwrap();
        let end = c.duration + LAG;
        assert_eq!(w.count(0), 1);
        assert_eq!(w.count(LAG), 1);
        assert_eq!(w.count(end - 1), 1);
        assert_eq!(w.count(end), 0);
        assert!(w.changes(end).next().is_none());
        assert_eq!(w.changes(end + 1).collect::<Vec<_>>(), [end]);
        assert_eq!(w.integrals(end + 1), [end, end]);
        assert_eq!(w.integrals(0), [0, 0]);
        assert_eq!(w.count(u64::MAX), 0);
    }

    #[test]
    fn manual_and_delayed_overflow_fail_without_discarding_old_stacks() {
        let c = Clock::new(750_000, 3).unwrap();
        let prior = (1..=7).fold(0, |bits, i| bits | 1 << (3 * i - 1));
        let mark = Mark {
            prior,
            manual_left: 0,
        };
        let w = c.interval(mark, true, true).unwrap();
        assert_eq!(w.count(0), 10);
        assert_eq!(w.granted, 3);
        assert!(c.interval(w.next(3), false, true).is_err());
        assert!(c
            .interval(
                Mark {
                    prior: prior | 1 << 23,
                    ..mark
                },
                true,
                false
            )
            .is_err());
        assert!(c.interval(w.next(3), true, false).is_err());
        assert!(c.interval(Mark { prior: 1, ..mark }, true, false).is_err());
        assert!(Clock::new(0, 0).is_err());
        assert!(Clock::new(700_000, 0).is_err());
        assert!(Clock::new(750_000, 11).is_err());
    }

    #[test]
    fn fractional_intervals_match_absolute_grant_deadlines_and_stack_time() {
        for unit in [750_000, 900_001, 999_999, 1_111_111, 1_499_999, 1_500_000] {
            for manual in [0, 3] {
                let c = Clock::new(unit, manual).unwrap();
                let mut now = 0;
                let mut mark = Mark::default();
                let mut ready = 0;
                let mut packets = Vec::new();
                // One full GCD for each Rampage. Idle intervals vary by
                // one third of a GCD and can straddle multiple expiries.
                for (i, d) in [1, 3, 2, 3, 4, 3, 5, 3, 6, 3, 3, 3, 2, 5, 1, 6]
                    .into_iter()
                    .cycle()
                    .take(128)
                    .enumerate()
                {
                    let first = i % 32 == 0;
                    let hit = d == 3;
                    let w = c.interval(mark, first, hit).unwrap();
                    let mut granted = 0;
                    for (at, n) in [(now, manual * u8::from(first)), (now + LAG, u8::from(hit))] {
                        if n > 0 && at >= ready {
                            packets.push((at, at + c.duration, n));
                            granted += n;
                            ready = at + c.icd;
                        }
                    }
                    assert_eq!(granted, w.granted);
                    let count = |t| {
                        packets
                            .iter()
                            .filter(|&&(a, b, _)| a <= t && t < b)
                            .map(|p| p.2)
                            .sum::<u8>()
                    };
                    let length = d * unit;
                    let mut cuts: Vec<_> = packets
                        .iter()
                        .flat_map(|&(a, b, _)| [a, b])
                        .filter(|&t| t > now && t < now + length && count(t - 1) != count(t))
                        .map(|t| t - now)
                        .collect();
                    cuts.sort_unstable();
                    cuts.dedup();
                    assert_eq!(w.changes(length).collect::<Vec<_>>(), cuts);
                    let mut expected = [0; 2];
                    let mut begin = 0;
                    for end in cuts.into_iter().chain([length]) {
                        let n = count(now + begin);
                        assert!(n <= c.levels());
                        assert_eq!(w.count(begin), n);
                        assert_eq!(w.count(end - 1), n);
                        expected[0] += u64::from(n) * (end - begin);
                        expected[1] += u64::from(n > 0) * (end - begin);
                        begin = end;
                    }
                    assert_eq!(w.integrals(length), expected);
                    let next = w.next(d);
                    assert_eq!(
                        mark.pending(c) + u64::from(granted) * c.duration,
                        expected[0] + next.pending(c)
                    );
                    mark = next;
                    now += length;
                    assert_eq!(w.count(length), count(now));
                }
                for _ in 0..c.memory() {
                    mark = c.interval(mark, false, false).unwrap().next(1);
                }
                assert_eq!(mark, Mark::default());
            }
        }
    }
}
