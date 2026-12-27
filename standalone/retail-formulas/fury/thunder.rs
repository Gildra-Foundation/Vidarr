//! Live 18428cd, one target. Thunder Clap and Lightning Strike are
//! distinct rewards. A Lightning roll occurs once per eligible cast,
//! including Raging Blow, never separately for each weapon.
//! Static player stats, successful hits, no item or raid effects.
use super::{equipped::Precombat, rage::Rage, raw, Fury};
use crate::{
    critical::CriticalDamage, shared_modifier, spell, Bound, Cost, Error, Lifetime, Ms, Op, Stats,
    Value,
};

const CLAP: u32 = 6343;
const BOLT: u32 = 435791;

#[derive(Clone, Copy, Debug, Default)]
pub struct ThunderState {
    pub enraged: bool,
    pub recklessness: bool,
    pub avatar: bool,
    pub burst_on_cooldown: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct LightningStrike {
    pub chance: f64,
    /// Expected Nature damage conditional on a proc, including crit.
    pub damage: f64,
    /// Thorim's Might grants this amount on a proc only.
    pub rage: Rage,
    /// Conditional probabilities after Lightning Strike. The caller owns
    /// the resulting buffs. A short Avatar does not reset Thunder Clap.
    pub burst_chance: f64,
    pub avatar_chance: f64,
    /// Thorim's Might modifies both hands of the triggering attack
    /// independently of whether a bolt occurs.
    pub raging_blow_multiplier: f64,
}

impl LightningStrike {
    pub fn expected_damage(&self) -> f64 {
        self.chance * self.damage
    }
}

#[derive(Clone, Copy, Debug)]
pub struct ThunderClap {
    /// Physical component before mitigation, excluding the bolt and Rend.
    pub damage: f64,
    pub cost: Rage,
    pub rage: Rage,
    /// Unhasted duration including Storm Surge when active.
    pub base_cooldown_ms: Ms,
    /// Wall time assuming haste and buffs remain fixed throughout recharge.
    pub cooldown_ms: Ms,
    pub cleave_stacks: u16,
    pub cleave_ms: Ms,
    pub applies_rend: bool,
    pub lightning: LightningStrike,
}

impl ThunderClap {
    /// action.cpp:1677 and player.cpp:8466. Crashing Thunder does not
    /// change the school of 6343. Only the physical share faces armor.
    pub fn armor_affected_fraction(&self) -> f64 {
        if self.damage == 0. {
            return 0.;
        }
        self.damage / (self.damage + self.lightning.expected_damage())
    }
}

fn targeted(id: u32, index: u16, target: u32) -> Result<Bound, Error> {
    spell(id)
        .and_then(|s| {
            s.effects()
                .find(|e| e.effect.index == index && e.effect.targets.contains(&target))
        })
        .ok_or(Error::Entry)
}

fn direct(id: u32, index: u16, target: u32) -> Result<f64, Error> {
    targeted(id, index, target)?
        .amount_factor(spell(target).ok_or(Error::Entry)?, false)
        .ok_or(Error::Entry)
}

fn gain(id: u32, index: u16, flat: f64, scale: f64) -> Result<Rage, Error> {
    let source = spell(id)
        .and_then(|s| s.effects().find(|e| e.effect.index == index))
        .ok_or(Error::Entry)?;
    if source.effect.op != Op::Resource || source.effect.resource != "rage" {
        return Err(Error::Entry);
    }
    Rage::from_points((source.raw() + flat) / source.effect.divisor * scale)
}

struct Offense {
    ap: f64,
    dual: bool,
    mastery: f64,
    versatility: f64,
    crit: f64,
    crit_bonus: f64,
    state: ThunderState,
}

impl Fury {
    fn thunder_offense(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: ThunderState,
    ) -> Result<Offense, Error> {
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
        if (state.recklessness && self.entry(112281).is_none())
            || (state.avatar && self.entry(112285).is_none() && self.entry(117402).is_none())
        {
            return Err(Error::Entry);
        }
        // Both spells use default main-hand AP, player.cpp:5041–5119.
        let power = self.power_factor();
        let base = if self.entry(134033).is_some() {
            stats.strength
        } else {
            stats.attack_power
        };
        let ap = (base * power + (weapon_dps[0] * 6.).trunc() * power).round();
        if !ap.is_finite() {
            return Err(Error::Overflow);
        }
        let extra = if self.entry(119112).is_some() {
            raw(184362, 5)
        } else {
            0.
        };
        Ok(Offense {
            ap,
            dual: weapon_dps[1] > 0.,
            mastery: stats.mastery_points + extra,
            versatility: stats.damage_versatility,
            crit: stats.crit,
            crit_bonus: critical.bonus(),
            state,
        })
    }

