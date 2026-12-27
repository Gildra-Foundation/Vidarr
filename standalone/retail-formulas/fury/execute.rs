//! Single-target Execute, specialization 72 (Live 18428cd). Successful
//! attacks and fixed haste. No item or raid effects.
//! The caller owns proc probabilities, bleeds, target armor, rage cap,
//! Anger Management and stack lifetimes.
use super::{equipped::Precombat, rage::Rage, raw, Fury};
use crate::{
    critical::CriticalDamage, shared_modifier, spell, Bound, Cost, Error, Lifetime, Ms, Op, Stats,
    Value,
};

const CAST: u32 = 5308;
const HANDS: [u32; 2] = [280849, 163558];
const EXECUTIONER: u32 = 445584;

/// Outcome of the main-hand Dominance check. This describes the order
/// of the Executioner aura, not a second, independent chance of a stack.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum ExecutionerProc {
    #[default]
    None,
    /// With default aura delay the buff is applied after both hits.
    Delayed,
    /// With zero aura delay it is visible to the off hand.
    Immediate,
}

#[derive(Clone, Copy, Debug, Default)]
pub struct ExecuteState {
    pub enraged: bool,
    pub recklessness: bool,
    pub avatar: bool,
    pub overwhelmed: u8,
    /// Existing Executioner stacks at main-hand impact.
    pub executioner: u8,
    /// Stacks before cast. New procs do not retroactively grant readiness.
    pub sudden_death: u8,
    /// A successful RPPM proc on the parent, after its cost and cooldown.
    pub sudden_death_proc: bool,
    /// A main-hand Slayer's Strike crossed the Imminent Demise threshold.
    pub imminent_demise_proc: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct Execute {
    /// Main then off hand. Includes crit, excludes all secondary attacks.
    pub damage: [f64; 2],
    pub minimum_cost: Rage,
    pub maximum_cost: Rage,
    /// Grant once, after spending, before the cap.
    pub rage: Rage,
    pub threshold_pct: f64,
    /// Unhasted, after Massacre. Apply a proc reset separately.
    pub base_cooldown_ms: Ms,
    /// Wall time with constant haste, before any reset.
    pub cooldown_ms: Ms,
    pub resets_cooldown: bool,
    pub sudden_death: u8,
    pub sudden_death_remaining: u8,
    pub consumes_sudden_death: bool,
    pub applies_deep_wounds: bool,
    pub executioners_wrath_ms: Ms,
    pub triggers_imminent_demise: bool,
    /// Conditional on the separate Reap the Storm ICD being ready.
    pub reap_chance_if_ready: f64,
    pub bladestorm_reduction_ms: Ms,
    /// Number to attempt to add, before the target stack cap.
    pub overwhelmed_added: u8,
}

impl Execute {
    pub fn expected_damage(&self) -> f64 {
        self.damage[0] + self.damage[1]
    }

    /// The caller checks the cooldown, GCD and resources separately.
    pub fn target_ready(&self, health_pct: f64) -> bool {
        (0. ..=100.).contains(&health_pct)
            && (self.sudden_death > 0 || health_pct <= self.threshold_pct)
    }

    /// action.cpp:1183–1228, sc_warrior.cpp:1277,4484–4594. Fury inherits
    /// the generic range cost. Only the Arms implementation explicitly
    /// waives it for Sudden Death (4321). No damage scales with excess rage.
    pub fn cost(&self, current: Rage) -> Option<Rage> {
        (current >= self.minimum_cost).then(|| current.min(self.maximum_cost))
    }

