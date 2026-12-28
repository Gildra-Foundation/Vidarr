//! Live 18428cd, Fury only. A successful Lightning Strike proc grants the
//! maximum stack count and refreshes the shared lifetime. It does not reset
//! an existing Bloodthirst cooldown. On an eligible Bloodthirst or Bloodbath
//! impact, spend one stack, grant the bonus rage and reset both cooldowns
//! after the action resolves (sc_warrior.cpp:2694–2701,2936–2942).
use super::{rage::Rage, Fury};
use crate::{shared_modifier, spell, Error, Lifetime, Ms, Op};

const ATTACKS: [u32; 2] = [23881, 335096];

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BurstOfPower {
    pub duration_ms: Ms,
    pub max_stacks: u8,
    /// Successful application blocks another proc, including a simultaneous bolt.
    pub proc_icd_ms: Ms,
    /// Shared by both attacks. This is separate from the application cooldown.
    pub consume_icd_ms: Ms,
    /// Per eligible Lightning Strike, conditional on the bolt actually firing.
    pub proc_chance: f64,
    /// Apply once while active, before consumption. Excludes the bleed (113344).
    pub direct_multiplier: f64,
    /// One additional grant per stack consumed, before the resource cap.
    pub bonus_rage: Rage,
}

impl Fury {
    pub fn burst_of_power(&self, recklessness: bool) -> Result<BurstOfPower, Error> {
        // sc_warrior.cpp:1160–1162,2383–2384. Lightning Strikes supplies
        // both the trigger and the gate for parsing the damage modifier.
        self.entry(117400).ok_or(Error::Entry)?;
        let talent = self.entry(117404).ok_or(Error::Entry)?;
        let driver = spell(talent.talent().spell).ok_or(Error::Entry)?;
        let link = talent
            .effects()
            .find(|e| e.effect.index == 1 && e.effect.op == Op::ProcLink)
            .ok_or(Error::Entry)?;
        let aura = spell(link.effect.trigger).ok_or(Error::Entry)?;

        // sc_warrior.cpp:7982–7983,8529–8532. Override the aura's initial
        // count and 101% chance. Only the consumption ICD uses its timing.
        let Some(Lifetime::Finite(duration_ms)) = aura.timing.duration else {
            return Err(Error::Entry);
        };
        let cap = aura.max_stacks.ok_or(Error::Entry)?;
        let proc_percent = driver.proc_percent.ok_or(Error::Entry)?;
        let proc_icd_ms = driver.timing.internal_ms.ok_or(Error::Entry)?;
        let consume_icd_ms = aura.timing.internal_ms.ok_or(Error::Entry)?;
        if driver.id != 437118
            || aura.id != 437121
            || cap == 0
            || link.raw() != f64::from(cap)
            || duration_ms == 0
            || !(1..=100).contains(&proc_percent)
            || proc_icd_ms == 0
            || consume_icd_ms == 0
        {
            return Err(Error::Entry);
        }

        // compile.py pins 18428cd but does not export effect attributes.
        // Guard the precise row and targets: sc_spell_data.inc:69248 has
        // 0x40 (EX_SUPPRESS_STACKING), so parse_effects.cpp:719 disables
        // scaling by stack count. A new snapshot needs this flag rechecked.
        let damage = aura
            .effects()
            .find(|e| e.effect.index == 2 && e.effect.id == 1160121 && e.effect.targets == ATTACKS)
            .ok_or(Error::Entry)?;
        let direct_multiplier = shared_modifier(&ATTACKS, |s| damage.amount_factor(s, false))?;

        // Only #2 is parsed. #3 is a Flat modifier to attack effect #2,
        // read explicitly as resource(RESOURCE_RAGE) in both constructors
        // (sc_warrior.cpp:2599,2833 and dbc/spell_data.cpp:122). Get the
        // Rage divisor from the targeted energizes, not the Flat's divisor.
        let grant = aura
            .effects()
            .find(|e| {
                e.effect.index == 3
                    && e.effect.op == Op::Flat
                    && e.effect.title.ends_with("Spell Effect 2 (12)")
                    && e.effect.targets == ATTACKS
            })
            .ok_or(Error::Entry)?;
        let divisor = shared_modifier(&ATTACKS, |s| {
            s.effects()
                .find(|e| {
                    e.effect.index == 2
                        && e.effect.op == Op::Resource
                        && e.effect.resource == "rage"
                })
                .map(|e| e.effect.divisor)
        })?;
        // gain.burst_of_power is not exempt in warrior_t::resource_gain.
        let factor = self.rage_rules(recklessness)?.generator_factor;
        Ok(BurstOfPower {
            duration_ms,
            max_stacks: cap.try_into().map_err(|_| Error::Entry)?,
            proc_icd_ms,
            consume_icd_ms,
            proc_chance: f64::from(proc_percent) / 100.,
            direct_multiplier,
            bonus_rage: Rage::from_points(grant.raw() / divisor * factor)?,
        })
    }
}

impl BurstOfPower {
    /// Chance of a grant or refresh with the proc ICD initially ready and
    /// zero aura delay. Flashing Skies can add a second simultaneous bolt.
    /// buff.cpp:2097,2209: only the first success starts the cooldown.
    pub fn trigger_probability(&self, bolts: u8) -> Result<f64, Error> {
        let p = self.proc_chance;
        match bolts {
            0 => Ok(0.),
            1 => Ok(p),
            2 => Ok(p + (1. - p) * p),
            _ => Err(Error::Stats),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fury::Strike;

    #[test]
    fn one_application_at_most_even_with_two_bolts() {
        let fury = Fury::new(&[(117400, 1), (117404, 1)]).unwrap();
        let burst = fury.burst_of_power(false).unwrap();
        assert_eq!(burst.duration_ms, 15_000);
        assert_eq!(burst.max_stacks, 2);
        assert_eq!((burst.proc_icd_ms, burst.consume_icd_ms), (100, 250));
        assert_eq!(burst.trigger_probability(0), Ok(0.));
        assert_eq!(burst.trigger_probability(1), Ok(0.15));
        assert!((burst.trigger_probability(2).unwrap() - 0.2775).abs() < 1e-14);
        assert_eq!(burst.trigger_probability(3), Err(Error::Stats));
    }

    #[test]
    fn direct_bonus_and_separate_grant_on_both_attacks() {
        let fury = Fury::new(&[(117400, 1), (117404, 1), (112281, 1), (119139, 1)]).unwrap();
        for (reck, base, extra) in [(false, 8., 2.), (true, 12., 3.)] {
            let burst = fury.burst_of_power(reck).unwrap();
            assert_eq!(burst.direct_multiplier, 1.35);
            assert_eq!(burst.bonus_rage.points(), extra);
            let rules = fury.rage_rules(reck).unwrap();
            for strike in [Strike::Bloodthirst, Strike::Bloodbath] {
                assert_eq!(rules.strike(strike).unwrap().points(), base);
            }
        }
        let bleed = spell(113344).unwrap();
        assert!(spell(437121)
            .unwrap()
            .effects()
            .all(|e| e.amount_factor(bleed, true).is_none()
                && e.amount_factor(bleed, false).is_none()));
    }

    #[test]
    fn requires_both_talents_and_a_valid_recklessness_state() {
        for entry in [117400, 117404] {
            let fury = Fury::new(&[(entry, 1)]).unwrap();
            assert_eq!(fury.burst_of_power(false), Err(Error::Entry));
        }
        let fury = Fury::new(&[(117400, 1), (117404, 1)]).unwrap();
        assert_eq!(fury.burst_of_power(true), Err(Error::Entry));
    }
}
