//! Fury Sudden Death in Live 18428cd, without Imminent Demise or set bonuses.
//! A row is conditional on the actual foreground action at a decision.
//! Failed and blocked attempts differ even when neither grants a stack.
use super::{equipped::Precombat, priority::Action, Fury};
use crate::{spell, Error, Lifetime, Ms};

// sim/proc_rng.hpp:88–89. Only a capped gap contributes to the BLP sum.
const GAP: u16 = 3_500;
const BLP: u32 = 1_000_000;

/// State immediately before the action. Default is the reset at time zero
/// (sim/proc_rng.cpp:94–106), so the first action at exactly zero is blocked.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct SuddenDeathState {
    pub stacks: u8,
    /// One shared lifetime, even at two stacks.
    pub remaining_ms: u16,
    pub icd_ms: u16,
    /// Time since the last accepted attempt, saturated at 3.5 s.
    pub since_attempt_ms: u16,
    /// Accumulated capped gaps through the last failure, saturated at 1000 s.
    pub blp_ms: u32,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct SuddenDeathOutcome {
    pub probability: f64,
    pub attempt: bool,
    /// A success resets Execute's cooldown, even at the stack cap.
    pub proc: bool,
    /// Execute spends a stack after its own potential proc.
    pub consumed: bool,
    pub next: SuddenDeathState,
}

#[derive(Clone, Copy, Debug)]
pub struct SuddenDeath {
    pub rppm: f64,
    pub icd_ms: u16,
    pub duration_ms: u16,
    pub max_stacks: u8,
}

impl Fury {
    /// In the current unbuffed Fury model attack haste is at least as
    /// fast as spell haste. Use the two-factor form for other conditions.
    pub fn sudden_death(&self, stats: &Precombat) -> Result<SuddenDeath, Error> {
        self.sudden_death_with_haste(stats.attack_haste, stats.attack_haste)
    }

    /// Both haste inputs are time multipliers. Keep the same state if haste
    /// changes. Only the coefficient at the current attempt enters the law.
    pub fn sudden_death_with_haste(
        &self,
        attack_haste: f64,
        spell_haste: f64,
    ) -> Result<SuddenDeath, Error> {
        if self.entry(117385).is_some() {
            // sc_warrior.cpp:2427–2434 has another source of free stacks.
            return Err(Error::Entry);
        }
        let talent = self.entry(112301).ok_or(Error::Entry)?;
        let passive = spell(talent.talent().spell).ok_or(Error::Entry)?;
        let rate = passive.real_ppm.ok_or(Error::Entry)?;
        if !rate.haste || rate.modifiers != "/w Warrior Fury Set 4pc (id=393709): 4.25" {
            return Err(Error::Entry);
        }
        // sim/proc_rng.cpp:39–65 and player/player_stat_cache.cpp:277–288.
        // The extra set modifier is absent without its aura.
        let rppm = rate.base / attack_haste.min(spell_haste);
        if [attack_haste, spell_haste, rppm]
            .iter()
            .any(|&v| !v.is_finite() || v <= 0.)
        {
            return Err(Error::Stats);
        }
        let aura = spell(52437).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(duration)) = aura.timing.duration else {
            return Err(Error::Entry);
        };
        let icd = passive.timing.internal_ms.ok_or(Error::Entry)?;
        let cap = aura.max_stacks.ok_or(Error::Entry)?;
        if icd == 0 || duration == 0 || cap == 0 || aura.proc_percent.unwrap_or(0) < 100 {
            return Err(Error::Entry);
        }
        Ok(SuddenDeath {
            rppm,
            icd_ms: icd.try_into().map_err(|_| Error::Entry)?,
            duration_ms: duration.try_into().map_err(|_| Error::Entry)?,
            max_stacks: cap.try_into().map_err(|_| Error::Entry)?,
        })
    }
}

impl SuddenDeath {
    // sc_warrior.cpp:1666,1706–1718. One check per foreground special
    // attack. Avatar and Recklessness derive from warrior_spell_t. Extra
    // hits, auto attacks and background actions never enter this list.
    fn eligible(action: Option<Action>) -> bool {
        match action {
            None | Some(Action::Avatar | Action::Recklessness) => false,
            Some(
                Action::Bladestorm
                | Action::Bloodbath
                | Action::Bloodthirst
                | Action::CrushingBlow
                | Action::Execute
                | Action::OdynsFury
                | Action::RagingBlow
                | Action::Rampage
                | Action::StormBolt
                | Action::ThunderBlast
                | Action::ThunderClap
                | Action::Whirlwind,
            ) => true,
        }
    }

