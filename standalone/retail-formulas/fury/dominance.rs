//! Single-target Slayer's Strike, Live 18428cd. The player shares a single
//! PRD counter across eligible impacts (sc_warrior.cpp:1649–1702). Only
//! opportunities outside the internal cooldown advance this counter.
use super::{equipped::Precombat, priority::Action, raw, Fury};
use crate::{critical::CriticalDamage, spell, Error, Ms, Op, Stats, Value};

const STRIKE: u32 = 445579;

#[derive(Clone, Copy, Debug, Default)]
pub struct DominanceState {
    /// At the triggering impact. Bloodthirst resolves this before its
    /// Enrage roll or refresh (sc_warrior.cpp:2676–2736, action.cpp:4439).
    /// Rampage always grants Enrage before its fourth strike.
    pub enraged: bool,
    pub recklessness: bool,
    pub avatar: bool,
    pub overwhelmed: u8,
}

#[derive(Clone, Copy, Debug)]
pub struct Dominance {
    /// Mean physical damage per proc including crit, before armor.
    pub damage: f64,
    pub icd_ms: Ms,
    pub rampage_delay_ms: Ms,
    /// Hazard on the first accepted attempt after a proc.
    pub constant: f64,
    cap: u8,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct DominanceOutcome {
    pub probability: f64,
    pub failures: u8,
    /// Remaining lockout at the next decision.
    pub icd_ms: Ms,
    /// One Strike and one subsequent Executioner trigger on success.
    pub proc: bool,
}

// sim/proc_rng.hpp:170–234. Solve E[N] = sum P(N > i) = 1 / p
// for the linear hazard h(i) = min(i*C, 1). The finite support must fit
// the counter. This is a scalar root search and never samples an attempt.
fn constant(p: f64) -> Result<(f64, u8), Error> {
    if !(0. < p && p <= 1.) {
        return Err(Error::Entry);
    }
    let mut c = (1.25 * p * p).min(1.);
    for _ in 0..20 {
        let (mut survival, mut derivative) = (1., 0.);
        let (mut mean, mut slope) = (0., 0.);
        let cap = c.recip().ceil();
        if !(1. ..=f64::from(u8::MAX)).contains(&cap) {
            return Err(Error::Entry);
        }
        for i in 1..=cap as u8 {
            mean += survival;
            slope += derivative;
            let n = f64::from(i);
            derivative = derivative * (1. - c * n) - n * survival;
            survival *= 1. - c * n;
        }
        let error = mean - p.recip();
        if error.abs() < 1e-12 {
            return Ok((c, cap as u8));
        }
        c -= error / slope;
    }
    Err(Error::Entry)
}

impl Dominance {
    /// 32 failure counts plus one lockout after a successful fourth
    /// Rampage hit. Fixed GCD, so that lockout has just one possible
    /// duration. Reject a changed DBC law rather than truncating it.
    pub(super) fn kernel(
        &self,
        action: Action,
        gcd_ms: Ms,
    ) -> Result<crate::markov::conditional::Kernel<33>, Error> {
        const LOCK: usize = 32;
        if usize::from(self.cap) != LOCK || gcd_ms < self.rampage_delay_ms || gcd_ms < self.icd_ms {
            return Err(Error::Stats);
        }
        let lock = self.icd_ms.saturating_sub(gcd_ms - self.rampage_delay_ms);
        let mut kernel = crate::markov::conditional::Kernel {
            chance: [0.; 33],
            miss: [0; 33],
            reset: 0,
        };
        for k in 0..=LOCK {
            let (failures, remaining) = if k == LOCK { (0, lock) } else { (k as u8, 0) };
            let [miss, hit] = self.outcomes(failures, remaining, action, gcd_ms)?;
            if miss.icd_ms != 0 || (hit.icd_ms != 0 && hit.icd_ms != lock) {
                return Err(Error::Stats);
            }
            kernel.chance[k] = hit.probability;
            kernel.miss[k] = miss.failures;
            kernel.reset = if hit.icd_ms > 0 { LOCK as u8 } else { 0 };
        }
        Ok(kernel)
    }

    /// Distribution (n, P[N=n]) from a fresh counter, including the
    /// successful attempt. Intervening blocked impacts are not attempts.
    pub fn attempt_distribution(&self) -> impl Iterator<Item = (u8, f64)> + '_ {
        (1..=self.cap).scan(1., |survival, n| {
            let hazard = (f64::from(n) * self.constant).min(1.);
            let mass = *survival * hazard;
            *survival *= 1. - hazard;
            Some((n, mass))
        })
    }

    /// Probability of a first success among consecutive eligible impacts.
    /// E.g. both hands of one Raging Blow have probability 1-(1-h1)(1-h2).
    pub fn chance(&self, failures: u8, attempts: u8) -> f64 {
        1. - (1..=attempts)
            .map(|i| (1. - self.constant * (f64::from(failures) + f64::from(i))).max(0.))
            .product::<f64>()
    }

