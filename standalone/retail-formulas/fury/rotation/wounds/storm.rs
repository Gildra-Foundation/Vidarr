//! Background Avatar and Execute wounds. Only the trigger reaches back
//! into the APL. The remaining rolling weight is a conditional reward.
use super::super::{storm, Action, Effect, Failure, Model, State, TERMS};
use crate::{
    markov::{
        self,
        rolling::{self, Interval},
    },
    Error, Ms,
};

/// The aura reserve advances on the same clock, including short idle waits.
pub(in crate::fury::rotation) const SECOND: u64 = 3_000_000;
pub(in crate::fury::rotation) struct Terms {
    pub period: u64,
    pub ticks: u64,
    // Damage per unit weight by Avatar and Enrage at tick time.
    damage: [[f64; 2]; 2],
}

#[derive(Clone, Copy, Default)]
struct Branch {
    p: f64,
    enrage: u64,
    starts: f64,
}

pub(in crate::fury::rotation) struct TickLaw {
    outcomes: [Branch; 4],
    avatar: u64,
    borne: (u64, f64),
}

impl TickLaw {
    pub fn new(model: &Model, state: State, action: Option<Action>, effects: &[Effect; 4]) -> Self {
        let q = model.lightning[usize::from(state.enrage > 0)].avatar_chance;
        let refresh = matches!(action, Some(Action::Bloodthirst | Action::Bloodbath));
        let (end, bonus) = model
            .blood
            .periodic(state.blood, refresh, |ms| model.elapsed(ms));
        // A newly triggered four-second buff spans the whole parent GCD.
        // Marginalize Power and the other successors only for this tick.
        // The next state still comes from the original joint law.
        let outcomes = effects.map(|e| Branch {
            p: e.probability,
            enrage: 3 * e.enrage,
            starts: match e.bolts {
                0 => 0.,
                1 => q,
                2 => q * (2. - q),
                _ => unreachable!("no third bolt"),
            },
        });
        Self {
            outcomes,
            avatar: u64::from(state.storm.0),
            borne: (3 * end, bonus),
        }
    }

    pub fn amount(&self, terms: &Terms, offset: u64) -> f64 {
        let up = self.avatar > offset;
        let mean = self
            .outcomes
            .iter()
            .filter(|b| b.p > 0.)
            .map(|b| {
                let enraged = usize::from(b.enrage > offset);
                let low = terms.damage[0][enraged];
                let high = terms.damage[1][enraged];
                b.p * if up {
                    high
                } else {
                    low + b.starts * (high - low)
                }
            })
            .sum::<f64>();
        mean * if self.borne.0 > offset {
            1. + self.borne.1
        } else {
            1.
        }
    }
}

impl Terms {
    pub fn new(down: &Model, up: &Model) -> Result<Option<Self>, Failure> {
        let (a, b) = match (down.wounds, up.wounds) {
            (None, None) => return Ok(None),
            (Some(a), Some(b)) => (a, b),
            _ => return Err(Error::Entry.into()),
        };
        if a.period_us != b.period_us
            || a.duration_us != b.duration_us
            || down.clap.is_some()
            || up.clap.is_some()
            || down.recklessness
            || up.recklessness
            || down.execute.is_some() != up.execute.is_some()
        {
            return Err(Error::Entry.into());
        }
        // No Execute in this health phase and no Sudden Death.
        if down.execute.is_none() {
            return Ok(None);
        }
        Ok(Some(Self {
            period: a.period_us.checked_mul(3).ok_or(Error::Overflow)?,
            ticks: a.duration_us / a.period_us,
            damage: [a.damage, b.damage],
        }))
    }

    pub fn interval(model: &Model, action: Option<Action>, delta: Ms) -> Result<Interval, Failure> {
        let gcd = model.strikes.gcd_ms;
        if 3 * delta % gcd != 0 {
            return Err(Error::Stats.into());
        }
        Ok(Interval {
            length: (3 * delta / gcd) * model.strikes.gcd_us,
            applies: action == Some(Action::Execute),
        })
    }

    pub fn stationary(
        &self,
        phases: &storm::Phases,
    ) -> Result<(markov::rates::Rates<TERMS>, rolling::Rates), Failure> {
        let mut intervals = Vec::new();
        let mut laws = Vec::new();
        let base = markov::rates::balance_hashed(State::default(), |s| {
            let (model, expiry, window) = phases.at(s);
            model.row_observed(s, None, expiry, Some(window), |action, delta, effects| {
                intervals.push(Self::interval(model, action, delta)?);
                laws.push(TickLaw::new(model, s, action, effects));
                Ok(())
            })
        })?;
        // At zero haste every step ends on a half-second boundary.
        // Both phases are represented exactly by the two-bin grid.
        let bins = if self.period % 2 == 0
            && intervals.iter().all(|i| i.length % (self.period / 2) == 0)
        {
            2
        } else {
            super::PHASE_BINS
        };
        let rates = rolling::measure_at(
            &base,
            &intervals,
            self.period,
            self.ticks,
            bins,
            SECOND,
            |i, offset| laws[i].amount(self, offset),
        )?;
        Ok((base.rates, rates))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_deadlines_and_joint_bolt_outcomes_set_the_periodic_reward() {
        let terms = Terms {
            period: SECOND,
            ticks: 6,
            damage: [[10., 20.], [12., 24.]],
        };
        let mut law = TickLaw {
            avatar: SECOND,
            borne: (SECOND + 1, 0.2),
            outcomes: [
                Branch {
                    p: 0.25,
                    enrage: SECOND + 1,
                    starts: 0.,
                },
                Branch {
                    p: 0.75,
                    enrage: SECOND,
                    starts: 0.,
                },
                Branch::default(),
                Branch::default(),
            ],
        };
        assert_eq!(law.amount(&terms, SECOND - 1), 24. * 1.2);
        assert_eq!(law.amount(&terms, SECOND), 12.5 * 1.2);
        assert_eq!(law.amount(&terms, SECOND + 1), 10.);
        law.avatar = 0;
        law.borne = (0, 0.);
        law.outcomes[0].starts = 0.1;
        // Only the first outcome is both enraged and eligible to proc.
        assert!((law.amount(&terms, SECOND) - 12.6).abs() < 1e-12);
    }
}
