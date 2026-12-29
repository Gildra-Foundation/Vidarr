//! Optional linear rewards for checking damage sources. Counts and damage
//! are per window. Durations use seconds. No extra decisions or draws.
#[derive(Clone, Copy, Default, PartialEq, Debug)]
pub struct Audit {
    pub white: f64,
    /// Both hands, including misses and simultaneous contacts.
    pub swings: f64,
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
    /// Full Gushing Wound tick equivalents at each payment. Rows are
    /// Berserk stacks, columns use bits 0 Enrage, 1 Recklessness, 2 Avatar.
    /// No damage weights or target multipliers enter these diagnostic counts.
    pub gushing_ticks: [[f64; 8]; 11],
    /// Effective gains after overflow, including refunds.
    pub rage: f64,
    /// Foreground BT/BB and RB/CB casts. Excludes Unhinged.
    pub blood_casts: f64,
    pub blow_casts: f64,
    /// Independent ledger of uncapped grants and overflow, including
    /// the pull and refunds. Neither quantity feeds future decisions.
    pub raw_rage: f64,
    pub wasted_rage: f64,
    pub rampage_spent: f64,
    pub execute_spent: f64,
    pub thunder_spent: f64,
    pub final_rage: f64,
    pub wild: f64,
    pub berserk: f64,
}

impl Audit {
    pub(super) fn add(&mut self, r: Self, p: f64) {
        self.white += r.white * p;
        self.swings += r.swings * p;
        self.charge += r.charge * p;
        self.rampage += r.rampage * p;
        self.blow += r.blow * p;
        self.blood += r.blood * p;
        self.execute += r.execute * p;
        self.whirlwind += r.whirlwind * p;
        self.odyn_mh += r.odyn_mh * p;
        self.odyn_oh += r.odyn_oh * p;
        self.odyn_ticks += r.odyn_ticks * p;
        for (sum, samples) in self.gushing_ticks.iter_mut().zip(r.gushing_ticks) {
            for (cell, value) in sum.iter_mut().zip(samples) {
                *cell += value * p;
            }
        }
        self.rage += r.rage * p;
        self.blood_casts += r.blood_casts * p;
        self.blow_casts += r.blow_casts * p;
        self.raw_rage += r.raw_rage * p;
        self.wasted_rage += r.wasted_rage * p;
        self.rampage_spent += r.rampage_spent * p;
        self.execute_spent += r.execute_spent * p;
        self.thunder_spent += r.thunder_spent * p;
        self.final_rage += r.final_rage * p;
        self.wild += r.wild * p;
        self.berserk += r.berserk * p;
    }

    pub(super) fn mean(self, n: f64) -> Self {
        let mut totals = Self::default();
        totals.add(self, n.recip());
        totals
    }
}