    /// Successful single-target attacks only. The first success blocks the
    /// second hand. A blocked group contributes zero attempts. A Rampage
    /// whose last impact crosses the decision boundary needs another state.
    /// Bladestorm may introduce extra Bloodthirsts and is outside this law.
    pub fn outcomes(
        &self,
        failures: u8,
        icd_ms: Ms,
        action: Action,
        gcd_ms: Ms,
    ) -> Result<[DominanceOutcome; 2], Error> {
        // sc_warrior.cpp:2583, 2616, 4437, 4924, 5000–1, 5091, 5723, 5799.
        // Bloodbath lacks the flag set by Bloodthirst. Execute only has
        // it on the main hand. Rampage only has it on attack #4.
        let (opportunities, delay) = match action {
            Action::Bloodthirst | Action::Execute => (1, 0),
            Action::RagingBlow | Action::CrushingBlow => (2, 0),
            Action::Rampage => (1, self.rampage_delay_ms),
            Action::Bladestorm => return Err(Error::Entry),
            Action::Whirlwind
            | Action::Bloodbath
            | Action::Avatar
            | Action::Recklessness
            | Action::OdynsFury
            | Action::StormBolt
            | Action::ThunderBlast
            | Action::ThunderClap => (0, 0),
        };
        if failures >= self.cap || icd_ms > self.icd_ms || gcd_ms < delay {
            return Err(Error::Stats);
        }
        // cooldown.cpp:419. Ready at equality. Even when the current
        // decision starts locked, the fourth Rampage hit can qualify.
        let attempts = if icd_ms <= delay { opportunities } else { 0 };
        let p = self.chance(failures, attempts);
        Ok([
            DominanceOutcome {
                probability: 1. - p,
                failures: if p == 1. { 0 } else { failures + attempts },
                icd_ms: icd_ms.saturating_sub(gcd_ms),
                proc: false,
            },
            DominanceOutcome {
                probability: p,
                failures: 0,
                icd_ms: self.icd_ms.saturating_sub(gcd_ms - delay),
                proc: true,
            },
        ])
    }
}

impl Fury {
    /// Conditional on the buffs at impact. Executioner is granted *after*
    /// this reward (sc_warrior.cpp:2423–2440); its effects target Execute.
    /// The caller owns Execute, Sudden Death and Imminent Demise state.
    pub fn dominance(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: DominanceState,
    ) -> Result<Dominance, Error> {
        let talent = self.entry(117411).ok_or(Error::Entry)?;
        if (state.recklessness && self.entry(112281).is_none())
            || (state.avatar && self.entry(112285).is_none())
        {
            return Err(Error::Entry);
        }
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
        let icd_ms = spell(talent.talent().spell)
            .and_then(|s| s.timing.internal_ms)
            .filter(|&t| t > 0)
            .ok_or(Error::Entry)?;
        let rampage_delay_ms = spell(184367)
            .and_then(|s| {
                s.effects()
                    .find(|e| e.effect.index == 5 && e.effect.trigger == 201363)
            })
            .map(|e| Ms::from(e.effect.delay_ms))
            .ok_or(Error::Entry)?;
        let (constant, cap) = constant(self.raw(117411, 1) / 100.)?;

        // No weapon override on slayers_strike_t. Use the default main
        // hand AP with truncation before the power factor (player.cpp:5041).
        let power = self.power_factor();
        let base = if self.entry(134033).is_some() {
            stats.strength
        } else {
            stats.attack_power
        };
        let effective_ap = (base * power + (weapon_dps[0] * 6.).trunc() * power).round();
        if !effective_ap.is_finite() {
            return Err(Error::Overflow);
        }
        let hit = spell(STRIKE).ok_or(Error::Entry)?;
        let Value::Number(Op::Damage, amount) =
            hit.effects().next().ok_or(Error::Entry)?.evaluate(Stats {
                effective_ap,
                ..Stats::default()
            })?
        else {
            return Err(Error::Entry);
        };
        let targeted = |id, index| {
            spell(id)
                .and_then(|s| {
                    s.effects()
                        .find(|e| e.effect.index == index && e.effect.targets.contains(&STRIKE))
                })
                .ok_or(Error::Entry)
        };
        let mut factor = targeted(137050, 1)?
            .amount_factor(hit, false)
            .ok_or(Error::Entry)?
            * (1. + stats.damage_versatility);
        if weapon_dps[1] > 0. {
            if let Some(t) = self.entry(112240) {
                factor *= t
                    .effects()
                    .find_map(|e| e.amount_factor(hit, false))
                    .ok_or(Error::Entry)?;
            }
        }
        if state.enraged {
            let extra = if self.entry(119112).is_some() {
                raw(184362, 5)
            } else {
                0.
            };
            let Value::Number(Op::Mastery, bonus) = targeted(76856, 1)?.evaluate(Stats {
                mastery_points: stats.mastery_points + extra,
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            factor *= 1. + bonus;
        }
        if state.avatar {
            factor *= targeted(107574, 1)?
                .amount_factor(hit, false)
                .ok_or(Error::Entry)?;
        }
        if state.overwhelmed > 0 {
            if u16::from(state.overwhelmed)
                > spell(445836)
                    .and_then(|s| s.max_stacks)
                    .ok_or(Error::Entry)?
            {
                return Err(Error::Stats);
            }
            factor *= 1. + f64::from(state.overwhelmed) * targeted(445836, 1)?.raw() / 100.;
        }
        let mut crit = stats.crit;
        if state.recklessness {
            crit += targeted(1719, 4)?
                .critical_chance_delta(STRIKE)
                .ok_or(Error::Entry)?;
        }
        let damage = amount * factor * critical.expected(crit.min(1.));
        if !damage.is_finite() {
            return Err(Error::Overflow);
        }
        Ok(Dominance {
            damage,
            icd_ms,
            rampage_delay_ms,
            constant,
            cap,
        })
    }
}
