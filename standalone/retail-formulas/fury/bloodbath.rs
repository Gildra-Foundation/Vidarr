//! Bloodbath bleed in Live 18428cd. Each application adds the full
//! duration to any remaining bleed, preserving the next tick's phase
//! (sc_warrior.cpp:2776–2785,2920–2923, action.cpp:4611, dot.cpp:941–974).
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
        let reck = self.entry(112281).ok_or(Error::Entry)?;
        if self.entry(119139).is_none() {
            return Err(Error::Entry);
        }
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
        let bleed = spell(113344).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(duration_ms)) = bleed.timing.duration else {
            return Err(Error::Entry);
        };
        let tick = bleed
            .effects()
            .find(|e| e.effect.id == 126202)
            .ok_or(Error::Entry)?;
        // No tick on application, no haste scaling. Field period is in seconds.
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
        // Attribute 265 permits periodic crits (sc_spell_data.inc:3784,
        // action.cpp:669,2069). Neither Spite nor Recklessness #13 targets
        // 113344. Cruelty is applied only by the direct attacks.
        let critical = match race {
            "dwarf" => CriticalDamage::mountain(),
            "pandaren" => CriticalDamage::default(),
            _ => return Err(Error::Entry),
        };
        let mut crit = stats.crit;
        if recklessness {
            crit += reck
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
                .entry(112285)
                .ok_or(Error::Entry)?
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
}
