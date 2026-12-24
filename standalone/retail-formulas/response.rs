//! Experimental separable response model for a fixed profile and encounter.
//! Inputs are measured total DPS, never stat weights. A missing measurement
//! requires full simulation. This model does not resolve item interactions.
#[derive(Clone, Copy, Debug)]
pub struct Response(f64);

impl Response {
    pub fn new(reference: f64) -> Option<Self> {
        (reference.is_finite() && reference > 0.0).then_some(Self(reference))
    }

    pub fn estimate(&self, layout: f64, gems: f64, enchants: f64) -> Option<f64> {
        if [layout, gems, enchants]
            .iter()
            .any(|&v| !v.is_finite() || v <= 0.0)
        {
            return None;
        }
        let dps = layout * (gems / self.0) * (enchants / self.0);
        (dps.is_finite() && dps > 0.0).then_some(dps)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn neutral_and_combined_effects() {
        let response = Response::new(100.0).unwrap();
        assert_eq!(response.estimate(90.0, 100.0, 100.0), Some(90.0));
        assert_eq!(response.estimate(80.0, 125.0, 150.0), Some(150.0));
    }
    #[test]
    fn reject_invalid_or_unrepresentable_measurements() {
        for v in [0.0, -1.0, f64::NAN, f64::INFINITY] {
            assert!(Response::new(v).is_none());
            assert!(Response::new(1.0).unwrap().estimate(1.0, v, v).is_none());
        }
        assert!(Response::new(1.0)
            .unwrap()
            .estimate(f64::MAX, 2.0, 2.0)
            .is_none());
    }
}

/// Local approximation for one additive socket on a fixed combat profile.
/// Ratings are crit, haste, mastery and versatility. Callers must exclude
/// gems with special effects and refresh calibration when the profile changes.
#[derive(Debug)]
pub struct SocketResponse {
    slopes: [f64; 4],
    maxima: [u16; 4],
    total: u32,
}

impl SocketResponse {
    /// Solve the relative DPS least-squares problem using incremental QR.
    /// Memory stays constant regardless of the number of calibration rows.
    pub fn fit(samples: impl IntoIterator<Item = ([u16; 4], f64, f64)>) -> Option<Self> {
        let mut r = [[0.0_f64; 5]; 4];
        let mut maxima = [0; 4];
        let mut total = 0;
        for (ratings, bare, score) in samples {
            Response::new(bare)?;
            Response::new(score)?;
            let sum = ratings.iter().map(|&v| u32::from(v)).sum::<u32>();
            if sum == 0 {
                return None;
            }
            total = total.max(sum);
            let mut row = [0.0; 5];
            for i in 0..4 {
                maxima[i] = maxima[i].max(ratings[i]);
                row[i] = f64::from(ratings[i]);
            }
            row[4] = score / bare - 1.0;
            for i in 0..4 {
                if row[i] == 0.0 {
                    continue;
                }
                let length = r[i][i].hypot(row[i]);
                let (c, s) = (r[i][i] / length, row[i] / length);
                for (a, b) in r[i][i..].iter_mut().zip(&mut row[i..]) {
                    (*a, *b) = (c * *a + s * *b, c * *b - s * *a);
                }
            }
        }
        let mut slopes = [0.0; 4];
        for i in (0..4).rev() {
            if r[i][i] <= 1e-9 * f64::from(total) {
                return None;
            }
            let rest: f64 = (i + 1..4).map(|j| slopes[j] * r[i][j]).sum();
            slopes[i] = (r[i][4] - rest) / r[i][i];
            if !slopes[i].is_finite() {
                return None;
            }
        }
        Some(Self { slopes, maxima, total })
    }

    pub fn estimate(&self, bare: f64, ratings: [u16; 4]) -> Option<f64> {
        Response::new(bare)?;
        if ratings.iter().map(|&v| u32::from(v)).sum::<u32>() > self.total {
            return None;
        }
        let mut factor = 1.0;
        for (i, rating) in ratings.into_iter().enumerate() {
            if rating > self.maxima[i] {
                return None;
            }
            factor += self.slopes[i] * f64::from(rating);
        }
        let dps = bare * factor;
        Response::new(dps).map(|v| v.0)
    }
}

#[cfg(test)]
mod socket_tests {
    use super::*;
    const DESIGN: [([u16; 4], f64, f64); 5] = [
        ([10, 0, 0, 0], 100., 110.),
        ([0, 10, 0, 0], 100., 120.),
        ([0, 0, 10, 0], 100., 130.),
        ([0, 0, 0, 10], 100., 140.),
        ([6, 4, 0, 0], 200., 228.),
    ];

    #[test]
    fn relative_fit_and_limits() {
        let model = SocketResponse::fit(DESIGN.into_iter().rev()).unwrap();
        assert!((model.estimate(200., [1, 2, 3, 4]).unwrap() - 260.).abs() < 1e-9);
        assert!(model.estimate(200., [10, 1, 0, 0]).is_none());
        assert!(model.estimate(f64::NAN, [0; 4]).is_none());
    }

    #[test]
    fn incomplete_calibration_requires_simulation() {
        assert!(SocketResponse::fit(DESIGN[..3].iter().copied()).is_none());
        for bad in [([0; 4], 100., 110.), ([1; 4], 0., 110.), ([1; 4], 100., f64::NAN)] {
            assert!(SocketResponse::fit(DESIGN.into_iter().chain([bad])).is_none());
        }
    }
}
