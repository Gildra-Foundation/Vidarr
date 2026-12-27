//! Conditional bonuses on specific spells or qualifying combat events.
//! The caller decides set activation, immunity, resource caps and hit eligibility.
//! Evaluate elapsed-time effects independently, with no mutable combat clock.
use crate::{market_set::item_scale, Error};

#[derive(Debug, Clone, Copy)]
pub enum Term {
    CooldownMs(u32, i32),
    CooldownPercent(u32, i32),
    RangeYards(u32, i32),
    RadiusYards(u32, i32),
    HealingPercent(u32, i32),
    ProcPercent(u32, i32),
    CritPoints(i32),
    FocusRegenPercent(i32),
    OutdoorFormSpeed(i32),
    DispersionSpeed(i32, u64),
    CrusaderStrength(f64, u64),
    DirectHitHolyPower(i32, u64),
    SnareRunicPower(f64, u64, u64),
    DispelFear(u64),
    FlametongueSlow(i32, u64),
}
include!("market_event_data.rs");

/// Compiled once per loadout. Time is measured in milliseconds.
#[derive(Debug, Default)]
pub struct Modifiers {
    spells: Vec<Term>,
    crit: f64,
    focus: f64,
    outdoor: f64,
    speed: (f64, u64),
    strength: (f64, u64),
    holy: (i32, u64),
    runic: (f64, u64, u64),
    fear: u64,
    slow: (f64, u64),
}
#[derive(Debug, Default, PartialEq)]
pub struct SpellDelta {
    pub cooldown_ms: i32,
    pub cooldown_percent: i32,
    pub range_yards: i32,
    pub radius_yards: i32,
    pub healing_percent: i32,
    pub proc_percent: i32,
}
impl SpellDelta {
    pub fn cooldown(&self, base_ms: f64) -> f64 {
        ((base_ms + f64::from(self.cooldown_ms)) * (1. + f64::from(self.cooldown_percent) / 100.))
            .max(0.)
    }
    pub fn proc_probability(&self, base: f64) -> f64 {
        (base * (1. + f64::from(self.proc_percent) / 100.)).clamp(0., 1.)
    }
    pub fn healing(&self, base: f64) -> f64 {
        base * (1. + f64::from(self.healing_percent) / 100.)
    }
}
impl Modifiers {
    /// Only event-specific IDs belong here. Unknown or repeated IDs are errors.
    pub fn compile(ids: &[u32], level: usize) -> Result<Self, Error> {
        let scale = item_scale(level)?;
        let mut m = Self::default();
        for (i, &id) in ids.iter().enumerate() {
            let rules = terms(id);
            if rules.is_empty() || ids[..i].contains(&id) {
                return Err(Error::Entry);
            }
            for &rule in rules {
                match rule {
                    Term::CritPoints(x) => m.crit += f64::from(x) / 100.,
                    Term::FocusRegenPercent(x) => m.focus += f64::from(x) / 100.,
                    Term::OutdoorFormSpeed(x) => m.outdoor = f64::from(x) / 100.,
                    Term::DispersionSpeed(x, d) => m.speed = (f64::from(x) / 100., d),
                    Term::CrusaderStrength(c, d) => m.strength = (scale * c, d),
                    Term::DirectHitHolyPower(x, d) => m.holy = (x, d),
                    Term::SnareRunicPower(x, p, d) => m.runic = (x, p, d),
                    Term::DispelFear(d) => m.fear = d,
                    Term::FlametongueSlow(x, d) => m.slow = (f64::from(x) / 100., d),
                    _ => m.spells.push(rule),
                }
            }
        }
        Ok(m)
    }
    pub fn spell(&self, id: u32) -> SpellDelta {
        let mut s = SpellDelta::default();
        for &rule in &self.spells {
            match rule {
                Term::CooldownMs(k, x) if k == id => s.cooldown_ms += x,
                Term::CooldownPercent(k, x) if k == id => s.cooldown_percent += x,
                Term::RangeYards(k, x) if k == id => s.range_yards += x,
                Term::RadiusYards(k, x) if k == id => s.radius_yards += x,
                Term::HealingPercent(k, x) if k == id => s.healing_percent += x,
                Term::ProcPercent(k, x) if k == id => s.proc_percent += x,
                _ => {}
            }
        }
        s
    }
    pub fn crit(&self, base: f64) -> f64 {
        (base + self.crit).clamp(0., 1.)
    }
    pub fn focus_per_second(&self, base: f64) -> f64 {
        base * (1. + self.focus)
    }
    pub fn form_speed_bonus(&self, outdoors: bool, eligible_form: bool, feline_bonus: f64) -> f64 {
        if outdoors && eligible_form {
            feline_bonus.max(self.outdoor)
        } else {
            feline_bonus
        }
    }
    /// Cumulative gain after one snare. A refresh starts another interval.
    pub fn runic_power(&self, elapsed_ms: u64) -> f64 {
        let (amount, period, duration) = self.runic;
        amount * elapsed_ms.min(duration).checked_div(period).unwrap_or(0) as f64
    }

