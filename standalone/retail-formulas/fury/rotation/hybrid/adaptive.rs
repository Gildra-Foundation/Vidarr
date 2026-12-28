//! Size one confirmation run from the uncertainty of paired gains.
//! The pilot selects the budget only. Its draws never enter the result.
use super::{Budget, Error, Estimate, Failure, Gain, Storm, Stream};

#[derive(Clone, Copy, Debug)]
pub struct Precision {
    /// Target sampling standard error in percentage points, not a bound
    /// on systematic error or confidence interval width.
    pub target_se_pp: f64,
    pub min_batches: usize,
    pub max_batches: usize,
}

#[derive(Debug)]
pub struct Refinement {
    pub pilot_gains: Vec<Gain>,
    pub confirmation: Budget,
    pub estimates: Vec<Estimate>,
    pub gains: Vec<Gain>,
    /// True only when every observed confirmation SE meets the target.
    pub met: bool,
}

impl Precision {
    pub(super) fn confirmation_seed(self, seed: u64, pilot: usize) -> Result<u64, Failure> {
        if !self.target_se_pp.is_finite()
            || self.target_se_pp <= 0.
            || self.min_batches < 2
            || self.max_batches < self.min_batches
        {
            return Err(Error::Stats.into());
        }
        Ok(Stream::following_seed(seed, pilot, self.max_batches).ok_or(Error::Stats)?)
    }

    pub(super) fn size(self, n: usize, worst_se_pp: f64) -> usize {
        let factor = worst_se_pp / self.target_se_pp;
        let needed = (n as f64 * factor * factor).ceil();
        (needed as usize).clamp(self.min_batches, self.max_batches)
    }
}

impl Storm {
    /// Pass all candidates for a single phase, baseline first. The noisiest
    /// difference sets one fixed budget so that every pair shares the same
    /// baseline batches. Check `met` before using the ranking.
    pub fn compare_adaptive(
        models: &[Self],
        pilot: Budget,
        goal: Precision,
        workers: usize,
    ) -> Result<Refinement, Failure> {
        let seed = goal.confirmation_seed(pilot.seed, pilot.batches)?;
        let (_, pilot_gains) = Self::compare(models, pilot, workers)?;
        let worst = pilot_gains
            .iter()
            .map(|g| g.standard_error_pp)
            .fold(0., f64::max);
        let confirmation = Budget {
            seed,
            batches: goal.size(pilot.batches, worst),
            ..pilot
        };
        let (estimates, gains) = Self::compare(models, confirmation, workers)?;
        let met = gains
            .iter()
            .all(|g| g.standard_error_pp <= goal.target_se_pp);
        Ok(Refinement {
            pilot_gains,
            confirmation,
            estimates,
            gains,
            met,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn size_rounds_up_and_respects_both_limits() {
        let bounds = Precision {
            target_se_pp: 0.125,
            min_batches: 16,
            max_batches: 64,
        };
        assert_eq!(bounds.size(8, 0.), 16);
        assert_eq!(bounds.size(8, 0.25), 32);
        assert_eq!(bounds.size(8, 0.251), 33);
        assert_eq!(bounds.size(8, f64::MAX), 64);
    }
}
