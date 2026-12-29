//! One independent observation is a pair of batches with the same stream.
//! Aggregate damage and duration separately on each side before taking ratios.

mod differences;
pub(super) use differences::{Differences, Errors};

/// Local columns and requested edges for one predeclared prefix.
/// Column zero is always the equipped model from the shared input.
pub(super) struct Prefix {
    pub groups: usize,
    pub models: Vec<usize>,
    pub edges: Vec<(usize, usize)>,
    pub differences: std::collections::BTreeSet<(usize, usize)>,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Gain {
    pub percent: f64,
    pub standard_error_pp: f64,
    /// Counterfactual SE with only the between-build covariance removed.
    pub unpaired_error_pp: f64,
}

#[derive(Default)]
pub(super) struct Pairs {
    n: f64,
    totals: [f64; 4],
    // R'R is the centered sum of outer products of [D0,T0,D1,T1].
    root: [[f64; 4]; 4],
    invalid: bool,
}

impl Pairs {
    pub(super) fn add(&mut self, baseline: (f64, f64), variant: (f64, f64)) {
        let x = [baseline.0, baseline.1, variant.0, variant.1];
        if x.iter().any(|v| !v.is_finite() || *v < 0.) || baseline.1 == 0. || variant.1 == 0. {
            self.invalid = true;
            return;
        }
        let n = self.n;
        self.n += 1.;
        if n == 0. {
            self.totals = x;
            return;
        }
        // Welford adds u'u. Fold u into R by Givens rotations so nearly
        // equal paired effects do not require subtracting large variances.
        let w = (n / self.n).sqrt();
        let mut u = [0.; 4];
        for i in 0..4 {
            u[i] = w * (x[i] - self.totals[i] / n);
            self.totals[i] += x[i];
        }
        for (i, row) in self.root.iter_mut().enumerate() {
            if u[i] == 0. {
                continue;
            }
            let r = row[i].hypot(u[i]);
            let (c, s) = (row[i] / r, u[i] / r);
            row[i] = r;
            for j in i + 1..4 {
                let (a, b) = (row[j], u[j]);
                row[j] = c * a + s * b;
                u[j] = c * b - s * a;
            }
        }
    }

    pub(super) fn finish(self) -> Option<Gain> {
        let [d0, t0, d1, t1] = self.totals;
        if self.invalid || self.n < 2. || d0 == 0. || self.totals.iter().any(|v| !v.is_finite()) {
            return None;
        }
        if d1 == 0. {
            return Some(Gain {
                percent: -100.,
                standard_error_pp: 0.,
                unpaired_error_pp: 0.,
            });
        }
        let (q0, q1) = (d0 / t0, d1 / t1);
        // Keep the part lost to division when the two DPS values nearly agree.
        let delta = (-q0).mul_add(t1, d1) / t1 - (-q0).mul_add(t0, d0) / t0;
        let percent = 100. * (delta / q0);
        let (mut paired, mut separate) = (0_f64, 0_f64);
        // Project each row onto the two blocks of the ratio gradient.
        // Totals already divide each contribution by n, leaving n/(n-1).
        for [a, b, c, d] in self.root {
            let base = (-q0).mul_add(b, a) / t0 * (q1 / q0);
            let changed = (-q1).mul_add(d, c) / t1;
            paired = paired.hypot(changed - base);
            separate = separate.hypot(changed).hypot(base);
        }
        let scale = 100. * (self.n / (self.n - 1.)).sqrt();
        let standard_error_pp = scale * (paired / q0);
        let unpaired_error_pp = scale * (separate / q0);
        [percent, standard_error_pp, unpaired_error_pp]
            .iter()
            .all(|v| v.is_finite())
            .then_some(Gain {
                percent,
                standard_error_pp,
                unpaired_error_pp,
            })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(x: f64, y: f64) {
        assert!((x - y).abs() <= 1e-12 * y.abs().max(1.), "{x} vs {y}");
    }

    #[test]
    fn unequal_durations_match_direct_centered_linearization() {
        let rows = [
            [10., 1., 24., 2.],
            [50., 3., 56., 2.],
            [16., 2., 9., 1.],
            [20., 1., 36., 3.],
            [9., 1., 30., 2.],
            [15., 2., 45., 5.],
        ];
        let mut pairs = Pairs::default();
        for [a, b, c, d] in rows {
            pairs.add((a, b), (c, d));
        }
        let gain = pairs.finish().unwrap();
        // Aggregate DPS is 120/10 and 200/15. The gradients below are applied
        // directly to the original observations, without a covariance matrix.
        let ratio = (200. / 15.) / (120. / 10.);
        let (mut joint, mut independent) = (0., 0.);
        for [a, b, c, d] in rows {
            let x = a / 120. - b / 10.;
            let y = c / 200. - d / 15.;
            joint += (y - x) * (y - x);
            independent += x * x + y * y;
        }
        close(gain.percent, 100. * (ratio - 1.));
        close(
            gain.standard_error_pp,
            100. * ratio * (joint * 6_f64 / 5.).sqrt(),
        );
        close(
            gain.unpaired_error_pp,
            100. * ratio * (independent * 6_f64 / 5.).sqrt(),
        );
    }

    #[test]
    fn pairing_may_reduce_or_increase_the_error() {
        for (other, se) in [([1., 3.], 0.), ([3., 1.], 100.)] {
            let mut pairs = Pairs::default();
            pairs.add((1., 1.), (other[0], 1.));
            pairs.add((3., 1.), (other[1], 1.));
            let result = pairs.finish().unwrap();
            close(result.percent, 0.);
            close(result.standard_error_pp, se);
            close(result.unpaired_error_pp, 50. * 2_f64.sqrt());
        }
    }

    #[test]
    fn tiny_difference_survives_shared_variation() {
        let mut pairs = Pairs::default();
        let epsilon = 2_f64.powi(-34);
        for x in [1., 3., 2., 4.] {
            pairs.add((x, 1.), (x + epsilon, 1.));
        }
        let g = pairs.finish().unwrap();
        close(g.percent, 40. * epsilon);
        // The paired contrast is 100 * epsilon / mean(x).
        close(g.standard_error_pp, 16. * epsilon * (5_f64 / 12.).sqrt());
        assert!(g.unpaired_error_pp > 10.);
    }

    #[test]
    fn rejects_incomplete_or_invalid_pairs_and_undefined_baseline() {
        let mut one = Pairs::default();
        one.add((1., 1.), (1., 1.));
        assert!(one.finish().is_none());
        for bad in [
            (1., 0.),
            (1., -1.),
            (-1., 1.),
            (1., f64::INFINITY),
            (f64::NAN, 1.),
        ] {
            let mut pairs = Pairs::default();
            pairs.add((1., 1.), (1., 1.));
            pairs.add((1., 1.), bad);
            pairs.add((1., 1.), (1., 1.));
            assert!(pairs.finish().is_none());
        }
        let mut zero = Pairs::default();
        let mut loss = Pairs::default();
        for x in [1., 2.] {
            zero.add((0., 1.), (x, 1.));
            loss.add((x, 1.), (0., 1.));
        }
        assert!(zero.finish().is_none());
        let g = loss.finish().unwrap();
        close(g.percent, -100.);
        close(g.standard_error_pp, 0.);
        close(g.unpaired_error_pp, 0.);
    }
}
