//! Erase only timers which cannot affect a decision or a reward before
//! they run out. Apply to the successor, before a possible manual Avatar.
use super::{Model, Ms, State};

impl Model {
    /// The caller excludes Storm Surge in every mode. The two age
    /// certificates exclude expiring charges, replacements, Hack and
    /// Slash, Sudden Death and bleeding, and require a free Blast.
    #[inline]
    pub(super) fn fold_priority(&self, s: &mut State) {
        let t = &self.strikes;
        if !self.fold_blast_age
            || (self.power.is_some() && !self.fold_power_age)
            || t.ready_debt != t.recharge
            || t.recharge < t.gcd_ms
            || s.hack != 0
        {
            return;
        }
        let clock = self.thunder_clock.interval(None);
        let work = s.clap;
        let spend = s.rage >= self.cost;
        fold(s, t.gcd_ms, t.gcd_us, t.ready_debt, spend, |ms| {
            clock.advance(work, ms).ready()
        });
    }
}

#[inline]
fn fold(
    s: &mut State,
    gcd: Ms,
    gcd_us: u64,
    ready_debt: Ms,
    spend: bool,
    clap_by: impl Fn(Ms) -> bool,
) {
    let blast = s.blast.count != 0;
    if spend {
        // APL 87,89,93,96,97. Rampage replaces Enrage before its damage
        // and autos. Only a Blast can go first, and only with a full
        // enraged GCD left. It preserves affordability on every grid.
        // One manual reset can allow two consecutive Blasts, or just
        // one if the first already requires the reset. A background
        // Avatar grants no stacks and never resets the shared cooldown.
        let limit = if s.rage.points() >= 100. {
            0
        } else if blast && clap_by(0) {
            2
        } else {
            1
        };
        s.enrage = (s.enrage_thirds() / (3 * gcd_us)).min(limit) * gcd_us;
        s.enrage_pad = 0;
    }

    // APL 87–98. An affordable Rampage and an available Blast both
    // precede Bloodthirst, in either order. If Rampage comes first, its
    // GCD can itself make Blast available. Manual Avatar may add work
    // before Bloodthirst but cannot remove either mandatory cast.
    let mut before_rb = if spend { gcd } else { 0 };
    let early_blast = blast && clap_by(before_rb);
    if early_blast {
        before_rb += gcd;
    }
    if s.bt <= before_rb {
        s.bt = 0;
        // Each Burst stack resets Bloodthirst on consumption. Even
        // after the last reset another Bloodthirst precedes Raging Blow.
        before_rb += (1 + u64::from(s.power.count)) * gcd;
        if blast && !early_blast && clap_by(before_rb) {
            before_rb += gcd;
        }
    }
    // Debt runs to *full* charges. Do not equate partially recharged
    // states just because Raging Blow is already usable in both.
    if s.debt <= before_rb {
        s.debt = 0;
    }

    // APL 99 is disabled (no Deep Wounds), so Raging Blow also precedes
    // Execute. With two charges, even a non-refunded first cast leaves
    // one available next GCD if the old debt has then fully elapsed.
    let mut before_execute = before_rb;
    if s.debt <= before_rb + ready_debt {
        before_execute += gcd;
        if s.debt <= before_execute {
            before_execute += gcd;
        }
    }
    if s.execute <= before_execute {
        s.execute = 0;
    }
    // Clap is lower priority, but Bloodthirst can turn it into a Blast
    // immediately. Only erase work covered by the first guaranteed GCD.
    if !blast && before_execute > 0 && clap_by(gcd) {
        s.clap = Default::default();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fury::rage::Rage;

    const G: Ms = 1500;
    const US: u64 = 1_200_000;

    fn reduced(mut s: State, clap: Ms) -> State {
        let spend = s.rage.points() >= 80.;
        fold(&mut s, G, US, 8000, spend, |ms| clap <= ms);
        s
    }

    #[test]
    fn enrage_preserves_the_second_blast_across_a_manual_reset() {
        let mut s = State::default();
        s.rage = Rage::from_points(80.).unwrap();
        s.blast.count = 1;
        for (left, expected) in [(US - 1, 0), (US, US), (2 * US - 1, US), (2 * US, 2 * US)] {
            s.enrage = left;
            assert_eq!(reduced(s, 0).enrage, expected);
        }
        assert_eq!(reduced(s, 500).enrage, US);
        s.enrage_pad = 1;
        assert_eq!(reduced(s, 0).enrage_thirds(), 3 * US);
        s.enrage = US;
        assert_eq!(reduced(s, 0).enrage_thirds(), 0);
        s.enrage_pad = 0;
        s.rage = Rage::from_points(100.).unwrap();
        assert_eq!(reduced(s, 0).enrage, 0);
        s.rage = Rage::from_points(75.).unwrap();
        s.enrage = US - 1;
        assert_eq!(reduced(s, 0).enrage, US - 1);
    }

    #[test]
    fn pending_blast_covers_bloodthirst_only_if_ready_after_rampage() {
        let mut s = State {
            bt: 2 * G,
            rage: Rage::from_points(80.).unwrap(),
            ..Default::default()
        };
        s.blast.count = 1;
        assert_eq!(reduced(s, G).bt, 0);
        assert_eq!(reduced(s, G + 500).bt, 2 * G);
        s.blast.count = 0;
        assert_eq!(reduced(s, 0).bt, 2 * G);
    }

    #[test]
    fn only_debt_fully_hidden_by_higher_priorities_disappears() {
        let mut s = State::default();
        s.blast.count = 1;
        s.power.count = 2;
        // Three Bloodthirst casts cover the pending Blast, then Blast
        // covers the last GCD of debt. A later Blast gives no guarantee.
        s.debt = 4 * G;
        assert_eq!(reduced(s, 3 * G).debt, 0);
        assert_eq!(reduced(s, 3 * G + 500).debt, 4 * G);
        s.debt += 500;
        assert_eq!(reduced(s, 3 * G).debt, 4 * G + 500);
    }

    #[test]
    fn execute_waits_for_available_charges_but_not_for_a_future_recharge() {
        let mut s = State {
            bt: 2 * G,
            execute: 2 * G,
            debt: G,
            ..Default::default()
        };
        assert_eq!(reduced(s, 0).execute, 0);
        s.debt += 500;
        assert_eq!(reduced(s, 0).execute, 2 * G);
        s.execute = G;
        assert_eq!(reduced(s, 0).execute, 0);
        s.debt = 8500;
        assert_eq!(reduced(s, 0).execute, G);
    }
}