    /// Conditional [no proc, proc] row. The caller chooses a legal action
    /// with the incoming stacks and supplies the time to the next decision.
    /// None denotes waiting. A zero interval permits same-time decisions.
    pub fn outcomes(
        &self,
        state: SuddenDeathState,
        action: Option<Action>,
        elapsed_ms: Ms,
    ) -> Result<[SuddenDeathOutcome; 2], Error> {
        if state.stacks > self.max_stacks
            || (state.stacks == 0) != (state.remaining_ms == 0)
            || state.remaining_ms > self.duration_ms
            || state.icd_ms > self.icd_ms
            || state.since_attempt_ms > GAP
            || state.blp_ms > BLP
        {
            return Err(Error::Stats);
        }
        // sim/proc_rng.cpp:48–76,100–119. The current gap is included
        // before evaluating protection. Blocked actions leave both clocks
        // based on the previous accepted attempt.
        let attempt = Self::eligible(action) && state.icd_ms == 0 && state.since_attempt_ms != 0;
        let gap = if attempt { state.since_attempt_ms } else { 0 };
        let blp = (state.blp_ms + u32::from(gap)).min(BLP);
        let per_ms = self.rppm / 60_000.;
        let protection = 1. + 3. * (f64::from(blp) * per_ms - 1.5).max(0.);
        let p = (f64::from(gap) * per_ms * protection).min(1.);
        let dt = u16::try_from(elapsed_ms).unwrap_or(u16::MAX);
        let since_attempt_ms = (state.since_attempt_ms - gap).saturating_add(dt).min(GAP);
        let outcome = |proc: bool, probability| {
            // Aura 52437 lacks flags 436, 489 and 490. Full shared refresh
            // even at cap (buff.cpp:1635–1651,2229–2265,2540–2550).
            let (mut stacks, lifetime, icd) = if proc {
                (
                    state.stacks.saturating_add(1).min(self.max_stacks),
                    self.duration_ms,
                    self.icd_ms,
                )
            } else {
                (state.stacks, state.remaining_ms, state.icd_ms)
            };
            // sc_warrior.cpp:4534–4548. The proc follows the cast cost
            // and cooldown, then Execute decrements the resulting aura.
            let consumed = action == Some(Action::Execute) && stacks > 0;
            stacks -= u8::from(consumed);
            let remaining_ms = if stacks == 0 {
                0
            } else {
                lifetime.saturating_sub(dt)
            };
            SuddenDeathOutcome {
                probability,
                attempt,
                proc,
                consumed,
                next: SuddenDeathState {
                    stacks: if remaining_ms == 0 { 0 } else { stacks },
                    remaining_ms,
                    icd_ms: icd.saturating_sub(dt),
                    since_attempt_ms,
                    blp_ms: if proc { 0 } else { blp },
                },
            }
        };
        Ok([outcome(false, 1. - p), outcome(p > 0., p)])
    }
}

/// Balance-system coordinates in unhasted milliseconds. Both ages are
/// capped. The long tail starts after the buff has expired, even if an
/// Execute has already consumed it. No proc rate is imported.
#[derive(Hash, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug, Default)]
pub(super) struct Age {
    pub stacks: u8,
    age: u16,
    gap: u16,
}

#[derive(Clone, Copy, Default)]
pub(super) struct Branch {
    pub probability: f64,
    pub next: Age,
    pub attempt: bool,
    pub proc: bool,
    pub consumed: bool,
    pub active_seconds: f64,
}

/// Preserve the exact refractory period and short-gap probabilities. Beyond
/// the aura lifetime replace the survival tail by a geometric distribution
/// with the same conditional mean for regular GCD opportunities. This
/// preserves the renewal rate under that schedule, not serial correlation
/// at arbitrarily long lags. With idle intervals scale the projected hazard
/// by the actual eligible gap. This is an approximation for irregular APLs.
#[derive(Clone, Copy)]
pub(super) struct Renewal {
    law: SuddenDeath,
    us_per_unit: f64,
    age_cap: u16,
    gap_cap: u16,
    tail_per_ms: f64,
}

