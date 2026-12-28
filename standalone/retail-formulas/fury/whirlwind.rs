//! Fury Whirlwind, Live 18428cd. Expected direct damage before armor
//! against one target. No raid buffs, external procs or item effects.
use super::{equipped::Precombat, rage::Rage, raw, Fury};
use crate::{
    critical::CriticalDamage, shared_modifier, spell, Error, Lifetime, Ms, Op, Stats, Value,
};

/// Hold these conditions fixed over the 400 ms spell window.
#[derive(Clone, Copy, Debug, Default)]
pub struct WhirlwindState {
    pub enraged: bool,
    pub recklessness: bool,
    pub avatar: bool,
    pub overwhelmed: u8,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Whirlwind {
    /// Three [main, off] pairs. Each amount includes its own crit expectation.
    pub damage: [f64; 6],
    /// Grant once per cast before the caller applies the rage cap.
    pub rage: Rage,
    /// Improved Whirlwind refreshes the cleave buff to its maximum.
    pub cleave_stacks: u16,
    pub cleave_ms: Ms,
    /// Storm of Blood applies Rend on the first main-hand hit. The bleed
    /// must be accounted for separately, including refreshes.
    pub applies_rend: bool,
}

impl Whirlwind {
    pub fn expected_damage(&self) -> f64 {
        self.damage.iter().sum()
    }
}

// sc_warrior.cpp:6579–6601 and 6633–6644. Both later pairs use the
// same two spells. Keep the four distinct records for aura validation.
const HITS: [u32; 4] = [199667, 44949, 199852, 199851];

impl Fury {
    /// Pass this build's unbuffed stats and raw [main, off] weapon DPS.
    /// A zero off hand explicitly represents an empty slot. All attacks
    /// present are assumed to connect. This is a per-cast contribution.
    pub fn whirlwind(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: WhirlwindState,
    ) -> Result<Whirlwind, Error> {
        if weapon_dps[0] == 0.
            || weapon_dps
                .into_iter()
                .chain([
                    stats.attack_power,
                    stats.strength,
                    stats.mastery_points,
                    stats.crit,
                    stats.damage_versatility,
                ])
                .any(|x| !x.is_finite() || x < 0.)
        {
            return Err(Error::Stats);
        }
        let has = |id| self.entry(id).is_some();
        if state.overwhelmed > 0 && !has(117411) {
            return Err(Error::Entry);
        }
        let rage = self.rage_rules(state.recklessness)?.whirlwind(1)?;
        let dual = weapon_dps[1] > 0.;
        let class = spell(137050).ok_or(Error::Entry)?;
        let mut factor = (1. + stats.damage_versatility)
            * shared_modifier(&HITS, |hit| {
                class.effects().find_map(|e| e.amount_factor(hit, false))
            })?;
        if let Some(t) = self.entry(112240).filter(|_| dual) {
            factor *= shared_modifier(&HITS, |hit| {
                t.effects().find_map(|e| e.amount_factor(hit, false))
            })?;
        }
        if state.avatar {
            let buff = self.avatar_buff()?;
            factor *= shared_modifier(&HITS, |hit| {
                buff.effects().find_map(|e| e.amount_factor(hit, false))
            })?;
        }

        // sc_warrior.cpp:6542–6554. At one target Carving Blades applies,
        // Meat Cleaver requires at least three. They share a choice node.
        if has(137487) && self.raw(137487, 2) == 1. {
            factor *= 1. + self.raw(137487, 1) / 100.;
        }
        if has(136452) && self.raw(136452, 2) <= 1. {
            factor *= 1. + self.raw(136452, 1) / 100.;
        }

        // Powerful Enrage grants flat mastery points. Frenzied Enrage
        // changes haste and has no direct per-cast damage multiplier.
        if state.enraged {
            let effect = spell(76856)
                .and_then(|s| s.effects().find(|e| e.effect.index == 1))
                .ok_or(Error::Entry)?;
            if !HITS.iter().all(|id| effect.effect.targets.contains(id)) {
                return Err(Error::Entry);
            }
            let extra = if has(119112) { raw(184362, 5) } else { 0. };
            let Value::Number(Op::Mastery, bonus) = effect.evaluate(Stats {
                mastery_points: stats.mastery_points + extra,
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            factor *= 1. + bonus;
        }
        if state.overwhelmed > 0 {
            let debuff = spell(445836).ok_or(Error::Entry)?;
            if u16::from(state.overwhelmed) > debuff.max_stacks.ok_or(Error::Entry)? {
                return Err(Error::Stats);
            }
            let pct = shared_modifier(&HITS, |hit| {
                debuff
                    .effects()
                    .find(|e| e.effect.index == 1 && e.effect.targets.contains(&hit.id))
                    .map(|e| e.raw())
            })?;
            factor *= 1. + f64::from(state.overwhelmed) * pct / 100.;
        }

        let mut crit = stats.crit;
        if state.recklessness {
            let reck = spell(1719).ok_or(Error::Entry)?;
            crit += shared_modifier(&HITS, |hit| {
                reck.effects().find_map(|e| e.critical_chance_delta(hit.id))
            })?;
        }
        // The Fury passive mask enables only effects 3–6 (sc_warrior.cpp:7840).
        // Effects 1 and 2 also list Whirlwind but must not be counted again.
        let mut crit_bonus = critical.bonus();
        if let Some(t) = self.entry(112209) {
            let (amount, bonus) = shared_modifier(&HITS, |hit| {
                Some((
                    t.effects()
                        .find(|e| e.effect.index == 5)?
                        .amount_factor(hit, false)?,
                    t.effects()
                        .find(|e| e.effect.index == 6)?
                        .critical_bonus_factor(hit.id)?,
                ))
            })?;
            factor *= amount;
            crit_bonus *= bonus;
        }
        factor *= 1. + crit.min(1.) * crit_bonus;

        // player.cpp:5041–5119 and action.cpp:1516. Truncate weapon AP
        // before the Battlefield Commander multiplier, then round the sum.
        let power = self.power_factor();
        let base = if has(134033) {
            stats.strength
        } else {
            stats.attack_power
        };
        let ap = weapon_dps.map(|dps| (base * power + (6. * dps).trunc() * power).round());
        if !factor.is_finite() || ap.iter().any(|a| !a.is_finite()) {
            return Err(Error::Overflow);
        }
        let parent = spell(190411).ok_or(Error::Entry)?;
        let mut damage = [0.; 6];
        for (i, out) in damage.iter_mut().enumerate() {
            let off = i % 2;
            let id = HITS[if i < 2 { i } else { 2 + off }];
            if !parent
                .effects()
                .any(|e| e.effect.index == i as u16 + 4 && e.effect.trigger == id)
            {
                return Err(Error::Entry);
            }
            if off == 1 && !dual {
                continue;
            }
            let hit = spell(id)
                .and_then(|s| s.effects().next())
                .ok_or(Error::Entry)?;
            let Value::Number(Op::Damage, amount) = hit.evaluate(Stats {
                effective_ap: ap[off],
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            *out = amount * [1., 0.5][off] * factor;
        }
        if !damage.iter().sum::<f64>().is_finite() {
            return Err(Error::Overflow);
        }

        let (cleave_stacks, cleave_ms) = if has(112298) {
            let buff = spell(85739).ok_or(Error::Entry)?;
            let Some(Lifetime::Finite(ms)) = buff.timing.duration else {
                return Err(Error::Entry);
            };
            (buff.max_stacks.ok_or(Error::Entry)?, ms)
        } else {
            (0, 0)
        };
        Ok(Whirlwind {
            damage,
            rage,
            cleave_stacks,
            cleave_ms,
            applies_rend: has(137472),
        })
    }
}
