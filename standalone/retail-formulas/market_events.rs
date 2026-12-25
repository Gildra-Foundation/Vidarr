//! Conditional bonuses on specific spells or qualifying combat events.
//! The caller decides set activation, immunity, resource caps and hit eligibility.
//! Keep one Timers per actor and one TargetTimers per affected enemy.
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
#[derive(Default, Debug)]
pub struct Timers {
    last: u64,
    speed_until: u64,
    strength_until: u64,
    holy_ready: u64,
    next_tick: Option<u64>,
    tick_end: u64,
}
#[derive(Default, Debug)]
pub struct TargetTimers {
    fear_until: u64,
    slow_until: u64,
}
#[derive(Debug, Clone, Copy)]
pub enum Event {
    DispersionUsed,
    CrusaderStrikeHit,
    DirectDamageTaken,
    SnaredOrRooted,
    VampiricTouchDispelled,
    FlametongueHit,
    Advance,
}
#[derive(Default, Debug, PartialEq)]
pub struct Gains {
    pub holy_power: i32,
    pub runic_power: f64,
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
    /// Advance in chronological order. Resource ticks at the boundary precede
    /// the next trigger. A refresh restarts the period and does not stack.
    pub fn apply(
        &self,
        t: &mut Timers,
        target: &mut TargetTimers,
        now: u64,
        event: Event,
    ) -> Result<Gains, Error> {
        if now < t.last || now > u64::MAX - 60000 {
            return Err(Error::Entry);
        }
        t.last = now;
        let mut gains = Gains::default();
        while let Some(at) = t.next_tick {
            if at > now {
                break;
            }
            gains.runic_power += self.runic.0;
            let next = at + self.runic.1;
            t.next_tick = (next <= t.tick_end).then_some(next);
        }
        match event {
            Event::DispersionUsed => t.speed_until = now + self.speed.1,
            Event::CrusaderStrikeHit => t.strength_until = now + self.strength.1,
            Event::DirectDamageTaken if now >= t.holy_ready => {
                gains.holy_power = self.holy.0;
                t.holy_ready = now + self.holy.1;
            }
            Event::SnaredOrRooted if self.runic.1 > 0 => {
                t.next_tick = Some(now + self.runic.1);
                t.tick_end = now + self.runic.2;
            }
            Event::VampiricTouchDispelled => target.fear_until = now + self.fear,
            Event::FlametongueHit => target.slow_until = now + self.slow.1,
            _ => {}
        }
        Ok(gains)
    }
    pub fn movement_factor(&self, t: &Timers) -> f64 {
        if t.last < t.speed_until {
            1. + self.speed.0
        } else {
            1.
        }
    }
    pub fn strength_bonus(&self, t: &Timers) -> f64 {
        if t.last < t.strength_until {
            self.strength.0
        } else {
            0.
        }
    }
    pub fn target_speed_factor(&self, t: &Timers, target: &TargetTimers) -> f64 {
        if t.last < target.slow_until {
            1. + self.slow.0
        } else {
            1.
        }
    }
    pub fn feared(&self, t: &Timers, target: &TargetTimers) -> bool {
        t.last < target.fear_until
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
    fn resource_timers_and_expiry() {
        use Event::*;
        let m = Modifiers::compile(&[31829, 61257, 131633, 92711], 90).unwrap();
        let mut t = Timers::default();
        let mut a = TargetTimers::default();
        assert_eq!(
            m.apply(&mut t, &mut a, 0, DirectDamageTaken)
                .unwrap()
                .holy_power,
            1
        );
        for event in [CrusaderStrikeHit, DispersionUsed, SnaredOrRooted] {
            m.apply(&mut t, &mut a, 0, event).unwrap();
        }
        assert_eq!(m.movement_factor(&t), 1.6);
        assert_eq!(
            m.apply(&mut t, &mut a, 999, Advance).unwrap().runic_power,
            0.
        );
        assert_eq!(
            m.apply(&mut t, &mut a, 1000, Advance).unwrap().runic_power,
            3.
        );
        assert_eq!(
            m.apply(&mut t, &mut a, 5000, Advance).unwrap().runic_power,
            12.
        );
        assert_eq!(m.movement_factor(&t), 1.);
        assert!(m.strength_bonus(&t) > 0.);
        assert_eq!(
            m.apply(&mut t, &mut a, 7999, DirectDamageTaken).unwrap(),
            Gains::default()
        );
        assert_eq!(m.strength_bonus(&t), 0.);
        assert_eq!(
            m.apply(&mut t, &mut a, 8000, DirectDamageTaken)
                .unwrap()
                .holy_power,
            1
        );
        assert!(m.apply(&mut t, &mut a, 7999, Advance).is_err());
    }
    #[test]
    fn target_state_is_independent() {
        use Event::*;
        let m = Modifiers::compile(&[131554, 131556, 61256, 29171, 23218], 90).unwrap();
        let mut t = Timers::default();
        let (mut a, mut b) = (TargetTimers::default(), TargetTimers::default());
        m.apply(&mut t, &mut a, 0, FlametongueHit).unwrap();
        m.apply(&mut t, &mut b, 1500, VampiricTouchDispelled)
            .unwrap();
        assert_eq!(m.target_speed_factor(&t, &a), 0.5);
        assert_eq!(m.target_speed_factor(&t, &b), 1.);
        assert!(!m.feared(&t, &a));
        m.apply(&mut t, &mut a, 3000, Advance).unwrap();
        assert!(m.feared(&t, &b));
        assert_eq!(m.target_speed_factor(&t, &a), 1.);
        assert_eq!(m.focus_per_second(4.), 5.);
        assert_eq!(m.crit(0.99), 1.);
        assert_eq!(m.form_speed_bonus(true, true, 0.2), 0.2);
        assert_eq!(m.form_speed_bonus(true, true, 0.), 0.15);
        assert_eq!(m.form_speed_bonus(false, true, 0.), 0.);
    }
}
