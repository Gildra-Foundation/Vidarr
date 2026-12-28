//! Optional linear rewards for checking damage sources. Counts and damage
//! are per window. Durations use seconds. No extra decisions or draws.
#[derive(Clone, Copy, Default, PartialEq, Debug)]
pub struct Audit {
    pub white: f64,
    pub charge: f64,
    pub rampage: f64,
    pub blow: f64,
    /// Foreground only. Unhinged is already available separately.
    pub blood: f64,
    /// Before the Executioner bonus.
    pub execute: f64,
    pub whirlwind: f64,
    pub odyn_mh: f64,
    pub odyn_oh: f64,
    pub odyn_ticks: f64,
    /// Effective gains after overflow, including refunds.
    pub rage: f64,
    pub wild: f64,
    pub berserk: f64,
}

impl Audit {
    pub(super) fn add(&mut self, r: Self, p: f64) {
        self.white += r.white * p;
        self.charge += r.charge * p;
        self.rampage += r.rampage * p;
        self.blow += r.blow * p;
        self.blood += r.blood * p;
        self.execute += r.execute * p;
        self.whirlwind += r.whirlwind * p;
        self.odyn_mh += r.odyn_mh * p;
        self.odyn_oh += r.odyn_oh * p;
        self.odyn_ticks += r.odyn_ticks * p;
        self.rage += r.rage * p;
        self.wild += r.wild * p;
        self.berserk += r.berserk * p;
    }

    pub(super) fn mean(self, n: f64) -> Self {
        let mut totals = Self::default();
        totals.add(self, n.recip());
        totals
    }
}