impl SuddenDeath {
    pub(super) fn renewal(self, gcd: Ms, micros: u64) -> Result<Renewal, Error> {
        let dt = micros as f64 / 1000.;
        let unit = micros as f64 / gcd as f64;
        let rate = self.rppm / 60_000.;
        let lifetime = f64::from(self.duration_ms);
        let gap = f64::from(GAP);
        let first = (f64::from(self.icd_ms) / dt).ceil();
        let cutoff = (lifetime / dt).ceil();
        // In the supported haste range, BLP is inactive throughout
        // the aura. The first accepted attempt spans the whole lockout.
        if gcd == 0
            || micros == 0
            || dt > gap
            || first >= cutoff
            || lifetime * rate > 1.5
            || !(rate > 0. && rate.is_finite())
            || lifetime * 1000. / unit > f64::from(u16::MAX)
        {
            return Err(Error::Stats);
        }
        let start = (first * dt).min(gap) + (cutoff - first) * dt;
        let mut survival = 1.;
        let mut mean = 0.;
        // The capped BLP law has finite support at normal Fury haste.
        // Sum the constant-hazard remainder analytically if the cap binds.
        let limit = (f64::from(BLP) / dt).ceil() as u32;
        for i in 0..=limit {
            let elapsed = (start + f64::from(i) * dt).min(f64::from(BLP));
            let p = (dt * rate * (1. + 3. * (elapsed * rate - 1.5).max(0.))).min(1.);
            if elapsed >= f64::from(BLP) || p == 1. {
                mean += survival / p;
                break;
            }
            mean += survival;
            survival *= 1. - p;
        }
        Ok(Renewal {
            law: self,
            us_per_unit: unit,
            age_cap: (lifetime * 1000. / unit).ceil() as u16,
            gap_cap: (gap * 1000. / unit).ceil() as u16,
            tail_per_ms: 1. / (dt * mean),
        })
    }
}

impl Renewal {
    pub(super) fn row(
        self,
        s: Age,
        action: Option<Action>,
        delta: Ms,
    ) -> Result<[Branch; 2], Error> {
        let dt = u16::try_from(delta).map_err(|_| Error::Stats)?;
        let age_ms = f64::from(s.age) * self.us_per_unit / 1000.;
        let gap_ms = (f64::from(s.gap) * self.us_per_unit / 1000.).min(f64::from(GAP));
        let attempt =
            SuddenDeath::eligible(action) && age_ms >= f64::from(self.law.icd_ms) && gap_ms > 0.;
        let hazard = if s.age >= self.age_cap {
            self.tail_per_ms
        } else {
            self.law.rppm / 60_000.
        };
        let chance = if attempt {
            (gap_ms * hazard).min(1.)
        } else {
            0.
        };
        let term = |proc: bool, probability: f64| {
            let mut stacks = (s.stacks + u8::from(proc)).min(self.law.max_stacks);
            let consumed = action == Some(Action::Execute) && stacks != 0;
            stacks -= u8::from(consumed);
            let age = (if proc { 0 } else { s.age })
                .saturating_add(dt)
                .min(self.age_cap);
            let gap = (if attempt { 0 } else { s.gap })
                .saturating_add(dt)
                .min(self.gap_cap);
            let remaining = f64::from(self.law.duration_ms) - if proc { 0. } else { age_ms };
            let active_seconds = if stacks > 0 {
                (remaining.max(0.) * 0.001).min(f64::from(dt) * self.us_per_unit / 1e6)
            } else {
                0.
            };
            Branch {
                probability,
                proc,
                attempt,
                consumed,
                active_seconds,
                next: Age {
                    stacks: if age >= self.age_cap { 0 } else { stacks },
                    age,
                    gap,
                },
            }
        };
        Ok([term(false, 1. - chance), term(true, chance)])
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::markov::{self, Outcome};
    #[test]
    fn condensed_tail_preserves_regular_attempt_rate_and_non_consumed_uptime() {
        let f = Fury::new(&[(112301, 1)]).unwrap();
        for dt in [1500, 1250, 1200, 1000, 900] {
            let haste = dt as f64 / 1500.;
            let law = f.sudden_death_with_haste(haste, haste).unwrap();
            let compact = law.renewal(1500, dt * 1000).unwrap();
            let action = Some(Action::Whirlwind);
            let seconds = dt as f64 / 1000.;
            let exact = markov::stationary(SuddenDeathState::default(), |s| {
                law.outcomes(s, action, dt)
                    .unwrap()
                    .into_iter()
                    .map(|o| {
                        let active = if o.proc {
                            seconds
                        } else {
                            seconds.min(f64::from(s.remaining_ms) * 0.001)
                        };
                        Outcome {
                            next: o.next,
                            probability: o.probability,
                            seconds,
                            rewards: [o.proc as u8 as f64, o.attempt as u8 as f64, active],
                        }
                    })
                    .collect()
            })
            .unwrap();
            let reduced = markov::stationary(Age::default(), |s| {
                compact
                    .row(s, action, 1500)
                    .unwrap()
                    .into_iter()
                    .map(|o| Outcome {
                        next: o.next,
                        probability: o.probability,
                        seconds,
                        rewards: [
                            o.proc as u8 as f64,
                            o.attempt as u8 as f64,
                            o.active_seconds,
                        ],
                    })
                    .collect()
            })
            .unwrap();
            for (a, b) in exact.rates.into_iter().zip(reduced.rates) {
                assert!((a - b).abs() < 1e-10, "{a} {b} {dt}");
            }
            assert!(reduced.probabilities.len() < exact.probabilities.len());
        }
    }
}
