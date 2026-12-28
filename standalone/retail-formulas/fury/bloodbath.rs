//! Direct Bloodcraze bonus and full tick values in Live 18428cd.
//! Bloodbath adds a full duration
//! (sc_warrior.cpp:2776–2785,2920–2923, action.cpp:4611). Deep Wounds
//! rolls remaining tick weight into the refreshed bleed instead. The
//! caller supplies the tick-time stats and handles each refresh law.
use super::{equipped::Precombat, Fury};
use crate::{critical::CriticalDamage, spell, Error, Lifetime, Op, Stats, Value};

#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) struct Bleed {
    pub duration_us: u64,
    pub period_us: u64,
    /// One full tick without and with Enrage. No target armor reduction
    /// for periodic physical damage (player.cpp:8455–8469).
    pub damage: [f64; 2],
}

impl Fury {
    /// Duration in ms, stack cap and fractional direct bonus per stack.
    /// M70 sc_warrior.cpp:5037,5203 grants one stack on each blow.
    /// All stacks refresh together, even at cap (buff.cpp:2221,2532).
    /// Bloodthirst and Bloodbath consume them after impact, including
    /// Unhinged (2761,3002). Other buffs multiply the single factor
    /// 1 + stacks * bonus (parse_effects.hpp:1018, parse_effects.cpp:779).
    pub(super) fn bloodcraze_rules(&self) -> Result<Option<(u64, u8, f64)>, Error> {
        let Some(talent) = self.entry(112274) else {
            return Ok(None);
        };
        let link = talent
            .effects()
            .find(|e| e.effect.index == 1 && e.effect.op == Op::ProcLink)
            .ok_or(Error::Entry)?;
        let aura = spell(link.effect.trigger).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(ms)) = aura.timing.duration else {
            return Err(Error::Entry);
        };
        let cap =
            u8::try_from(aura.max_stacks.ok_or(Error::Entry)?).map_err(|_| Error::Overflow)?;
        let bonus = crate::shared_modifier(&[23881, 335096], |hit| {
            aura.effects().find_map(|e| e.amount_factor(hit, false))
        })? - 1.;
        if aura.id != 393951
            || aura.proc_percent.unwrap_or(0) < 100
            || aura.timing.internal_ms.unwrap_or(0) != 0
            || ms == 0
            || cap == 0
            || !bonus.is_finite()
            || bonus <= 0.
        {
            return Err(Error::Entry);
        }
        Ok(Some((ms, cap, bonus)))
    }

    /// Evaluate at tick time, including after Recklessness has expired.
    /// Effect 126202 has no EX_COMPUTE_ON_CAST snapshot (action.cpp:2032,
    /// 2787–2812, sc_spell_data.inc:37511).
    pub(super) fn bloodbath_bleed(
        &self,
        race: &str,
        stats: &Precombat,
        dps: [f64; 2],
        recklessness: bool,
        avatar: bool,
    ) -> Result<Bleed, Error> {
        if self.entry(112281).is_none() || self.entry(119139).is_none() {
            return Err(Error::Entry);
        }
        self.periodic_bleed((113344, 126202), race, stats, dps, recklessness, avatar)
    }

    /// Execute's main-hand impact applies 262115 once (sc_warrior.cpp:
    /// 4450–4456). The background attack explicitly permits critical ticks
    /// and rolls weight (3797–3805). These are unit-weight tick values,
    /// before the rolling multiplier in action.cpp:1456,4986–5004.
    pub(super) fn deep_wounds_bleed(
        &self,
        race: &str,
        stats: &Precombat,
        dps: [f64; 2],
        recklessness: bool,
        avatar: bool,
    ) -> Result<Bleed, Error> {
        let driver = self.entry(136451).ok_or(Error::Entry)?;
        if driver.talent().spell != 1261060
            || !driver.effects().any(|e| {
                e.effect.id == 1270663 && e.effect.op == Op::ProcLink && e.effect.trigger == 262115
            })
        {
            return Err(Error::Entry);
        }
        // sc_spell_data.inc:10734,48165. Neither haste flag, no tick on
        // application, and no EX_COMPUTE_ON_CAST on the periodic effect.
        self.periodic_bleed((262115, 623125), race, stats, dps, recklessness, avatar)
    }

    pub(super) fn periodic_bleed(
        &self,
        (id, effect): (u32, u32),
        race: &str,
        stats: &Precombat,
        dps: [f64; 2],
        recklessness: bool,
        avatar: bool,
    ) -> Result<Bleed, Error> {
        if dps.iter().any(|d| !d.is_finite() || *d <= 0.)
            || [
                stats.strength,
                stats.crit,
                stats.mastery_points,
                stats.damage_versatility,
            ]
            .iter()
            .any(|v| !v.is_finite() || *v < 0.)
        {
            return Err(Error::Stats);
        }
        let bleed = spell(id).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(duration_ms)) = bleed.timing.duration else {
            return Err(Error::Entry);
        };
        let tick = bleed
            .effects()
            .find(|e| e.effect.id == effect)
            .ok_or(Error::Entry)?;
        // Base period in seconds. Rend adjusts the interval after this step.
        let duration_us = duration_ms.checked_mul(1000).ok_or(Error::Overflow)?;
        let period_us = (tick.effect.period * 1e6).round() as u64;
        if period_us == 0 || duration_us == 0 || duration_us % period_us != 0 {
            return Err(Error::Entry);
        }

        // Default AP is the main hand (action.cpp:2817–2835, sc_enums.hpp:50,
        // player.cpp:5041–5119). Truncate weapon power before scaling both terms.
        let power = self.power_factor();
        let ap = (stats.strength * power + (6. * dps[0]).trunc() * power).round();
        let Value::Number(Op::DamageTick, base) = tick.evaluate(Stats {
            effective_ap: ap,
            ..Stats::default()
        })?
        else {
            return Err(Error::Entry);
        };
        // These physical bleeds have attribute 265 (action.cpp:669,2069). Recklessness #4
        // raises tick crit. Neither Spite nor #13 targets these bleeds.
        let critical = match self.race_id(race)? {
            3 => CriticalDamage::mountain(),
            _ => CriticalDamage::default(),
        };
        let mut crit = stats.crit;
        if recklessness {
            crit += self
                .entry(112281)
                .ok_or(Error::Entry)?
                .effects()
                .find_map(|e| e.critical_chance_delta(bleed.id))
                .ok_or(Error::Entry)?;
        }
        let periodic = |e: crate::Bound| e.amount_factor(bleed, true);
        let mut damage = base * (1. + stats.damage_versatility) * critical.expected(crit.min(1.));
        damage *= spell(137050)
            .ok_or(Error::Entry)?
            .effects()
            .find_map(periodic)
            .ok_or(Error::Entry)?;
        if let Some(dual) = self.entry(112240) {
            damage *= dual.effects().find_map(periodic).ok_or(Error::Entry)?;
        }
        if avatar {
            damage *= self
                .avatar_buff()?
                .effects()
                .find_map(periodic)
                .ok_or(Error::Entry)?;
        }
        // Mastery #2 is the periodic modifier, conditional on Enrage
        // (sc_warrior.cpp:1080). The extra mastery is also active only then.
        let extra = if self.entry(119112).is_some() {
            super::raw(184362, 5)
        } else {
            0.
        };
        let mastery = spell(76856)
            .ok_or(Error::Entry)?
            .effects()
            .find(|e| e.effect.index == 2 && e.effect.targets.contains(&bleed.id))
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Mastery, bonus) = mastery.evaluate(Stats {
            mastery_points: stats.mastery_points + extra,
            ..Stats::default()
        })?
        else {
            return Err(Error::Entry);
        };
        let damage = [damage, damage * (1. + bonus)];
        if !damage[1].is_finite() {
            return Err(Error::Overflow);
        }
        Ok(Bleed {
            duration_us,
            period_us,
            damage,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(value: f64, expected: f64) {
        assert!(
            (value - expected).abs() <= 1e-12 * expected,
            "{value} vs {expected}"
        );
    }

    #[test]
    fn bloodcraze_is_a_linear_direct_bonus_on_both_blood_strikes() {
        assert_eq!(Fury::new(&[]).unwrap().bloodcraze_rules(), Ok(None));
        let f = Fury::new(&[(112274, 1)]).unwrap();
        let (ms, cap, bonus) = f.bloodcraze_rules().unwrap().unwrap();
        assert_eq!((ms, cap), (20_000, 5));
        close(bonus, 0.05);
        close(1. + f64::from(cap) * bonus, 1.25);
        let aura = spell(393951).unwrap();
        for id in [23881, 335096] {
            assert!(aura
                .effects()
                .all(|e| e.critical_chance_delta(id).is_none()));
        }
        assert!(aura
            .effects()
            .all(|e| e.amount_factor(spell(113344).unwrap(), true).is_none()));
    }

    #[test]
    fn periodic_amount_uses_main_hand_ap_and_the_auras_present_at_each_tick() {
        let f = Fury::new(&[
            (112281, 1),
            (119139, 1),
            (112285, 1),
            (134033, 1),
            (112240, 2),
            (119112, 1),
            // These apply to direct attacks, not 113344.
            (112266, 2),
            (112299, 2),
            (112292, 2),
            (112296, 2),
        ])
        .unwrap();
        let mut stats = f.precombat("dwarf", &[], false).unwrap();
        stats.strength = 1020.;
        stats.attack_power = 1050.;
        stats.damage_versatility = 0.07;
        stats.mastery_points = 10.;
        stats.crit = 0.23;
        // round((1020 + trunc(6 * 100.15)) * 1.03) = 1669.
        let ordinary = 1669. * 0.9363 * 1.22 * 1.06 * 1.07;
        for reck in [false, true] {
            for avatar in [false, true] {
                let t = f
                    .bloodbath_bleed("dwarf", &stats, [100.15, 90.], reck, avatar)
                    .unwrap();
                let crit = if reck { 0.43 } else { 0.23 };
                let normal = ordinary * (1. + 1.04 * crit) * if avatar { 1.20 } else { 1. };
                close(t.damage[0], normal);
                close(t.damage[1], normal * 1.35);
                assert_eq!((t.duration_us, t.period_us), (6_000_000, 3_000_000));
            }
        }
    }

    #[test]
    fn haste_and_off_hand_dps_do_not_change_bleed_timing_or_tick_damage() {
        let f = Fury::new(&[(112281, 1), (119139, 1)]).unwrap();
        let mut stats = f.precombat("pandaren", &[], false).unwrap();
        stats.strength = 1000.;
        stats.attack_power = 1000.;
        stats.crit = 0.95;
        stats.mastery_points = 10.;
        let first = f
            .bloodbath_bleed("pandaren", &stats, [100., 90.], true, false)
            .unwrap();
        let capped = 1600. * 0.9363 * 1.22 * 2.;
        close(first.damage[0], capped);
        close(first.damage[1], capped * 1.14);
        stats.attack_haste = 0.55;
        let faster = f
            .bloodbath_bleed("pandaren", &stats, [100., 210.], true, false)
            .unwrap();
        assert_eq!(faster, first);
    }

    #[test]
    fn require_replacement_talents_and_valid_equipment_even_outside_recklessness() {
        let f = Fury::new(&[(112281, 1), (119139, 1)]).unwrap();
        let stats = f.precombat("pandaren", &[], false).unwrap();
        for entry in [112281, 119139] {
            let missing = Fury::new(&[(entry, 1)]).unwrap();
            assert_eq!(
                missing.bloodbath_bleed("pandaren", &stats, [100.; 2], false, false),
                Err(Error::Entry)
            );
        }
        assert_eq!(
            f.bloodbath_bleed("pandaren", &stats, [100.; 2], false, true),
            Err(Error::Entry)
        );
        assert_eq!(
            f.bloodbath_bleed("pandaren", &stats, [f64::NAN, 90.], false, false),
            Err(Error::Stats)
        );
    }

    #[test]
    fn deep_wounds_uses_only_main_hand_ap_and_six_unhasted_tick_weights() {
        let fury = Fury::new(&[(136451, 1)]).unwrap();
        let mut stats = fury.precombat("pandaren", &[], false).unwrap();
        stats.strength = 1000.;
        stats.crit = 0.25;
        stats.mastery_points = 10.;
        let tick = fury
            .deep_wounds_bleed("pandaren", &stats, [100.15, 75.], false, false)
            .unwrap();
        assert_eq!((tick.duration_us, tick.period_us), (6_000_000, 1_000_000));
        let normal = 1600. * 0.242466 * 1.22 * 1.25;
        close(tick.damage[0], normal);
        close(tick.damage[1], normal * 1.14);
        stats.attack_haste = 0.6;
        let faster = fury
            .deep_wounds_bleed("pandaren", &stats, [100.15, 300.], false, false)
            .unwrap();
        assert_eq!(faster, tick);
    }

    #[test]
    fn deep_wounds_reads_crit_and_periodic_modifiers_on_each_tick() {
        let fury = Fury::new(&[
            (136451, 1),
            (112281, 1),
            (112285, 1),
            (112240, 2),
            (134033, 1),
            (119112, 1),
        ])
        .unwrap();
        let mut stats = fury.precombat("dwarf", &[], false).unwrap();
        stats.strength = 1020.;
        stats.damage_versatility = 0.07;
        stats.mastery_points = 10.;
        stats.crit = 0.90;
        let base = 1669. * 0.242466 * 1.22 * 1.06 * 1.07;
        for reck in [false, true] {
            for avatar in [false, true] {
                let tick = fury
                    .deep_wounds_bleed("dwarf", &stats, [100.15, 90.], reck, avatar)
                    .unwrap();
                let crit = if reck { 1. } else { 0.90 };
                let normal = base * (1. + 1.04 * crit) * if avatar { 1.20 } else { 1. };
                close(tick.damage[0], normal);
                close(tick.damage[1], normal * 1.35);
            }
        }
    }

    #[test]
    fn deep_wounds_requires_its_driver_and_only_active_aura_talents() {
        let plain = Fury::new(&[]).unwrap();
        let stats = plain.precombat("pandaren", &[], false).unwrap();
        let bleed = |f: &Fury, reck, avatar| {
            f.deep_wounds_bleed("pandaren", &stats, [100.; 2], reck, avatar)
        };
        assert_eq!(bleed(&plain, false, false), Err(Error::Entry));
        let fury = Fury::new(&[(136451, 1)]).unwrap();
        assert_eq!(bleed(&fury, true, false), Err(Error::Entry));
        assert_eq!(bleed(&fury, false, true), Err(Error::Entry));
        let avatar = Fury::new(&[(136451, 1), (112285, 1)]).unwrap();
        assert!(bleed(&avatar, false, true).is_ok());
    }
}