    /// The DBC lists an additional full discount for Sudden Death. The
    /// pinned Fury parser doesn't bind that buff's cost effects. Keep this
    /// alternate interpretation explicit until verified independently.
    pub fn dbc_cost(&self, current: Rage) -> Option<Rage> {
        if self.sudden_death > 0 {
            Some(Rage::default())
        } else {
            self.cost(current)
        }
    }
}

fn targeted(id: u32, index: u16, targets: &[u32]) -> Result<Bound, Error> {
    spell(id)
        .and_then(|s| {
            s.effects().find(|e| {
                e.effect.index == index && targets.iter().all(|t| e.effect.targets.contains(t))
            })
        })
        .ok_or(Error::Entry)
}

fn direct(id: u32, index: u16) -> Result<f64, Error> {
    let source = targeted(id, index, &HANDS)?;
    shared_modifier(&HANDS, |hit| source.amount_factor(hit, false))
}

impl Fury {
    /// Duration per stack from application. Deadly Focus targets label
    /// 5931 (sc_spell_data.inc:82673,133820, player.cpp:15370,15831).
    /// Execute never consumes these stacks. At the cap a new application
    /// still has its own expiration and leaves earlier expirations intact
    /// (sc_warrior.cpp:8517, buff.cpp:2497,2663). At zero stacks, any
    /// remaining expirations are cleared (buff.cpp:2254,2896).
    pub fn executioner_duration_ms(&self) -> Result<Ms, Error> {
        self.entry(117411).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(duration)) =
            spell(EXECUTIONER).ok_or(Error::Entry)?.timing.duration
        else {
            return Err(Error::Entry);
        };
        let Some(focus) = self.entry(136075) else {
            return Ok(duration);
        };
        let extension = targeted(focus.talent().spell, 1, &[EXECUTIONER])?;
        if extension.effect.op != Op::Flat || extension.raw() < 0. || extension.raw().fract() != 0.
        {
            return Err(Error::Entry);
        }
        duration
            .checked_add(extension.raw() as Ms)
            .ok_or(Error::Overflow)
    }

    /// Use the same precombat totals as Rampage. Zero off-hand DPS means
    /// an empty slot. On the main-hand branch add Dominance separately.
    /// Thane checks Lightning once after both hands (sc_warrior.cpp:4567).
    pub fn execute(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: ExecuteState,
    ) -> Result<Execute, Error> {
        // A delayed stack and no proc yield the same damage and stack
        // count for this cast. Imminent Demise implies a proc.
        let proc = if state.imminent_demise_proc {
            ExecutionerProc::Delayed
        } else {
            ExecutionerProc::None
        };
        self.execute_with_proc(stats, weapon_dps, critical, state, proc)
    }

