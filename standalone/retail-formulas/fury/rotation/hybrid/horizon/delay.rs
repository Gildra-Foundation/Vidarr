//! Opening off-hand delay for a stationary Charge. The offset is drawn
//! once, not renewed on each swing. All later deadlines are deterministic.
use super::{Error, Schedule};

#[derive(PartialEq, Debug)]
pub(super) struct Delay {
    // Descending delay, accumulating even small upper tail masses first.
    rows: Vec<(u64, f64, f64)>,
}

impl Delay {
    pub(super) const FIRST_MS: u64 = 10;

    pub(super) fn charge(clock: Schedule) -> Result<Self, Error> {
        // M70 melee_t::execute_time: truncated N(50,25²) ms on
        // [10, half a swing]. The positive delay is truncated to ms.
        // Above 1024 ms even the unnormalized density underflows f64.
        let end = clock.off_period_us() / 2000;
        if end <= Self::FIRST_MS {
            return Err(Error::Stats);
        }
        let mut rows = Vec::new();
        let mut sum = 0.;
        for ms in (Self::FIRST_MS..end.min(1024)).rev() {
            // Four-point Gauss-Legendre on one millisecond (0.04 sigma).
            // Normalization cancels both the Gaussian constant and width.
            let mid = (ms as f64 + 0.5 - 50.) / 25.;
            let density = |z: f64| (-0.5 * z * z).exp();
            let pair = |x: f64| density(mid - x / 50.) + density(mid + x / 50.);
            let weight = 0.34785484513745385 * pair(0.8611363115940526)
                + 0.6521451548625461 * pair(0.3399810435848563);
            if weight > 0. {
                sum += weight;
                rows.push((ms, weight, sum));
            }
        }
        for (_, p, cdf) in &mut rows {
            *p /= sum;
            *cdf /= sum;
        }
        Ok(Self { rows })
    }

    pub(super) fn offsets(&self) -> impl Iterator<Item = (u64, f64)> + '_ {
        self.rows.iter().map(|&(ms, p, _)| (ms, p))
    }

    pub(super) fn offset(&self, u: f64) -> u64 {
        debug_assert!((0. ..1.).contains(&u));
        self.rows[self.rows.partition_point(|&(_, _, cdf)| cdf <= u)].0
    }
}
