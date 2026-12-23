//! Automatic Slayer starter in the pinned Fury build. A single target is
//! retained for the whole fight, so it owns one Overwhelmed debuff.
use super::{spell, CombatStats, Ms, Part};
use crate::fury::Fury;
use retail_combat::{
    prd::{Attempts, LinearProc},
    trials::Stream,
};

pub(super) struct Plan {
    strike: Part,
    proc: LinearProc,
    lifetime: Ms,
    execution_bonus: f64,
    reduction: Ms,
    per_stack: u16,
    debuff_duration: Ms,
    debuff_cap: u16,
    debuff_bonus: f64,
}

impl Plan {
    pub fn prepare(
        build: &Fury,
        stats: CombatStats,
        direct: f64,
    ) -> Result<Option<Self>, crate::Error> {
        if build.entry(117411).is_none() {
            return Ok(None);
        }
        let proc = spell(444767).unwrap();
        let execution = spell(445584).unwrap();
        let debuff = spell(445836).unwrap();
        if execution.max_stacks != Some(5) {
            return Err(crate::Error::Entry);
        }
        Ok(Some(Self {
            strike: Part::direct(445579, false, stats, direct),
            proc: LinearProc::new(
                build.raw(117411, 1) / 100.,
                proc.timing.internal_ms.unwrap(),
            )
            .map_err(|_| crate::Error::Entry)?,
            lifetime: super::super::duration(execution.id),
            execution_bonus: execution.effects[0].value / 100.,
            reduction: (1000. * build.raw(117417, 1)) as Ms,
            per_stack: build.raw(117417, 2) as u16,
            debuff_duration: super::super::duration(debuff.id),
            debuff_cap: debuff.max_stacks.unwrap(),
            debuff_bonus: debuff.effects[0].value / 100.,
        }))
    }
}

#[derive(Default)]
pub(super) struct State {
    attempts: Attempts,
    // Activation times, with independent expiration per stack.
    starts: [Option<Ms>; 5],
    debuff: u16,
    until: Ms,
}

impl State {
    fn stacks(&self, plan: &Plan, now: Ms) -> u16 {
        self.starts
            .iter()
            .flatten()
            .filter(|&&start| start <= now && now < start + plan.lifetime)
            .count() as u16
    }
    pub fn target(&self, plan: &Plan, now: Ms) -> f64 {
        if now < self.until {
            1. + plan.debuff_bonus * f64::from(self.debuff)
        } else {
            1.
        }
    }
    pub fn execute_factor(&self, plan: &Plan, now: Ms) -> f64 {
        1. + plan.execution_bonus * f64::from(self.stacks(plan, now))
    }
    pub fn on_sudden_execute(&mut self, plan: &Plan, now: Ms, ready: &mut Ms) {
        let stacks = self.stacks(plan, now);
        if stacks == 0 || plan.per_stack == 0 {
            return;
        }
        *ready = ready.saturating_sub(plan.reduction * u64::from(stacks));
        if now >= self.until {
            self.debuff = 0;
        }
        self.debuff = (self.debuff + plan.per_stack * stacks).min(plan.debuff_cap);
        self.until = now + plan.debuff_duration;
    }
    pub fn attempt(&mut self, plan: &Plan, now: Ms, rng: &mut Stream) -> Option<f64> {
        if !self.attempts.attempt(&plan.proc, now, |x| rng.roll(x)) {
            return None;
        }
        let start = now + rng.delay(30, 5, 0, 100);
        if let Some(slot) = self
            .starts
            .iter_mut()
            .find(|t| t.is_none_or(|t| t + plan.lifetime <= start))
        {
            *slot = Some(start);
        }
        Some(plan.strike.base)
    }
}
