//! Compare ratios measured on matched groups. Individual DPS means may
//! use different sample sizes and are unsuitable for ordering close pairs.
use super::{super::Gain, Error, Failure, Horizon};

#[derive(Debug, Copy, Clone, PartialEq)]
pub struct Standing {
    /// Index in the original candidate array. Zero is the equipped baseline.
    pub index: usize,
    /// All paired gains expressed on the same baseline for display.
    pub paired_dps: f64,
    pub gain_pct: f64,
    pub standard_error_pp: f64,
    /// Inside the requested shortlist or still able to reach it within
    /// the specified uncertainty bands. Always verify the baseline too.
    pub contender: bool,
}

impl Horizon {
    /// Sort by the paired gain against a common reference. Never use a
    /// different denominator to reconstruct a gain from two marginal DPS.
    /// The bands guide extra work. They are not simultaneous confidence
    /// bounds and say nothing about missing mechanics.
    pub fn standings(
        reference_dps: f64,
        gains: &[Gain],
        top: usize,
        width: f64,
    ) -> Result<Vec<Standing>, Failure> {
        if top == 0
            || !width.is_finite()
            || width < 0.
            || !reference_dps.is_finite()
            || reference_dps <= 0.
        {
            return Err(Error::Stats.into());
        }
        let mut rows = Vec::with_capacity(gains.len() + 1);
        rows.push(Standing {
            index: 0,
            paired_dps: reference_dps,
            gain_pct: 0.,
            standard_error_pp: 0.,
            contender: true,
        });
        for (i, g) in gains.iter().enumerate() {
            let paired_dps = reference_dps * (1. + g.percent / 100.);
            let spread = g.standard_error_pp * width;
            if g.percent < -100.
                || g.standard_error_pp < 0.
                || !paired_dps.is_finite()
                || !(g.percent - spread).is_finite()
                || !(g.percent + spread).is_finite()
            {
                return Err(Error::Stats.into());
            }
            rows.push(Standing {
                index: i + 1,
                paired_dps,
                gain_pct: g.percent,
                standard_error_pp: g.standard_error_pp,
                contender: true,
            });
        }
        rows.sort_by(|a, b| b.gain_pct.partial_cmp(&a.gain_pct).unwrap());
        if top < rows.len() {
            // k candidates with a larger lower bound rule out a challenger.
            // Retain equality, even for exact ties with zero measured noise.
            let mut lower: Vec<_> = rows
                .iter()
                .map(|r| r.gain_pct - width * r.standard_error_pp)
                .collect();
            let cutoff = *lower
                .select_nth_unstable_by(top - 1, |a, b| b.total_cmp(a))
                .1;
            for r in &mut rows[top..] {
                r.contender = r.gain_pct + width * r.standard_error_pp >= cutoff;
            }
        }
        Ok(rows)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn gain(percent: f64, standard_error_pp: f64) -> Gain {
        Gain {
            percent,
            standard_error_pp,
            unpaired_error_pp: 0.,
        }
    }

    #[test]
    fn exact_ties_and_wide_outsiders_survive_the_cut() {
        let gains = [gain(2., 0.), gain(2., 0.), gain(1., 0.5), gain(1.9, 0.)];
        let r = Horizon::standings(1000., &gains, 1, 2.).unwrap();
        assert_eq!(
            r.iter().map(|s| s.index).collect::<Vec<_>>(),
            [1, 2, 4, 3, 0]
        );
        assert_eq!(
            r.iter().map(|s| s.contender).collect::<Vec<_>>(),
            [true, true, false, true, false]
        );
        assert_eq!(r[0].paired_dps, 1020.);
        assert!(Horizon::standings(1000., &[gain(0., f64::NAN)], 1, 2.).is_err());
        assert!(Horizon::standings(1000., &gains, 0, 2.).is_err());
    }

    #[test]
    fn a_ratio_is_compared_to_its_matching_reference_prefix() {
        // Marginal estimates 990 and 995 would reverse the two candidates.
        let g = [
            gain(100. * (990. / 990. - 1.), 0.),
            gain(100. * (995. / 1000. - 1.), 0.),
        ];
        let r = Horizon::standings(1000., &g, 2, 2.).unwrap();
        assert_eq!(r[1].index, 1);
        assert_eq!(r[1].paired_dps, 1000.);
        assert!(!r[2].contender);
    }
}
