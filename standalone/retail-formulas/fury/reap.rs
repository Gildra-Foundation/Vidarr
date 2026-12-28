//! Single-target Reap the Storm, Live 18428cd. Conditional reward for
//! an eligible Sudden Death consumption with the internal cooldown ready.
use super::{equipped::Precombat, raw, Fury};
use crate::{critical::CriticalDamage, spell, Error, Ms, Op, Stats, Value};

const HIT: u32 = 446005;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Reap {
    /// Main-hand physical expectation before armor and prior Overwhelmed stacks.
    pub damage: f64,
    /// Overwhelmed stacks granted after the hit, before the target cap.
    pub add: u8,
    pub icd_ms: Ms,
}

impl Fury {
    /// sc_warrior.cpp:4527–4565. Both Execute hands strike before Reap.
    /// The caller applies existing Overwhelmed, then the new stack, then
    /// Unrelenting Onslaught. The single-target Slayer list has no Avatar.
    pub fn reap(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        enraged: bool,
        recklessness: bool,
    ) -> Result<Reap, Error> {
        let talent = self.entry(117406).ok_or(Error::Entry)?;
        let demise = self.entry(117385).ok_or(Error::Entry)?;
        // Cleave and Rampage share a target-count gate (3713–3718,
        // 5589–5595,5656–5662). Only Execute can proc on one target.
        if talent.talent().spell != 444775
            || self.entry(117411).is_none()
            || self.entry(112301).is_none()
            || self.raw(117406, 2) <= 1.
        {
            return Err(Error::Entry);
        }
        let chance = demise
            .effects()
            .find(|e| e.effect.index == 2)
            .ok_or(Error::Entry)?
            .evaluate(Stats::default())?;
        if chance != Value::Number(Op::Fraction, 1.) {
            return Err(Error::Entry);
        }
        let icd_ms = spell(talent.talent().spell)
            .and_then(|s| s.timing.internal_ms)
            .filter(|&v| v > 0)
            .ok_or(Error::Entry)?;
        if weapon_dps[0] == 0.
            || weapon_dps
                .into_iter()
                .chain([
                    stats.strength,
                    stats.attack_power,
                    stats.crit,
                    stats.mastery_points,
                    stats.damage_versatility,
                ])
                .any(|x| !x.is_finite() || x < 0.)
        {
            return Err(Error::Stats);
        }

        // M70:1842–1860,7521. Background attack with the main-hand weapon,
        // no Slayer's Strike check and no independent Sudden Death roll.
        let power = self.power_factor();
        let base = if self.entry(134033).is_some() {
            stats.strength
        } else {
            stats.attack_power
        };
        let effective_ap = (base * power + (6. * weapon_dps[0]).trunc() * power).round();
        if !effective_ap.is_finite() {
            return Err(Error::Overflow);
        }
        let hit = spell(HIT).ok_or(Error::Entry)?;
        let effect = hit
            .effects()
            .find(|e| e.effect.index == 1)
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Damage, amount) = effect.evaluate(Stats {
            effective_ap,
            ..Stats::default()
        })?
        else {
            return Err(Error::Entry);
        };
        let mut factor = (1. + stats.damage_versatility)
            * spell(137050)
                .ok_or(Error::Entry)?
                .effects()
                .find_map(|e| e.amount_factor(hit, false))
                .ok_or(Error::Entry)?;
        if let Some(dual) = self.entry(112240).filter(|_| weapon_dps[1] > 0.) {
            factor *= dual
                .effects()
                .find_map(|e| e.amount_factor(hit, false))
                .ok_or(Error::Entry)?;
        }
        if enraged {
            let mastery = spell(76856)
                .ok_or(Error::Entry)?
                .effects()
                .find(|e| e.effect.index == 1 && e.effect.targets.contains(&HIT))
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
        let mut crit = stats.crit;
        if recklessness {
            crit += self
                .entry(112281)
                .ok_or(Error::Entry)?
                .effects()
                .find_map(|e| e.critical_chance_delta(HIT))
                .ok_or(Error::Entry)?;
        }
        if !spell(445836)
            .ok_or(Error::Entry)?
            .effects()
            .any(|e| e.effect.index == 1 && e.effect.targets.contains(&HIT))
        {
            return Err(Error::Entry);
        }
        let damage = amount * factor * critical.expected(crit.min(1.));
        if !damage.is_finite() {
            return Err(Error::Overflow);
        }
        Ok(Reap {
            damage,
            add: u8::from(self.entry(117407).is_some()),
            icd_ms,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const REQUIRED: [u32; 4] = [117411, 117406, 117385, 112301];

    fn build(extra: &[u32]) -> Fury {
        let entries = REQUIRED
            .into_iter()
            .chain(extra.iter().copied())
            .map(|id| (id, 1))
            .collect::<Vec<_>>();
        Fury::new(&entries).unwrap()
    }

    fn inputs(f: &Fury) -> Precombat {
        let mut stats = f.precombat("pandaren", &[], false).unwrap();
        stats.strength = 1000.;
        stats.attack_power = 1000.;
        stats.crit = 0.25;
        stats.mastery_points = 10.;
        stats.damage_versatility = 0.1;
        stats
    }

    #[test]
    fn one_main_hand_strike_applies_the_new_stack_only_after_damage() {
        let f = build(&[]);
        let stats = inputs(&f);
        let hit = |build: &Fury, off| {
            build
                .reap(
                    &stats,
                    [100.15, off],
                    CriticalDamage::default(),
                    false,
                    false,
                )
                .unwrap()
        };
        let bare = hit(&f, 0.);
        assert_eq!((bare.add, bare.icd_ms), (0, 500));
        assert!((bare.damage - 1600. * 7.71909 * 1.22 * 1.25 * 1.10).abs() < 1e-8);
        let blades = build(&[117407, 117417]);
        let grant = hit(&blades, 80.);
        assert_eq!(grant, Reap { add: 1, ..bare });
        assert_eq!(grant, hit(&blades, 150.));
    }

    #[test]
    fn power_dual_wield_mastery_and_capped_recklessness_apply_once() {
        let f = build(&[112281, 112240, 119112, 134033]);
        let mut stats = inputs(&f);
        stats.crit = 0.95;
        stats.attack_power = 1030.;
        let hit = f
            .reap(&stats, [100.15, 80.], CriticalDamage::default(), true, true)
            .unwrap();
        let expected = 1648. * 7.71909 * 1.22 * 1.03 * 1.35 * 2. * 1.10;
        assert!((hit.damage - expected).abs() < 1e-8);
    }

    #[test]
    fn reject_missing_trigger_conditions_and_invalid_weapon() {
        let f = build(&[]);
        let stats = inputs(&f);
        let hit = |build: &Fury, main, reck| {
            build.reap(&stats, [main, 80.], CriticalDamage::default(), false, reck)
        };
        for missing in REQUIRED {
            let entries = REQUIRED
                .into_iter()
                .filter(|&id| id != missing)
                .map(|id| (id, 1))
                .collect::<Vec<_>>();
            assert_eq!(
                hit(&Fury::new(&entries).unwrap(), 100., false),
                Err(Error::Entry)
            );
        }
        assert_eq!(hit(&f, 100., true), Err(Error::Entry));
        assert_eq!(hit(&f, 0., false), Err(Error::Stats));
        assert_eq!(hit(&f, f64::NAN, false), Err(Error::Stats));
    }
}
