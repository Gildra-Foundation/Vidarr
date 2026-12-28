//! One successful, single-target Rampage, Live 18428cd. Conditional means
//! before target armor. No raid buffs, other procs, set or item effects.
//! The caller owns GCDs, resources, buff durations and the action policy.
use super::{equipped::Precombat, Fury};
use crate::{
    critical::CriticalDamage, shared_modifier, spell, Cost, Error, Lifetime, Ms, Op, Stats, Value,
};

pub(super) const HITS: [u32; 4] = [184707, 184709, 201364, 201363];

/// Conditions held through all four strikes. Berserk from this Rampage
/// is the one exception: the added strength affects only strikes 2–4.
#[derive(Clone, Copy, Debug, Default)]
pub struct RampageState {
    pub hack_on_cooldown: bool,
    pub recklessness: bool,
    pub avatar: bool,
    pub executioners_wrath: bool,
    pub brutal_finish: bool,
    pub overwhelmed: u8,
    /// Existing stacks before the first hit. Assumes none expire mid-cast.
    pub berserk_stacks: u8,
    /// Required for Rampaging Berserker. Include plate, exclude Berserk.
    /// The precombat display has already lost the fractional part of strength.
    pub strength_before_floor: Option<f64>,
}

#[derive(Clone, Copy, Debug)]
pub struct Rampage {
    /// Rage required before refunds.
    pub cost: f64,
    /// Expected damage in off/main/off/main order, including critical hits.
    pub damage: [f64; 4],
    /// Enrage always refreshes on cast, even if it was previously inactive.
    pub enrage_ms: Ms,
    pub reset_chance: f64,
    pub refund_chance: f64,
    /// Rage returned on a successful Frothing Berserker proc.
    pub refund: f64,
    /// Only start these on the successful Hack and Slash branch.
    pub hack_icd_ms: Ms,
    pub hack_buff_ms: Ms,
    /// Multiplier for the next Raging Blow or Crushing Blow on that branch.
    pub hack_multiplier: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct RampageOutcome {
    pub probability: f64,
    pub refund: f64,
    /// Apply to the shared charge pool, clamping to its capacity.
    pub restored_charges: u8,
    pub hack_and_slash: bool,
}

impl Rampage {
    pub fn expected_damage(&self) -> f64 {
        self.damage.iter().sum()
    }

    /// Independent Frothing Berserker and Hack and Slash probabilities.
    /// One check on the first strike, not one per strike. Both reset(true)
    /// calls refer to get_cooldown("raging_blow") in sc_warrior.cpp:5603–4,
    /// 7964–5. Each adds one charge (sim/cooldown.hpp:63, cooldown.cpp:370).
    pub fn outcomes(&self) -> [RampageOutcome; 4] {
        let p = self.refund_chance;
        let q = self.reset_chance;
        [(false, false), (true, false), (false, true), (true, true)].map(|(refund, reset)| {
            RampageOutcome {
                probability: (if refund { p } else { 1. - p }) * if reset { q } else { 1. - q },
                refund: if refund { self.refund } else { 0. },
                restored_charges: if reset { 2 } else { 0 },
                hack_and_slash: reset,
            }
        })
    }
}

fn duration(id: u32) -> Result<Ms, Error> {
    match spell(id).ok_or(Error::Entry)?.timing.duration {
        Some(Lifetime::Finite(ms)) if ms > 0 => Ok(ms),
        _ => Err(Error::Entry),
    }
}

fn chance(id: u32) -> Result<f64, Error> {
    let percent = spell(id).and_then(|s| s.proc_percent).ok_or(Error::Entry)?;
    if percent > 100 {
        return Err(Error::Entry);
    }
    Ok(f64::from(percent) / 100.)
}

fn direct(id: u32, hits: &[u32]) -> Result<f64, Error> {
    let aura = spell(id).ok_or(Error::Entry)?;
    shared_modifier(hits, |target| {
        aura.effects().find_map(|e| e.amount_factor(target, false))
    })
}

impl Fury {
    /// Prepare once per distinct set of conditions and reuse in the state law.
    /// Pass the unbuffed output of precombat and raw [main, off] weapon DPS.
    /// Only Rampage's four direct hits are included, not cleave, Slayer's
    /// Strike, or rewards from other abilities affected by this cast.
    pub fn rampage(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: RampageState,
    ) -> Result<Rampage, Error> {
        self.rampage_terms(stats, weapon_dps, critical, state, false)
    }

