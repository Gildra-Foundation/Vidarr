//! An exact stack-time ledger on the sampled decision sequence. Expiry,
//! clipping and the manual cooldown use no additional random draws.
use super::super::{
    storm::{
        berserk::{clock::Mark, Frame},
        Phases,
    },
    Action,
};
use super::{Failure, Storm};
use crate::markov::Error::InvalidLaw;

#[derive(Default)]
pub(super) struct Ledger {
    mark: Mark,
    opening: Mark,
    area: u64,
    active: u64,
    granted: u64,
    rampages: u64,
}

pub(super) const N: usize = 5;

impl Ledger {
    pub fn start(&mut self) {
        *self = Self {
            mark: self.mark,
            opening: self.mark,
            ..Default::default()
        };
    }

    pub fn advance<'a>(
        &mut self,
        model: &'a Storm,
        first: bool,
        reck: bool,
        action: Option<Action>,
        degree: u64,
    ) -> Result<Option<Frame<'a>>, Failure> {
        self.rampages += u64::from(reck && action == Some(Action::Rampage));
        let Some(table) = &model.stacks else {
            return Ok(None);
        };
        let base: &Phases = &model.phases;
        let frame = table.frame(base, self.mark, first, action)?;
        let w = frame.window;
        if !(1..=6).contains(&degree) || (action == Some(Action::Rampage) && degree != 3) {
            return Err(InvalidLaw.into());
        }
        self.mark = w.next(degree);
        if !frame.active() {
            return Ok(None);
        }
        let [area, active] = w.integrals(degree * base.up.strikes.gcd_us);
        self.area += area;
        self.active += active;
        self.granted += u64::from(w.granted);
        Ok(Some(frame))
    }

    pub fn totals(&self, model: &Storm) -> Result<[f64; N], Failure> {
        let mut carry = 0.;
        if let Some(table) = &model.stacks {
            let clock = table.clock;
            let opening = self.opening.pending(clock);
            let closing = self.mark.pending(clock);
            // Boundaries are between decisions. One grant contributes
            // exactly one buff duration, including any pending suffix.
            if self.area + closing != opening + self.granted * clock.duration {
                return Err(InvalidLaw.into());
            }
            carry = (closing as f64 - opening as f64) / 3e6;
        }
        Ok([
            self.area as f64 / 3e6,
            self.active as f64 / 3e6,
            self.granted as f64,
            self.rampages as f64,
            carry,
        ])
    }
}
