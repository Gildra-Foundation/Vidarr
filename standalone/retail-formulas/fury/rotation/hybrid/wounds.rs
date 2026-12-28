//! A batch carries the exact pending tick and weight across both
//! measurement blocks and the warmup cut. No extra random draw.
use super::super::{
    wounds::storm::{Terms, TickLaw, SECOND},
    Action, Effect, Model, State,
};
use super::{rolling::Rolling, Failure};
use crate::{markov, Ms};

#[derive(Default)]
pub(super) struct Path {
    clock: Rolling,
    opening: f64,
    execute: u64,
    raging_blow: u64,
    rampage: u64,
    ticks: u64,
    weight: f64,
    active: u64,
    elapsed: u64,
    damage: f64,
}

pub(super) const N: usize = 9;
impl Path {
    pub fn start(&mut self) {
        *self = Self {
            clock: self.clock,
            opening: self.clock.remaining_weight(),
            ..Default::default()
        };
    }

    pub fn observe(
        &mut self,
        model: &Model,
        state: State,
        action: Option<Action>,
        delta: Ms,
        effects: &[Effect; 4],
        terms: Option<&Terms>,
    ) -> Result<(), Failure> {
        match action {
            Some(Action::Execute) => self.execute += 1,
            Some(Action::Rampage) => self.rampage += 1,
            Some(Action::RagingBlow) => self.raging_blow += 1,
            _ => (),
        }
        let Some(terms) = terms else {
            return Ok(());
        };
        let interval = Terms::interval(model, action, delta)?;
        self.elapsed += interval.length;
        if !interval.applies && !self.clock.active() {
            return Ok(());
        }
        let mut law = None;
        self.active += self.clock.advance(
            terms.period,
            terms.ticks,
            interval.applies,
            interval.length,
            |t, weight| {
                let reward = law.get_or_insert_with(|| TickLaw::new(model, state, action, effects));
                self.damage += weight * reward.amount(terms, t);
                self.ticks += 1;
                self.weight += weight;
            },
        )?;
        Ok(())
    }

    pub fn totals(self, terms: Option<&Terms>) -> Result<[f64; N], Failure> {
        let carry = self.clock.remaining_weight() - self.opening;
        let granted = terms.map_or(0., |t| t.ticks as f64 * self.execute as f64);
        if (self.weight + carry - granted).abs() > 1e-9 * granted.max(1.) {
            return Err(markov::Error::InvalidLaw.into());
        }
        Ok([
            self.execute as f64,
            self.raging_blow as f64,
            self.rampage as f64,
            self.damage,
            self.ticks as f64,
            self.weight,
            self.active as f64 / SECOND as f64,
            carry,
            self.elapsed as f64 / SECOND as f64,
        ])
    }
}
