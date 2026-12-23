//! Real procs per minute, with SimC's capped bad-luck accumulation.
//! Call only on eligible events. Rate includes current stat and equipment multipliers.
use crate::{Error, Ms};

#[derive(Debug, Clone, Default)]
pub struct RealPpm {
    last_attempt: Ms,
    accumulated: Ms,
    next: Ms,
}

impl RealPpm {
    pub fn attempt(
        &mut self,
        now: Ms,
        rate: f64,
        icd: Ms,
        protection: bool,
        roll: impl FnOnce(f64) -> bool,
    ) -> Result<bool, Error> {
        if !rate.is_finite() || rate < 0. {
            return Err(Error::InvalidAmount);
        }
        if now < self.last_attempt {
            return Err(Error::NonAdvancing);
        }
        if now == self.last_attempt || now < self.next || rate == 0. {
            return Ok(false);
        }
        let elapsed = (now - self.last_attempt).min(3500);
        let accumulated = (self.accumulated + elapsed).min(1_000_000);
        let factor = if protection {
            (1. + 3. * (accumulated as f64 * rate / 60_000. - 1.5)).max(1.)
        } else {
            1.
        };
        let chance = (rate * (elapsed as f64 / 60_000.) * factor).min(1.);
        let success = roll(chance);
        if success {
            self.next = now.checked_add(icd).ok_or(Error::Duration)?;
        }
        self.last_attempt = now;
        self.accumulated = if success { 0 } else { accumulated };
        Ok(success)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sudden_death_trace() {
        let mut timer = RealPpm::default();
        let rate = 1.7 * 1.0075;
        for (ms, chance, proc) in [
            (0, 0., false),
            (1494, 4.26475, false),
            (2986, 4.25904, true),
            (2986, 0., false),
            (4479, 0., false),
            (5970, 0., false),
            (7465, 9.99104, false),
            (8957, 4.25904, false),
        ] {
            let mut observed = 0.;
            let result = timer
                .attempt(ms, rate, 3000, true, |p| {
                    observed = p * 100.;
                    proc
                })
                .unwrap();
            assert_eq!(result, proc);
            assert!((observed - chance).abs() < 0.000005);
        }
    }
    #[test]
    fn long_gaps_do_not_earn_extra_attempt_time() {
        let mut timer = RealPpm::default();
        for i in 1..=4 {
            timer
                .attempt(i * 10000, 10., 0, true, |p| {
                    let expected = [0.0_f64, 7. / 12., 7. / 12., (7. / 12.) * 1.75, 1.][i as usize]
                        .min(1.0_f64);
                    assert!((p - expected).abs() < 1e-12);
                    i == 4
                })
                .unwrap();
        }
        assert_eq!(timer.accumulated, 0);
        assert_eq!(
            timer.attempt(1, 1., 0, true, |_| false),
            Err(Error::NonAdvancing)
        );
    }
}
