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
    /// Only meaningful for sampled (zero or one) outcomes.
    pub fn consumed(&self) -> bool {
        self.consumed_on_impact == 1.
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

/// Rapid Fire consumes its own copy of the mark when each missile is
/// launched. Once marked, the target stays boosted for the rest of the
/// channel. Aimed Shot consumption has no effect on this marginal.
#[derive(Default)]
pub(super) struct RapidMark {
    pending: Mark,
    channel: f64,
}

impl RapidMark {
    pub fn roll(&mut self, expires: Ms, chance: f64) {
        self.pending.roll(expires, chance);
    }
    pub fn tick(&mut self, now: Ms) -> f64 {
        let fresh = self.pending.launch(now);
        self.pending.impact();
        self.channel += (1. - self.channel) * fresh;
        self.channel
    }
    pub fn end(&mut self) {
        self.channel = 0.;
    }
}

#[test]
fn rapid_fire_keeps_marks_gained_mid_channel_but_not_across_channels() {
    let mut m = RapidMark::default();
    m.roll(50, 0.3);
    assert_eq!(m.tick(50), 0.);
    m.roll(100, 0.3);
    assert_eq!(m.tick(80), 0.3);
    m.roll(140, 0.3);
    assert!((m.tick(120) - 0.51).abs() < 1e-12);
    assert!((m.tick(150) - 0.51).abs() < 1e-12);
    m.end();
    assert_eq!(m.tick(200), 0.);
}
