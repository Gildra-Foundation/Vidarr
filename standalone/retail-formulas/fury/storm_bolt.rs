//! Slayer Storm Bolt on one target (Live 18428cd). The caller schedules
//! the cast, the ordinary Sudden Death check and the projectile impact.
use super::{equipped::Precombat, raw, Fury};
use crate::{critical::CriticalDamage, spell, Error, Ms, Op, Stats, Value};

const CAST: u32 = 107570;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct StormBolt {
    /// Cast-time physical expectation, before armor and Overwhelmed.
    pub damage: f64,
    /// Base GCD, subject to the same haste as Bloodthirst. Recharge is fixed.
    pub gcd_ms: Ms,
    pub cooldown_ms: Ms,
    /// Default melee range against a target of zero height.
    pub travel_us: u64,
    pub during_bladestorm: bool,
    per_stack: f64,
    cap: u16,
}

impl StormBolt {
    /// Overwhelmed is read at cast, not again at impact. M70
    /// action.cpp:1869–1885 snapshots and calculates before travel.
    pub fn with_overwhelmed(self, stacks: u8) -> Result<f64, Error> {
        if u16::from(stacks) > self.cap {
            return Err(Error::Stats);
        }
        let amount = self.damage * (1. + self.per_stack * f64::from(stacks));
        if !amount.is_finite() {
            return Err(Error::Overflow);
        }
        Ok(amount)
    }
}

impl Fury {
    /// One eligible cast from the single-target Slayer list. No Avatar,
    /// Mountain Thane splash targets, Pummel debuff or equipment procs.
    pub fn storm_bolt(
        &self,
        race: &str,
        stats: &Precombat,
        dps: [f64; 2],
        recklessness: bool,
        enraged: bool,
    ) -> Result<StormBolt, Error> {
        let talent = self.entry(112198).ok_or(Error::Entry)?;
        if talent.talent().spell != CAST || self.entry(117414).is_some() {
            return Err(Error::Entry);
        }
        if dps[0] == 0.
            || dps
                .into_iter()
                .chain([
                    stats.strength,
                    stats.crit,
                    stats.mastery_points,
                    stats.damage_versatility,
                ])
                .any(|x| !x.is_finite() || x < 0.)
        {
            return Err(Error::Stats);
        }
        let cast = spell(CAST).ok_or(Error::Entry)?;
        let gcd_ms = cast.timing.gcd_ms.ok_or(Error::Entry)?;
        let base_cd = cast.timing.cooldown_ms.ok_or(Error::Entry)?;
        // Honed Reflexes #1 modifies cooldown through the passive mask
        // (parse_effects.cpp:1698). Only Pummel triggers its #5 damage
        // debuff (sc_warrior.cpp:4896–4900).
        let cooldown_ms = if let Some(honed) = self.entry(118850) {
            let effect = honed
                .effects()
                .find(|e| e.effect.id == 1028651 && e.effect.targets.contains(&CAST))
                .ok_or(Error::Entry)?;
            let Value::Number(Op::Multiplier, factor) = effect.evaluate(Stats::default())? else {
                return Err(Error::Entry);
            };
            (base_cd as f64 * factor) as Ms
        } else {
            base_cd
        };
        // M70 sc_warrior.cpp:8027–28, action.cpp:1368–1394 and
        // util/timespan.hpp:74. Truncate travel to milliseconds.
        let velocity = cast.yards_per_second.ok_or(Error::Entry)?;
        if !velocity.is_finite() || velocity <= 0. || gcd_ms == 0 || cooldown_ms == 0 {
            return Err(Error::Entry);
        }
        let travel_us = (((5. / velocity) * 1000.) as u64)
            .checked_mul(1000)
            .ok_or(Error::Overflow)?;

        // No weapon multiplier and no off-hand flag. As for Charge, use
        // main-hand AP, truncating weapon power before the passive factor.
        let power = self.power_factor();
        let ap = (stats.strength * power + (6. * dps[0]).trunc() * power).round();
        if !ap.is_finite() {
            return Err(Error::Overflow);
        }
        let hit = cast
            .effects()
            .find(|e| e.effect.id == 118383)
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Damage, amount) = hit.evaluate(Stats {
            effective_ap: ap,
            ..Stats::default()
        })?
        else {
            return Err(Error::Entry);
        };

