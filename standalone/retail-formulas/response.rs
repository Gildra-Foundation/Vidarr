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