    /// Conditional on a specific main-hand Dominance branch. Use the
    /// same branch to count Slayer's Strike and the new stack externally.
    pub fn execute_with_proc(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: ExecuteState,
        proc: ExecutionerProc,
    ) -> Result<Execute, Error> {
        let has = |id| self.entry(id).is_some();
        if (state.avatar && !(has(112285) || has(117402)))
            || ((state.executioner > 0 || state.overwhelmed > 0 || proc != ExecutionerProc::None)
                && !has(117411))
            || ((state.sudden_death > 0 || state.sudden_death_proc || state.imminent_demise_proc)
                && !has(112301))
            || (state.imminent_demise_proc && (!has(117385) || proc == ExecutionerProc::None))
        {
            return Err(Error::Entry);
        }
        let cap = |id| spell(id).and_then(|s| s.max_stacks).ok_or(Error::Entry);
        let sudden_cap = cap(52437)?;
        let executioner_cap = cap(EXECUTIONER)?;
        if weapon_dps[0] == 0.
            || weapon_dps
                .into_iter()
                .chain([
                    stats.attack_power,
                    stats.strength,
                    stats.crit,
                    stats.mastery_points,
                    stats.damage_versatility,
                ])
                .any(|x| !x.is_finite() || x < 0.)
            || u16::from(state.executioner) > executioner_cap
            || u16::from(state.overwhelmed) > cap(445836)?
            || u16::from(state.sudden_death) > sudden_cap
        {
            return Err(Error::Stats);
        }
        let parent = spell(CAST).ok_or(Error::Entry)?;
        let Cost::Range {
            resource: "Rage",
            minimum,
            maximum,
            ..
        } = parent.cost
        else {
            return Err(Error::Entry);
        };
        // Full reductions short-circuit before the secondary cost. The
        // passive parser also modifies effect #3 in tenths of rage
        // (player.cpp:15826,16049,16165 and dbc/dbc.hpp:640–645).
        let gain = parent
            .effects()
            .find(|e| {
                e.effect.index == 3 && e.effect.op == Op::Resource && e.effect.resource == "rage"
            })
            .ok_or(Error::Entry)?;
        let mut grant = gain.raw();
        let mut cost_factor = 1.;
        if has(112300) {
            cost_factor += targeted(316402, 1, &[CAST])?.raw() / 100.;
            grant += targeted(316402, 3, &[CAST])?.raw();
        }
        if state.sudden_death > 0 && targeted(52437, 2, &[CAST])?.raw() != -100. {
            return Err(Error::Entry);
        }
        let executioners_wrath_ms = if has(136453) {
            grant += targeted(1265570, 1, &[CAST])?.raw();
            let id = spell(1265570)
                .and_then(|s| s.effects().find(|e| e.effect.index == 2))
                .ok_or(Error::Entry)?
                .effect
                .trigger;
            let Some(Lifetime::Finite(ms)) = spell(id).ok_or(Error::Entry)?.timing.duration else {
                return Err(Error::Entry);
            };
            ms
        } else {
            0
        };
        // sc_warrior.cpp:9361–9378 applies Recklessness once to this grant.
        let rage = Rage::from_points(
            grant / gain.effect.divisor * self.rage_rules(state.recklessness)?.generator_factor,
        )?;

        // sc_warrior.cpp:4500–4518,4582–4593 and Warrior #1. The
        // specialization spell stays 5308 even with Massacre selected.
        let threshold_pct = if has(112279) {
            self.raw(112279, 2)
        } else {
            20.
        };
        let base_cooldown_ms = parent
            .timing
            .cooldown_ms
            .ok_or(Error::Entry)?
            .checked_sub(self.raw(112279, 3) as Ms)
            .ok_or(Error::Entry)?;
        targeted(137047, 1, &[CAST])?;
        let mut haste = stats.attack_haste;
        if state.enraged && has(112267) {
            haste /= 1. + raw(184362, 1) / 100.;
        }
        let cooldown = base_cooldown_ms as f64 * haste;
        if !(1. ..Ms::MAX as f64).contains(&cooldown) {
            return Err(Error::Stats);
        }

        let mut factor = direct(137050, 1)? * (1. + stats.damage_versatility);
        if weapon_dps[1] > 0. {
            if let Some(t) = self.entry(112240) {
                factor *= shared_modifier(&HANDS, |hit| {
                    t.effects().find_map(|e| e.amount_factor(hit, false))
                })?;
            }
        }
        if has(117398) {
            // The first Malice effect is masked for Fury (sc_warrior.cpp:7876).
            factor *= direct(444779, 2)?;
        }
        if has(118834) {
            factor *= direct(436152, 2)?;
        }
        if state.avatar {
            factor *= direct(107574, 1)?;
        }
        if state.enraged {
            let extra = if has(119112) { raw(184362, 5) } else { 0. };
            let Value::Number(Op::Mastery, mastery) =
                targeted(76856, 1, &HANDS)?.evaluate(Stats {
                    mastery_points: stats.mastery_points + extra,
                    ..Stats::default()
                })?
            else {
                return Err(Error::Entry);
            };
            factor *= 1. + mastery;
        }
        factor *= 1. + f64::from(state.overwhelmed) * targeted(445836, 1, &HANDS)?.raw() / 100.;

        let mut crit = stats.crit;
        let mut bonus = critical.bonus();
        if state.recklessness {
            crit += targeted(1719, 4, &HANDS)?
                .critical_chance_delta(HANDS[0])
                .ok_or(Error::Entry)?;
        }
        if let Some(t) = self.entry(112248) {
            // The flat crit on Cruel Strikes is already in Precombat.
            bonus *= shared_modifier(&HANDS, |hit| {
                t.effects().find_map(|e| e.critical_bonus_factor(hit.id))
            })?;
        }
        // Only MH can trigger Slayer's Strike. Its damage resolves before
        // the stack and before OH (sc_warrior.cpp:1696,2439,4437,4538).
        // Flag 490 on 445584 defers the application only at positive aura
        // delay (buff.cpp:777,2138,2172). OH reads live stacks.
        let mh = u16::from(state.executioner);
        let oh = (mh + u16::from(proc == ExecutionerProc::Immediate)).min(executioner_cap);
        let amount_step = if oh > 0 {
            direct(EXECUTIONER, 1)? - 1.
        } else {
            0.
        };
        let (crit_step, bonus_step) = if oh > 0 && has(117381) {
            (
                targeted(EXECUTIONER, 2, &HANDS)?
                    .critical_chance_delta(HANDS[0])
                    .ok_or(Error::Entry)?,
                targeted(EXECUTIONER, 3, &HANDS)?
                    .critical_bonus_factor(HANDS[0])
                    .ok_or(Error::Entry)?
                    - 1.,
            )
        } else {
            (0., 0.)
        };
        let factors = [mh, oh].map(|n| {
            let stacks = f64::from(n);
            let chance = (crit + stacks * crit_step).min(1.);
            let crit_bonus = bonus * (1. + stacks * bonus_step);
            factor * (1. + stacks * amount_step) * (1. + chance * crit_bonus)
        });

        // player.cpp:5041–5119 and action.cpp:1516. Weapon AP and the
        // off-hand penalty are independent. The parent has no direct hit.
        let base = if has(134033) {
            stats.strength
        } else {
            stats.attack_power
        };
        let power = self.power_factor();
        let mut damage = [0.; 2];
        for (i, id) in HANDS.into_iter().enumerate() {
            if !parent
                .effects()
                .any(|e| e.effect.index == i as u16 + 1 && e.effect.trigger == id)
            {
                return Err(Error::Entry);
            }
            if weapon_dps[i] == 0. {
                continue;
            }
            let effective_ap = (base * power + (6. * weapon_dps[i]).trunc() * power).round();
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
            damage[i] = amount * [1., 0.5][i] * factors[i];
        }
        if !damage.iter().sum::<f64>().is_finite() {
            return Err(Error::Overflow);
        }

        // Parent RPPM and main-hand Imminent Demise reset the already
        // started cooldown (1712–1717,2427–2435). Consume one stack after
        // both hits, including a possible new one (4546–4565).
        let available = (u16::from(state.sudden_death)
            + u16::from(state.sudden_death_proc)
            + u16::from(state.imminent_demise_proc))
        .min(sudden_cap);
        let consumed = available > 0;
        let imminent = consumed && has(117385);
        let onslaught = if consumed { f64::from(oh) } else { 0. };
        Ok(Execute {
            damage,
            minimum_cost: Rage::from_points(minimum * cost_factor)?,
            maximum_cost: Rage::from_points(maximum * cost_factor)?,
            rage,
            threshold_pct,
            base_cooldown_ms,
            cooldown_ms: cooldown as Ms,
            resets_cooldown: state.sudden_death_proc || state.imminent_demise_proc,
            sudden_death: state.sudden_death,
            sudden_death_remaining: available.saturating_sub(1) as u8,
            consumes_sudden_death: consumed,
            applies_deep_wounds: has(136451),
            executioners_wrath_ms,
            triggers_imminent_demise: imminent,
            reap_chance_if_ready: if imminent && has(117406) {
                self.raw(117385, 2) / 100.
            } else {
                0.
            },
            bladestorm_reduction_ms: (1000. * onslaught * self.raw(117417, 1)) as Ms,
            overwhelmed_added: (onslaught * self.raw(117417, 2)) as u8,
        })
    }
}
