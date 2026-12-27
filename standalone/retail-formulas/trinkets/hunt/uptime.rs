//! Expected time in the Hunt aura for a stationary, continuously attacking
//! Slayer. This solves a renewal integral, without combat events or RNG.
use super::Deck;
use std::sync::LazyLock;

impl Deck {
    /// Fraction in [0, 1] over 120 seconds, starting without a buff.
    ///
    /// The common 1252457 trigger has no haste or crit scaling. Target race
    /// determines which rating is granted, never the probability of a proc.
    /// This is the dense-attempt limit. It does not model downtime or sparse
    /// attacks, for which the gaps between eligible events matter.
    pub fn expected_uptime_120s(self) -> f64 {
        static FRACTION: LazyLock<f64> = LazyLock::new(|| {
            let rule = &crate::HUNT;
            let unit_ms = 60_000. / rule.rate;
            let horizon = 120_000. / unit_ms;
            let duration = rule.duration as f64 / unit_ms;
            // Both grids place the BLP and aura boundaries on nodes.
            let coarse = fraction::<256>(horizon, duration, 3.);
            let fine = fraction::<512>(horizon, duration, 3.);
            // Cancel the leading quadratic trapezoidal error.
            (4. * fine - coarse) / 3.
        });
        *FRACTION
    }
}

// Time is measured in nominal proc intervals (15 seconds for Hunt).
// M70 sim/proc_rng.cpp:48-119. For increasingly frequent eligible events,
// the hazard is h(t)=1+slope*max(t-1.5,0). After a successful proc the waiting
// time restarts at zero. Its density is h(t) * exp(-integral(h)).
fn density(t: f64, slope: f64) -> f64 {
    let extra = (t - 1.5).max(0.);
    (1. + slope * extra) * (-t - 0.5 * slope * extra * extra).exp()
}

fn fraction<const N: usize>(horizon: f64, duration: f64, slope: f64) -> f64 {
    let step = horizon / N as f64;
    assert!(duration <= 1.5 && step > 0. && step < 2.);
    // The initial proc contributes only until expiry, refresh or fight end.
    // Hunt expires before BLP starts, so survival in this window is exp(-t).
    let initial = |t: f64| -(-t.min(duration)).exp_m1();
    let weights: [f64; N] = std::array::from_fn(|i| step * density(i as f64 * step, slope));
    let mut active = [0.; N];
    // A(t) = initial(t) + integral_0^t density(s) A(t-s) ds.
    // A(0)=0. Move the endpoint weight on A(t) to the left-hand side.
    for i in 0..N {
        let renewals = weights[1..i + 1]
            .iter()
            .zip(active[..i].iter().rev())
            .map(|(weight, value)| weight * value)
            .sum::<f64>();
        active[i] = (initial((i + 1) as f64 * step) + renewals) / (1. - weights[0] / 2.);
    }
    // A starts just after a success. The pull has exactly the same waiting
    // law but no initial aura, so remove that first contribution.
    (active[N - 1] - initial(horizon)) / horizon
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::enchants::Hunt;

    #[test]
    fn constant_hazard_agrees_with_exact_poisson_coverage() {
        // At time t a Poisson aura is present iff there was at least one
        // proc in the preceding min(t, duration) interval.
        for horizon in [0.5_f64, 1., 8.] {
            let window = horizon.min(1.);
            let covered = -(-window).exp_m1();
            let exact = (window - covered + (horizon - window) * covered) / horizon;
            let value =
                (4. * fraction::<512>(horizon, 1., 0.) - fraction::<256>(horizon, 1., 0.)) / 3.;
            assert!((value - exact).abs() < 2e-7);
        }
    }

    #[test]
    fn hunt_blp_begins_after_the_buff_and_is_independent_of_race() {
        assert_eq!(density(1.5, 3.), density(1.5, 0.));
        assert!(density(1.6, 3.) > density(1.6, 0.));
        assert_eq!(fraction::<256>(1.5, 1., 3.), fraction::<256>(1.5, 1., 0.));
        let refined = (4. * fraction::<1024>(8., 1., 3.) - fraction::<512>(8., 1., 3.)) / 3.;
        for mode in [Hunt::Beast, Hunt::Humanoid, Hunt::Raid] {
            let actual = Deck::checked(245829, 220, &[13669], mode)
                .unwrap()
                .expected_uptime_120s();
            assert!(actual > fraction::<256>(8., 1., 0.) && actual < 1.);
            assert!((actual - refined).abs() < 2e-8);
        }
    }
}