    /// The rotation supplies AP already evaluated at each strike's
    /// actual stack count (including expiry and the common proc ICD).
    pub(super) fn rampage_terms(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: RampageState,
        fixed_strength: bool,
    ) -> Result<Rampage, Error> {
        self.berserker_rank()?;
        let has = |entry| self.entry(entry).is_some();
        if !has(112277)
            || (state.recklessness && !has(112281))
            || (state.avatar && self.avatar_buff().is_err())
            || (state.executioners_wrath && !has(136453))
            || (state.brutal_finish && !(has(117411) && has(123409)))
            || (state.overwhelmed > 0 && !has(117411))
            || (state.berserk_stacks > 0 && !has(137004))
        {
            return Err(Error::Entry);
        }
        if weapon_dps.iter().any(|d| !d.is_finite() || *d <= 0.)
            || [
                stats.strength,
                stats.attack_power,
                stats.mastery_points,
                stats.crit,
                stats.damage_versatility,
            ]
            .iter()
            .any(|v| !v.is_finite() || *v < 0.)
        {
            return Err(Error::Stats);
        }

        let parent = spell(184367).ok_or(Error::Entry)?;
        let Cost::Fixed {
            resource: "Rage",
            amount,
            ..
        } = parent.cost
        else {
            return Err(Error::Entry);
        };
        // sc_warrior.cpp:5755–5778. Cost uses tenths of rage. The manual
        // Recklessness damage bonus is independent of its crit bonus.
        let mut cost = amount;
        let mut factor = direct(137050, &HITS)? * (1. + stats.damage_versatility);
        let mut crit = stats.crit;
        if state.recklessness {
            cost += self.raw(137003, 1) / 10.;
            factor *= 1. + self.raw(137003, 2) / 100.;
            let reck = spell(1719).ok_or(Error::Entry)?;
            crit += shared_modifier(&HITS, |hit| {
                reck.effects().find_map(|e| e.critical_chance_delta(hit.id))
            })?;
        }
        if cost <= 0. {
            return Err(Error::Entry);
        }
        factor *= critical.expected(crit.min(1.));
        for (active, id) in [
            (state.avatar, 107574),
            (state.executioners_wrath, 1265575),
            (state.brutal_finish, 446918),
        ] {
            if active {
                factor *= direct(id, &HITS)?;
            }
        }
        // Dual Wield Specialization, Strength of the Mountain, Rampaging
        // Berserker. Use the actual rank overrides and check all four targets.
        for entry in [112240, 117405, 137004] {
            if let Some(t) = self.entry(entry) {
                factor *= shared_modifier(&HITS, |hit| {
                    t.effects().find_map(|e| e.amount_factor(hit, false))
                })?;
            }
        }
        if state.overwhelmed != 0 {
            let debuff = spell(445836).ok_or(Error::Entry)?;
            if u16::from(state.overwhelmed) > debuff.max_stacks.ok_or(Error::Entry)? {
                return Err(Error::Stats);
            }
            let pct = shared_modifier(&HITS, |hit| {
                debuff
                    .effects()
                    .find(|e| e.effect.targets.contains(&hit.id))
                    .map(|e| e.raw())
            })?;
            factor *= 1. + f64::from(state.overwhelmed) * pct / 100.;
        }

        // Enrage precedes every hit. Powerful Enrage adds mastery points,
        // not a percentage of the existing rating (parse_effects.cpp:1053).
        let enrage = spell(184362).ok_or(Error::Entry)?;
        let mut mastery_points = stats.mastery_points;
        if has(119112) {
            mastery_points += enrage
                .effects()
                .find(|e| e.effect.index == 5)
                .ok_or(Error::Entry)?
                .raw();
        }
        let mastery = spell(76856).ok_or(Error::Entry)?;
        let bonus = shared_modifier(&HITS, |hit| {
            mastery
                .effects()
                .find(|e| e.effect.index == 1 && e.effect.targets.contains(&hit.id))
                .map(|e| e.effect.sp)
        })?;
        factor *= 1. + mastery_points * bonus / 100.;

        // player.cpp:5041–5119, action.cpp:1516. Weapon AP is truncated
        // before any AP multiplier. The off-hand penalty is applied once.
        let power = self.power_factor();
        let base = if has(134033) {
            stats.strength
        } else {
            stats.attack_power
        };
        let mut strength = [base; 2];
        if has(137004) && !fixed_strength {
            let raw = state.strength_before_floor.ok_or(Error::Stats)?;
            let berserk = spell(1269349).ok_or(Error::Entry)?;
            let cap = berserk.max_stacks.ok_or(Error::Entry)?;
            let n = u16::from(state.berserk_stacks);
            if !raw.is_finite() || raw.floor() != stats.strength || n > cap {
                return Err(Error::Stats);
            }
            let step = berserk.effects().next().ok_or(Error::Entry)?.raw() / 100.;
            // sc_warrior.cpp:5793–8 grants the new stack after hit one.
            strength = [n, (n + 1).min(cap)].map(|k| (raw * (1. + step * f64::from(k))).floor());
        }
        let mut damage = [0.; 4];
        for (i, id) in HITS.into_iter().enumerate() {
            if !parent
                .effects()
                .any(|e| e.effect.index == i as u16 + 2 && e.effect.trigger == id)
            {
                return Err(Error::Entry);
            }
            let off = i % 2 == 0;
            let weapon = (6. * weapon_dps[off as usize]).trunc();
            let ap = strength[usize::from(i != 0)];
            let effective_ap = (ap * power + weapon * power).round();
            if !effective_ap.is_finite() {
                return Err(Error::Overflow);
            }
            let hit = spell(id)
                .and_then(|s| s.effects().next())
                .ok_or(Error::Entry)?;
            let Value::Number(Op::Damage, amount) = hit.evaluate(Stats {
                effective_ap,
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            damage[i] = amount * if off { 0.5 } else { 1. } * factor;
        }
        if !damage.iter().sum::<f64>().is_finite() {
            return Err(Error::Overflow);
        }
        let hack = has(112276);
        let frothing = has(112216);
        Ok(Rampage {
            cost,
            damage,
            enrage_ms: duration(184362)?,
            reset_chance: if hack && !state.hack_on_cooldown {
                chance(383877)?
            } else {
                0.
            },
            refund_chance: if frothing { chance(392792)? } else { 0. },
            refund: cost * self.raw(112216, 2) / 100.,
            hack_icd_ms: spell(383877)
                .and_then(|s| s.timing.internal_ms)
                .ok_or(Error::Entry)?,
            hack_buff_ms: duration(383873)?,
            hack_multiplier: direct(383873, &[96103, 85384, 335098, 335100])?,
        })
    }
}
