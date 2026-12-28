//! Deep Wounds on the single-target lists (M70 sc_warrior.cpp:3797,
//! 4450-4456). Only the Execute main hand applies it. The background
//! periodic effect cannot trigger another change to the base law.
use super::{Action, Failure, Model, State, TERMS};
use crate::markov::{
    self,
    rates::Balance,
    rolling::{self, Interval, Rates},
};

pub(super) mod storm;

const PHASE_BINS: usize = 12;
impl Model {
    pub(super) fn stationary(&self) -> Result<(Balance<State, TERMS>, Rates), Failure> {
        let Some(bleed) = self.wounds.filter(|_| self.execute.is_some()) else {
            return Ok((
                markov::rates::balance_hashed(State::default(), |s| self.row(s, None))?,
                Rates::default(),
            ));
        };
        let mut intervals = Vec::new();
        let mut enrage = Vec::new();
        let mut actions = Vec::new();
        let base = markov::rates::balance_hashed(State::default(), |s| {
            let row = self.row(s, None)?;
            let seconds = row.first().ok_or(markov::Error::InvalidLaw)?.seconds;
            let length = (seconds * 1e6).round() as u64;
            if row.iter().any(|e| e.seconds != seconds)
                || (length as f64 - seconds * 1e6).abs() > 1e-7
            {
                return Err(Failure::from(markov::Error::InvalidLaw));
            }
            let action = self.choose(s)?;
            actions.push(action);
            intervals.push(Interval {
                length,
                applies: action == Some(Action::Execute),
            });
            // Enrage can be extended by a critical Bloodthirst. Average the
            // tick amount conditional on this physical source, before the
            // successor probabilities are merged into their common edges.
            enrage.push(
                self.effects(s, action, None)?
                    .map(|e| (e.probability, e.enrage)),
            );
            Ok(row)
        })?;
        let rates = rolling::measure(
            &base,
            &intervals,
            bleed.period_us,
            bleed.duration_us / bleed.period_us,
            PHASE_BINS,
            |i, offset| {
                enrage[i]
                    .iter()
                    .map(|&(p, end)| p * bleed.damage[usize::from(end > offset)])
                    .sum::<f64>()
                    * self.periodic_factor(base.states[i], actions[i], offset)
            },
        )?;
        Ok((base, rates))
    }
}