    /// The first eligible hit has no preceding trigger.
    pub fn holy_power(&self, since_trigger_ms: Option<u64>) -> i32 {
        if since_trigger_ms.is_some_and(|t| t < self.holy.1) {
            0
        } else {
            self.holy.0
        }
    }

    pub fn movement_factor(&self, since_dispersion_ms: u64) -> f64 {
        if since_dispersion_ms < self.speed.1 {
            1. + self.speed.0
        } else {
            1.
        }
    }

    pub fn strength_bonus(&self, since_strike_ms: u64) -> f64 {
        if since_strike_ms < self.strength.1 {
            self.strength.0
        } else {
            0.
        }
    }

    pub fn target_speed_factor(&self, since_flametongue_ms: u64) -> f64 {
        if since_flametongue_ms < self.slow.1 {
            1. + self.slow.0
        } else {
            1.
        }
    }

    pub fn feared(&self, since_dispel_ms: u64) -> bool {
        since_dispel_ms < self.fear
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn properties_follow_independent_spell_masks() {
        let m =
            Modifiers::compile(&[131562, 38417, 44299, 131739, 131549, 26171, 33018], 90).unwrap();
        for id in [113656, 117418] {
            let s = m.spell(id);
            assert_eq!((s.range_yards, s.radius_yards), (5, 5));
        }
        let s = m.spell(121253);
        assert_eq!((s.range_yards, s.radius_yards), (5, 0));
        assert_eq!(m.spell(18562).cooldown(15000.), 13000.);
        assert_eq!(m.spell(204336).cooldown(2500.), 0.);
        assert_eq!(m.spell(102342).cooldown(90000.), 60000.);
        assert_eq!(m.spell(51490).cooldown(30000.), 15000.);
        assert!((m.spell(2061).healing(100.) - 115.).abs() < 1e-8);
        assert_eq!(m.spell(187880).proc_probability(0.5), 0.6);
        assert_eq!(m.spell(344179), SpellDelta::default());
        assert!(Modifiers::compile(&[38417, 38417], 90).is_err());
        assert!(Modifiers::compile(&[100956], 90).is_err());
    }
    #[test]
    fn resource_bounds_are_independent_of_query_order() {
        let m = Modifiers::compile(&[31829, 61257, 131633, 92711], 90).unwrap();
        assert_eq!(m.holy_power(None), 1);
        assert_eq!(m.holy_power(Some(8000)), 1);
        assert_eq!(m.holy_power(Some(7999)), 0);
        assert_eq!(m.runic_power(5000), 15.);
        assert_eq!(m.runic_power(u64::MAX), 15.);
        assert_eq!(m.runic_power(999), 0.);
        assert_eq!(m.runic_power(1000), 3.);
        assert_eq!(Modifiers::default().runic_power(1000), 0.);
        assert_eq!(m.movement_factor(0), 1.6);
        assert_eq!(m.movement_factor(5000), 1.);
        assert!(m.strength_bonus(5000) > 0.);
        assert_eq!(m.strength_bonus(7999), 0.);
    }
    #[test]
    fn target_conditions_have_independent_durations() {
        let m = Modifiers::compile(&[131554, 131556, 61256, 29171, 23218], 90).unwrap();
        assert!(m.feared(1500));
        assert!(!m.feared(u64::MAX));
        assert_eq!(m.target_speed_factor(1500), 0.5);
        assert_eq!(m.target_speed_factor(3000), 1.);
        assert_eq!(m.focus_per_second(4.), 5.);
        assert_eq!(m.crit(0.99), 1.);
        assert_eq!(m.form_speed_bonus(true, true, 0.2), 0.2);
        assert_eq!(m.form_speed_bonus(true, true, 0.), 0.15);
        assert_eq!(m.form_speed_bonus(false, true, 0.), 0.);
    }
}