    fn thunder_hit(&self, id: u32, terms: &Offense) -> Result<f64, Error> {
        let hit = spell(id).ok_or(Error::Entry)?;
        let Value::Number(Op::Damage, amount) =
            hit.effects().next().ok_or(Error::Entry)?.evaluate(Stats {
                effective_ap: terms.ap,
                ..Stats::default()
            })?
        else {
            return Err(Error::Entry);
        };
        let mut factor = direct(137050, 1, id)? * (1. + terms.versatility);
        if terms.dual {
            if let Some(t) = self.entry(112240) {
                factor *= t
                    .effects()
                    .find_map(|e| e.amount_factor(hit, false))
                    .ok_or(Error::Entry)?;
            }
        }
        let state = terms.state;
        if state.enraged {
            let Value::Number(Op::Mastery, mastery) = targeted(76856, 1, id)?.evaluate(Stats {
                mastery_points: terms.mastery,
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            factor *= 1. + mastery;
        }
        if state.avatar {
            factor *= direct(107574, 1, id)?;
        }
        let mut crit = terms.crit;
        let mut bonus = terms.crit_bonus;
        if state.recklessness {
            crit += targeted(1719, 4, id)?
                .critical_chance_delta(id)
                .ok_or(Error::Entry)?;
        }

        let crashing = self.entry(117413).is_some();
        if id == BOLT {
            // Fury #11 is an additional label-specific multiplier.
            factor *= direct(137050, 11, BOLT)?;
            if crashing {
                factor *= direct(436707, 1, BOLT)?;
            }
            if self.entry(136069).is_some() {
                factor *= direct(1270723, 1, BOLT)?;
                bonus *= targeted(1270723, 2, BOLT)?
                    .critical_bonus_factor(BOLT)
                    .ok_or(Error::Entry)?;
            }
        } else {
            factor *= direct(137050, 10, CLAP)?;
            if crashing {
                factor *= direct(436707, 4, CLAP)?;
                if self.entry(112209).is_some() {
                    // Crashing Thunder modifies Barbaric Training #3/#4.
                    // The Whirlwind and Raging Blow effects #5/#6 do not apply.
                    factor *= 1.
                        + (targeted(383082, 3, CLAP)?.raw() + targeted(436707, 7, 383082)?.raw())
                            / 100.;
                    bonus *= 1.
                        + (targeted(383082, 4, CLAP)?.raw() + targeted(436707, 8, 383082)?.raw())
                            / 100.;
                }
            }
            if self.storm_surge(state) {
                factor *= direct(107574, 9, CLAP)?;
            }
        }
        let value = amount * factor * (1. + crit.min(1.) * bonus);
        if value.is_finite() {
            Ok(value)
        } else {
            Err(Error::Overflow)
        }
    }

    fn storm_surge(&self, state: ThunderState) -> bool {
        // sc_warrior.cpp:1160–1166 enables Avatar #9/#10 conditionally.
        state.avatar && self.entry(117400).is_some() && self.entry(136070).is_some()
    }

    /// The same law applies to Thunder Clap, Raging Blow, Crushing Blow and
    /// Execute (sc_warrior.cpp:4162, 5042, 5208, 4567). Do not apply it
    /// twice to the two hands of a single Raging Blow.
    pub fn lightning_strikes(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: ThunderState,
    ) -> Result<LightningStrike, Error> {
        self.lightning_law(&self.thunder_offense(stats, weapon_dps, critical, state)?)
    }

    fn lightning_law(&self, terms: &Offense) -> Result<LightningStrike, Error> {
        let thorim = self.entry(118834).is_some();
        let raging_blow_multiplier = if thorim {
            shared_modifier(&[96103, 85384, 335098, 335100], |hit| {
                spell(436152)?
                    .effects()
                    .find_map(|e| e.amount_factor(hit, false))
            })?
        } else {
            1.
        };
        if self.entry(117400).is_none() {
            return Ok(LightningStrike {
                chance: 0.,
                damage: 0.,
                rage: Rage::from_points(0.)?,
                burst_chance: 0.,
                avatar_chance: 0.,
                raging_blow_multiplier,
            });
        }
        let mut chance = self.raw(117400, 1) / 100.;
        // Gathering Clouds modifies the base chance first (label 3168).
        if self.entry(117389).is_some() {
            chance *= 1. + targeted(436201, 1, 434969)?.raw() / 100.;
        }
        if terms.state.avatar {
            chance *= 1. + self.raw(117400, 2) / 100.;
        }
        // sc_warrior.cpp:2367 and 9369: Thorim's Might is explicitly
        // exempt from the Recklessness resource multiplier.
        let added = if thorim {
            targeted(436152, 1, BOLT)?.raw()
        } else {
            0.
        };
        let burst_chance = if self.entry(117404).is_some() && !terms.state.burst_on_cooldown {
            f64::from(
                spell(437118)
                    .and_then(|s| s.proc_percent)
                    .ok_or(Error::Entry)?,
            ) / 100.
        } else {
            0.
        };
        let avatar_chance = if terms.state.avatar {
            0.
        } else {
            self.raw(117402, 2) / 100.
        };
        Ok(LightningStrike {
            chance: chance.min(1.),
            damage: self.thunder_hit(BOLT, terms)?,
            rage: gain(BOLT, 2, added, 1.)?,
            burst_chance,
            avatar_chance,
            raging_blow_multiplier,
        })
    }

    /// Use only when Thunder Blast is inactive (sc_warrior.cpp:4194).
    /// Rage is the grant from Clap itself. Add the separate Lightning reward
    /// on its branch only. Cleave and Rend are reported, not consumed here.
    pub fn thunder_clap(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: ThunderState,
    ) -> Result<ThunderClap, Error> {
        let spell_data = spell(CLAP).ok_or(Error::Entry)?;
        if self.entry(112205).is_none() || spell_data.cost != Cost::Complex {
            return Err(Error::Entry);
        }
        let terms = self.thunder_offense(stats, weapon_dps, critical, state)?;
        let crashing = self.entry(117413).is_some();
        // DBC sc_spell_data.inc:91595–6 has two specialization rows.
        // Fury is power #2 (312437, 200 tenths); Crashing Thunder #6
        // modifies that row (player.cpp:15882,16025). Cost::Complex
        // does not expose the per-specialization amounts. Pinned in tests.
        let (cost_factor, added) = if crashing {
            (
                1. + targeted(436707, 6, CLAP)?.raw() / 100.,
                targeted(436707, 5, CLAP)?.raw(),
            )
        } else {
            (1., 0.)
        };
        let cost = Rage::from_points(20. * cost_factor)?;
        let rage = gain(
            CLAP,
            4,
            added,
            self.rage_rules(state.recklessness)?.generator_factor,
        )?;
        let (cleave_stacks, cleave_ms) = if crashing && self.entry(112298).is_some() {
            let buff = spell(85739).ok_or(Error::Entry)?;
            let Some(Lifetime::Finite(ms)) = buff.timing.duration else {
                return Err(Error::Entry);
            };
            (buff.max_stacks.ok_or(Error::Entry)?, ms)
        } else {
            (0, 0)
        };
        let mut base = spell_data.timing.cooldown_ms.ok_or(Error::Entry)? as f64;
        if self.storm_surge(state) {
            base *= 1. + targeted(107574, 10, CLAP)?.raw() / 100.;
        }
        // Warrior #1 makes the shared Clap/Blast cooldown hasted.
        // attack.cpp:323, parse_effects.hpp:1143, timespan.hpp:132.
        targeted(137047, 1, CLAP)?;
        let mut haste = stats.attack_haste;
        if state.enraged && self.entry(112267).is_some() {
            haste /= 1. + raw(184362, 1) / 100.;
        }
        let duration = base * haste;
        if !(1. ..Ms::MAX as f64).contains(&duration) {
            return Err(Error::Stats);
        }
        Ok(ThunderClap {
            damage: self.thunder_hit(CLAP, &terms)?,
            rage,
            cost,
            base_cooldown_ms: base as Ms,
            cooldown_ms: duration as Ms,
            cleave_stacks,
            cleave_ms,
            applies_rend: crashing && self.entry(137472).is_some(),
            lightning: self.lightning_law(&terms)?,
        })
    }
}
