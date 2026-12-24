//! Distribution over the expiry time of the last successful Sentinel mark.
//! Only one Aimed Shot can be in flight in these builds.
use retail_combat::Ms;

#[derive(Default)]
pub(super) struct Mark {
    active: Vec<(Ms, f64)>,
    consumed_on_impact: f64,
}

impl Mark {
    pub fn roll(&mut self, expires: Ms, chance: f64) {
        // Only histories that were unmarked at launch can keep a new
        // mark past the impending Aimed Shot impact.
        for (_, mass) in &mut self.active {
            *mass *= 1. - chance;
        }
        self.active
            .push((expires, (1. - self.consumed_on_impact) * chance));
    }
    pub fn launch(&mut self, now: Ms) -> f64 {
        let p = self
            .active
            .drain(..)
            .filter(|(until, _)| *until > now)
            .map(|(_, mass)| mass)
            .sum::<f64>();
        self.consumed_on_impact = p;
        p
    }
    pub fn impact(&mut self) {
        self.consumed_on_impact = 0.;
    }
}
#[test]
fn refresh_expiry_and_in_flight_consumption() {
    let mut m = Mark::default();
    m.roll(16000, 0.3);
    m.roll(17000, 0.3);
    assert!((m.launch(5000) - 0.51).abs() < 1e-12);
    m.roll(21000, 0.3);
    m.impact();
    assert!((m.launch(9000) - 0.147).abs() < 1e-12);
    m.impact();
    m.roll(25000, 0.3);
    m.roll(26000, 0.3);
    assert_eq!(m.launch(25000), 0.3);
}