        let critical = if self.race_id(race)? == 3 {
            CriticalDamage::mountain()
        } else {
            CriticalDamage::default()
        };
        let mut crit = stats.crit;
        if recklessness {
            crit += self
                .entry(112281)
                .ok_or(Error::Entry)?
                .effects()
                .find_map(|e| e.critical_chance_delta(CAST))
                .ok_or(Error::Entry)?;
        }
        let mut factor = spell(137050)
            .ok_or(Error::Entry)?
            .effects()
            .find_map(|e| e.amount_factor(cast, false))
            .ok_or(Error::Entry)?;
        if let Some(dual) = self.entry(112240).filter(|_| dps[1] > 0.) {
            factor *= dual
                .effects()
                .find_map(|e| e.amount_factor(cast, false))
                .ok_or(Error::Entry)?;
        }
        if enraged {
            let mastery = spell(76856)
                .ok_or(Error::Entry)?
                .effects()
                .find(|e| e.effect.index == 1 && e.effect.targets.contains(&CAST))
                .ok_or(Error::Entry)?;
            let extra = if self.entry(119112).is_some() {
                raw(184362, 5)
            } else {
                0.
            };
            let Value::Number(Op::Mastery, bonus) = mastery.evaluate(Stats {
                mastery_points: stats.mastery_points + extra,
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            factor *= 1. + bonus;
        }
        let damage =
            amount * factor * (1. + stats.damage_versatility) * critical.expected(crit.min(1.));
        if !damage.is_finite() {
            return Err(Error::Overflow);
        }
        let (cap, per_stack) = if self.entry(117411).is_some() {
            let debuff = spell(445836).ok_or(Error::Entry)?;
            let e = debuff
                .effects()
                .find(|e| e.effect.index == 1 && e.effect.targets.contains(&CAST))
                .ok_or(Error::Entry)?;
            (debuff.max_stacks.ok_or(Error::Entry)?, e.raw() / 100.)
        } else {
            (0, 0.)
        };
        Ok(StormBolt {
            damage,
            gcd_ms,
            cooldown_ms,
            travel_us,
            cap,
            per_stack,
            // sc_warrior.cpp:1342,6400–6420. The buff blocks all
            // ordinary attacks. This exception requires Unrelenting Onslaught.
            during_bladestorm: self.entry(117417).is_some(),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(a: f64, b: f64) {
        assert!((a - b).abs() < 1e-9, "{a} vs {b}");
    }

    #[test]
    fn onslaught_changes_channel_access_and_honed_reflexes_changes_only_recharge() {
        let run = |extra: &[(u32, u8)]| {
            let mut ids = vec![(112198, 1), (117411, 1), (112284, 1)];
            ids.extend_from_slice(extra);
            let f = Fury::new(&ids).unwrap();
            let stats = f.precombat("pandaren", &[], false).unwrap();
            f.storm_bolt("pandaren", &stats, [100., 100.], false, false)
                .unwrap()
        };
        let plain = run(&[]);
        let honed = run(&[(118850, 1)]);
        let both = run(&[(118850, 1), (117417, 1)]);
        assert!(!plain.during_bladestorm && !honed.during_bladestorm && both.during_bladestorm);
        assert_eq!(
            (plain.gcd_ms, plain.cooldown_ms, plain.travel_us),
            (1500, 30000, 166000)
        );
        assert_eq!(honed.cooldown_ms, 27000);
        assert_eq!(both.cooldown_ms, honed.cooldown_ms);
        close(both.damage, plain.damage);
        close(honed.damage, plain.damage);
        close(both.with_overwhelmed(5).unwrap(), 1.05 * plain.damage);
        assert_eq!(both.with_overwhelmed(6), Err(Error::Stats));
        // Hasted GCD, fixed cooldown. The 20% passive of 117417
        // specifically targets Bladestorm and its two hand attacks.
        let mut aura = spell(137047).unwrap().effects();
        assert!(!aura.next().unwrap().effect.targets.contains(&CAST));
        assert!(aura.next().unwrap().effect.targets.contains(&CAST));
        assert!(!spell(444780)
            .unwrap()
            .effects()
            .any(|e| e.effect.targets.contains(&CAST)));
    }

    #[test]
    fn main_hand_power_dual_wield_mastery_and_crit_cap_are_independent() {
        let f = Fury::new(&[(112198, 1), (112281, 1), (112240, 2), (119112, 1)]).unwrap();
        let mut stats = f.precombat("dwarf", &[], false).unwrap();
        stats.strength = 1000.;
        stats.crit = 0.9;
        stats.mastery_points = 10.;
        stats.damage_versatility = 0.1;
        let bolt = |off, reck, up| {
            f.storm_bolt("dwarf", &stats, [99.99, off], reck, up)
                .unwrap()
        };
        let base = 0.285 * 1599. * 1.22 * 1.1;
        close(bolt(0., false, false).damage, base * (1. + 0.9 * 1.04));
        close(
            bolt(1., true, true).damage,
            base * 1.06 * 2.04 * (1. + 25. * 0.014),
        );
        assert_eq!(bolt(1., true, true), bolt(1000., true, true));
        assert_eq!(bolt(1., true, true).with_overwhelmed(1), Err(Error::Stats));
    }

    #[test]
    fn rejects_absent_cast_and_impossible_inputs() {
        let bare = Fury::new(&[]).unwrap();
        let stats = bare.precombat("pandaren", &[], false).unwrap();
        let cast =
            |f: &Fury, main, reck| f.storm_bolt("pandaren", &stats, [main, 100.], reck, false);
        assert_eq!(cast(&bare, 100., false), Err(Error::Entry));
        let f = Fury::new(&[(112198, 1)]).unwrap();
        assert_eq!(cast(&f, 100., true), Err(Error::Entry));
        for d in [0., -1., f64::NAN, f64::INFINITY] {
            assert_eq!(cast(&f, d, false), Err(Error::Stats));
        }
        assert_eq!(cast(&f, f64::MAX, false), Err(Error::Overflow));
    }
}
