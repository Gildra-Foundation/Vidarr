//! Exact phase of one rolling bleed. The refresh law is the same as
//! markov/rolling.rs::Refresh (M70 action.cpp:4986–5004). A single path
//! can retain the next tick in the caller's units without interpolating phases.
use crate::Error;

#[derive(Clone, Copy, Default, Debug)]
pub(super) struct Rolling {
    period: u64,
    ticks: u64,
    next: u64,
    remaining: u64,
    weight: f64,
}

impl Rolling {
    // Never merge states only because their total pending weight
    // agrees. Both the next deadline and the weight per tick matter.
    pub(super) fn key(self) -> [u64; 5] {
        [
            self.period,
            self.ticks,
            self.next,
            self.remaining,
            self.weight.to_bits(),
        ]
    }

    pub(super) fn active(&self) -> bool {
        self.remaining != 0
    }

    /// Pending full-tick equivalents, before any tick-time modifiers.
    pub(super) fn remaining_weight(&self) -> f64 {
        self.remaining as f64 * self.weight
    }

    /// Apply at the left boundary, pay ticks in (0, elapsed] and
    /// return active time in those same units. The caller values each full tick at
    /// its own offset, including any intervening changes in buffs.
    pub(super) fn advance(
        &mut self,
        period: u64,
        ticks: u64,
        apply: bool,
        elapsed: u64,
        mut tick: impl FnMut(u64, f64),
    ) -> Result<u64, Error> {
        if period == 0 || ticks == 0 {
            return Err(Error::Stats);
        }
        if self.remaining == 0 {
            // Validate even a full-period refresh before accepting a new
            // clock. Each possible count must convert exactly to f64.
            let count = ticks.checked_add(1).ok_or(Error::Overflow)?;
            if count > 1 << f64::MANTISSA_DIGITS || count.checked_mul(period).is_none() {
                return Err(Error::Overflow);
            }
            if !apply {
                return Ok(0);
            }
            *self = Self {
                period,
                ticks,
                next: period,
                remaining: ticks,
                weight: 1.,
            };
        } else if (period, ticks) != (self.period, self.ticks) {
            // Deep Wounds has a fixed unhasted period and base duration.
            return Err(Error::Stats);
        } else if apply {
            // Preserve the pending tick's offset. The new duration ends
            // exactly 'ticks' periods after that tick, even on a late refresh.
            let total = self.remaining_weight() + ticks as f64;
            if !total.is_finite() {
                return Err(Error::Overflow);
            }
            self.remaining = ticks + 1;
            self.weight = total / self.remaining as f64;
        }

        if elapsed < self.next {
            self.next -= elapsed;
            return Ok(elapsed);
        }

        // All offsets are bounded by the validated (ticks + 1) * period.
        let paid = self.remaining.min(1 + (elapsed - self.next) / period);
        for i in 0..paid {
            tick(self.next + i * period, self.weight);
        }
        self.remaining -= paid;
        if self.remaining == 0 {
            let active = self.next + (paid - 1) * period;
            *self = Self::default();
            Ok(active)
        } else {
            self.next = self.next + paid * period - elapsed;
            Ok(elapsed)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const SEC: u64 = 1_000_000;

    fn close(x: f64, y: f64) {
        assert!((x - y).abs() <= 1e-11 * y.abs().max(1.), "{x} vs {y}");
    }

    #[test]
    fn refresh_retains_half_period_and_revalues_each_payment() {
        // Same example as the stationary solver with a different value
        // on the first tick of the second interval.
        let mut clock = Rolling::default();
        let mut paid = Vec::new();
        let active = clock
            .advance(SEC, 6, true, 5 * SEC / 2, |t, w| paid.push((t, w)))
            .unwrap();
        assert_eq!(active, 5 * SEC / 2);
        assert_eq!(paid, [(SEC, 1.), (2 * SEC, 1.)]);
        close(clock.remaining_weight(), 4.);
        paid.clear();
        let active = clock
            .advance(SEC, 6, true, 17 * SEC / 2, |t, w| paid.push((t, w)))
            .unwrap();
        assert_eq!(active, 13 * SEC / 2);
        assert_eq!(paid.len(), 7);
        let mut damage = 2.;
        for (i, (t, w)) in paid.into_iter().enumerate() {
            assert_eq!(t, SEC / 2 + i as u64 * SEC);
            close(w, 10. / 7.);
            damage += w * if i == 0 { 5. } else { 2. };
        }
        close(damage, 2. + 17. * 10. / 7.);
        assert_eq!(clock.remaining_weight(), 0.);
        assert_eq!(
            clock.advance(SEC, 6, false, u64::MAX, |_, _| unreachable!()),
            Ok(0)
        );
    }

    #[test]
    fn expiry_belongs_to_the_preceding_interval_even_one_microsecond_apart() {
        let mut early = Rolling::default();
        early.advance(SEC, 6, true, 6 * SEC - 1, |_, _| {}).unwrap();
        let mut exact = early;
        assert_eq!(
            exact.advance(SEC, 6, false, 1, |t, w| assert_eq!((t, w), (1, 1.))),
            Ok(1)
        );
        assert_eq!(exact.remaining_weight(), 0.);
        let mut a = Vec::new();
        let mut b = Vec::new();
        early
            .advance(SEC, 6, true, SEC, |t, w| a.push((t, w)))
            .unwrap();
        exact
            .advance(SEC, 6, true, SEC, |t, w| b.push((t, w)))
            .unwrap();
        assert_eq!(a, [(1, 1.)]);
        assert_eq!(b, [(SEC, 1.)]);
        assert_eq!(early.remaining_weight(), 6.);
        assert_eq!(exact.remaining_weight(), 5.);
    }

    #[test]
    fn every_prefix_conserves_emitted_and_pending_weight() {
        let mut clock = Rolling::default();
        let mut applied = 0.;
        let mut emitted = 0.;
        let period = 999_983;
        for i in 0..1024 {
            let apply = i % 3 != 2;
            let elapsed = (i * 712_331) % (2 * period);
            if apply {
                applied += 6.;
            }
            let mut last = 0;
            let active = clock
                .advance(period, 6, apply, elapsed, |t, w| {
                    assert!(last < t && t <= elapsed);
                    last = t;
                    emitted += w;
                })
                .unwrap();
            assert!(last <= active && active <= elapsed);
            close(emitted + clock.remaining_weight(), applied);
        }
        clock
            .advance(period, 6, false, u64::MAX, |_, w| emitted += w)
            .unwrap();
        close(emitted, applied);
        assert_eq!(clock.remaining_weight(), 0.);
    }

    #[test]
    fn splitting_a_hold_preserves_submillisecond_phase_and_weight() {
        let mut whole = Rolling::default();
        whole
            .advance(37, 3, true, 0, |_, _| unreachable!())
            .unwrap();
        whole
            .advance(37, 3, true, 11, |_, _| unreachable!())
            .unwrap();
        let mut split = whole;
        let mut a = Vec::new();
        let mut b = Vec::new();
        let active = whole
            .advance(37, 3, false, u64::MAX, |t, w| a.push((t, w)))
            .unwrap();
        let (mut begin, mut accrued) = (0, 0);
        for elapsed in [1, 25, 0, 37, 35, 3, 200] {
            accrued += split
                .advance(37, 3, false, elapsed, |t, w| b.push((begin + t, w)))
                .unwrap();
            begin += elapsed;
        }
        assert_eq!(a, [(26, 1.5), (63, 1.5), (100, 1.5), (137, 1.5)]);
        assert_eq!(a, b);
        assert_eq!((active, accrued), (137, 137));
    }

    #[test]
    fn reject_invalid_or_overflowing_inputs_before_payment() {
        let mut clock = Rolling::default();
        for (period, ticks, error) in [
            (0, 6, Error::Stats),
            (SEC, 0, Error::Stats),
            (1, u64::MAX, Error::Overflow),
            (u64::MAX, 1, Error::Overflow),
            (1, 1 << 53, Error::Overflow),
        ] {
            assert_eq!(
                clock.advance(period, ticks, true, 1, |_, _| unreachable!()),
                Err(error)
            );
            assert_eq!(clock.remaining_weight(), 0.);
        }
        let period = u64::MAX / 3;
        clock
            .advance(period, 2, true, 0, |_, _| unreachable!())
            .unwrap();
        for (p, n) in [(period - 1, 2), (period, 1)] {
            assert_eq!(
                clock.advance(p, n, true, u64::MAX, |_, _| unreachable!()),
                Err(Error::Stats)
            );
        }
        assert_eq!(clock.remaining_weight(), 2.);
        let mut paid = Vec::new();
        assert_eq!(
            clock.advance(period, 2, true, u64::MAX, |t, w| paid.push((t, w))),
            Ok(u64::MAX)
        );
        assert_eq!(
            paid,
            [
                (period, 4. / 3.),
                (2 * period, 4. / 3.),
                (u64::MAX, 4. / 3.)
            ]
        );
    }
}
