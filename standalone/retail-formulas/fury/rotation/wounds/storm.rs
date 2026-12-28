//! Bloodbath and Deep Wounds share the conditional damage law at each
//! tick. Their separate clocks do not feed back into the APL.
use super::super::super::bloodbath::Bleed;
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
    pub wounds: Option<Source>,
    pub bloodbath: Option<Source>,
}

pub(in crate::fury::rotation) struct Source {
    pub period: u64,
    pub ticks: u64,
    // Damage per unit weight by Recklessness, Avatar and Enrage at tick time.
    damage: [[[f64; 2]; 2]; 2],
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
        let (end, bonus) = model.blood.periodic_thirds(
            state.blood,
            refresh,
            model.strikes.gcd_us,
            model.strikes.gcd_ms,
        );
        // A newly triggered four-second buff spans the whole parent GCD.
        // Marginalize Power and the other successors only for this tick.
        // The next state still comes from the original joint law.
        let outcomes = effects.map(|e| Branch {
            p: e.probability,
            enrage: e.enrage_thirds(),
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
            borne: (end, bonus),
        }
    }

    pub fn amount(&self, terms: &Source, offset: u64, reck_left: u64) -> f64 {
        let damage = &terms.damage[usize::from(reck_left > offset)];
        let up = self.avatar > offset;
        let mean = self
            .outcomes
            .iter()
            .filter(|b| b.p > 0.)
            .map(|b| {
                let enraged = usize::from(b.enrage > offset);
                let low = damage[0][enraged];
                let high = damage[1][enraged];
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

impl Source {
    pub(in crate::fury::rotation) fn new(
        rows: [Option<Bleed>; 4],
    ) -> Result<Option<Self>, Failure> {
        let [Some(a), Some(b), Some(c), Some(d)] = rows else {
            return if rows.iter().all(Option::is_none) {
                Ok(None)
            } else {
                Err(Error::Entry.into())
            };
        };
        if a.period_us == 0
            || a.duration_us == 0
            || a.duration_us % a.period_us != 0
            || [b, c, d]
                .iter()
                .any(|r| r.period_us != a.period_us || r.duration_us != a.duration_us)
        {
            return Err(Error::Entry.into());
        }
        Ok(Some(Self {
            period: a.period_us.checked_mul(3).ok_or(Error::Overflow)?,
            ticks: a.duration_us / a.period_us,
            damage: [[a.damage, b.damage], [c.damage, d.damage]],
        }))
    }
}

impl Terms {
    pub fn new(down: &Model, up: &Model) -> Result<Option<Self>, Failure> {
        if down.wounds.is_none() && up.wounds.is_none() {
            return Ok(None);
        }
        if down.recklessness || up.recklessness {
            return Err(Error::Entry.into());
        }
        // Recklessness never starts on the stationary path.
        Self::collect([down, up, down, up])
    }

    pub fn timed(
        down: &Model,
        up: &Model,
        reck_down: &Model,
        reck_up: &Model,
    ) -> Result<Option<Self>, Failure> {
        let models = [down, up, reck_down, reck_up];
        if models.iter().enumerate().any(|(i, m)| {
            m.recklessness != (i >= 2)
                || m.avatar != (i % 2 == 1)
                || m.replaced != (m.bleed.is_some() && m.recklessness)
        }) {
            return Err(Error::Entry.into());
        }
        Self::collect(models)
    }

    pub(in crate::fury::rotation) fn collect(models: [&Model; 4]) -> Result<Option<Self>, Failure> {
        let execute = models[0].execute.is_some();
        if models
            .iter()
            .any(|m| (!m.variable && m.clap.is_some()) || m.execute.is_some() != execute)
        {
            return Err(Error::Entry.into());
        }
        // Without Execute or Sudden Death in this phase there is no
        // rolling source, but Bloodbath can still be active.
        let wounds = Source::new(models.map(|m| m.wounds))?.filter(|_| execute);
        let bloodbath = Source::new(models.map(|m| m.bleed))?;
        Ok((wounds.is_some() || bloodbath.is_some()).then_some(Self { wounds, bloodbath }))
    }

    /// Bloodbath adds a full duration without restarting the current tick.
    /// The remaining time to the last tick determines phase and count.
    /// All times, including the two aura boundaries, are in thirds of a μs.
    pub(in crate::fury::rotation) fn bath_reward(
        &self,
        law: &TickLaw,
        reck_left: u64,
        length: u64,
        applied: bool,
        left: u64,
        stacks: Option<storm::berserk::Frame<'_>>,
    ) -> Result<(u64, [f64; 2]), Failure> {
        self.bath_reward_with_overwhelmed(law, reck_left, length, applied, left, stacks, |_| 1.)
    }

    /// Bloodbath 113344 is in the Overwhelmed mask alongside Deep Wounds.
    /// The multiplier is evaluated at the tick, even across a refresh.
    pub(in crate::fury::rotation) fn bath_reward_with_overwhelmed(
        &self,
        law: &TickLaw,
        reck_left: u64,
        length: u64,
        applied: bool,
        left: u64,
        stacks: Option<storm::berserk::Frame<'_>>,
        overwhelmed: impl Fn(u64) -> f64,
    ) -> Result<(u64, [f64; 2]), Failure> {
        if !applied && left == 0 {
            return Ok((0, [0.; 2]));
        }
        let source = self.bloodbath.as_ref().ok_or(Error::Entry)?;
        let left = if applied {
            let duration = source
                .period
                .checked_mul(source.ticks)
                .ok_or(Error::Overflow)?;
            left.checked_add(duration).ok_or(Error::Overflow)?
        } else {
            left
        };
        let remaining = left.saturating_sub(length);
        let before = left.div_ceil(source.period);
        let paid = before - remaining.div_ceil(source.period);
        let damage = (0..paid)
            .map(|i| {
                let offset = left - (before - 1 - i) * source.period;
                let tick = stacks.map_or(source, |f| {
                    f.periodic(offset)
                        .bloodbath
                        .as_ref()
                        .expect("same Bloodbath clock")
                });
                law.amount(tick, offset, reck_left) * overwhelmed(offset)
            })
            .sum();
        Ok((remaining, [damage, paid as f64]))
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
        let source = self.wounds.as_ref().ok_or(Error::Entry)?;
        if self.bloodbath.is_some() {
            return Err(Error::Entry.into());
        }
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
        let bins = if source.period % 2 == 0
            && intervals
                .iter()
                .all(|i| i.length % (source.period / 2) == 0)
        {
            2
        } else {
            super::PHASE_BINS
        };
        let rates = rolling::measure_at(
            &base,
            &intervals,
            source.period,
            source.ticks,
            bins,
            SECOND,
            |i, offset| laws[i].amount(source, offset, 0),
        )?;
        Ok((base.rates, rates))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn fractional_waits_do_not_change_enrage_at_the_fourth_tick() {
        for unit in [1_000_000, 1_000_001, 1_125_025, 1_499_999] {
            let mut effect = Effect {
                enrage: 4_000_000,
                ..Default::default()
            };
            let mut left = 4 * SECOND;
            for d in [1, 3, 1, 2, 1, 1, 3] {
                (effect.enrage, effect.enrage_pad) = effect.enrage_after(d * unit);
                left = left.saturating_sub(d * unit);
                assert_eq!(effect.enrage_thirds(), left);
                assert_eq!(effect.swing_enrage(), (left + 1) / 3);
            }
            assert_eq!(effect.enrage_thirds(), 0);
        }
    }

    #[test]
    fn both_cooldown_deadlines_and_refreshes_are_resolved_at_the_tick() {
        let terms = Source {
            period: SECOND,
            ticks: 2,
            damage: [[[10., 20.], [12., 24.]], [[15., 30.], [18., 36.]]],
        };
        let mut law = TickLaw {
            avatar: SECOND,
            borne: (0, 0.),
            outcomes: [Branch::default(); 4],
        };
        law.outcomes[0] = Branch {
            p: 1.,
            enrage: SECOND + 2,
            starts: 0.,
        };
        // Whichever buff ends first, both have expired at their common deadline.
        assert_eq!(law.amount(&terms, SECOND - 1, SECOND), 36.);
        assert_eq!(law.amount(&terms, SECOND, SECOND), 20.);
        assert_eq!(law.amount(&terms, SECOND - 1, SECOND - 1), 24.);
        assert_eq!(law.amount(&terms, SECOND, SECOND + 1), 30.);
        // A successful new bolt retains Avatar past its old expiration.
        // Recklessness and Enrage still end on their own exact boundaries.
        law.outcomes[0].starts = 0.25;
        assert_eq!(law.amount(&terms, SECOND, SECOND + 1), 31.5);
        assert_eq!(law.amount(&terms, SECOND, SECOND), 21.);
        assert_eq!(law.amount(&terms, SECOND + 2, SECOND), 10.5);
    }

    #[test]
    fn bloodbath_extends_preserving_the_next_tick_through_both_expirations() {
        let terms = Terms {
            wounds: None,
            bloodbath: Some(Source {
                period: 3 * SECOND,
                ticks: 2,
                damage: [[[10., 20.], [12., 24.]], [[15., 30.], [18., 36.]]],
            }),
        };
        let mut law = TickLaw {
            avatar: SECOND + 1,
            borne: (SECOND + 1, 0.25),
            outcomes: [Branch::default(); 4],
        };
        law.outcomes[0] = Branch {
            p: 1.,
            enrage: SECOND,
            starts: 0.,
        };
        let (left, first) = terms
            .bath_reward(&law, 3 * SECOND, 2 * SECOND, true, 0, None)
            .unwrap();
        assert_eq!((left, first), (4 * SECOND, [0., 0.]));
        // Extension at 2 s. The tick at 3 s retains Avatar and Bloodborne,
        // loses Enrage and Recklessness, and is paid exactly once at the cut.
        let (left, second) = terms
            .bath_reward(&law, SECOND, SECOND, true, left, None)
            .unwrap();
        assert_eq!((left, second), (9 * SECOND, [12. * 1.25, 1.]));
        let (left, end) = terms
            .bath_reward(&law, 0, 10 * SECOND, false, left, None)
            .unwrap();
        assert_eq!((left, end), (0, [30., 3.]));
        assert!(terms.bath_reward(&law, 0, 1, true, u64::MAX, None).is_err());
    }

    #[test]
    fn damage_rows_share_the_same_clock_across_both_cooldowns() {
        let a = Bleed {
            period_us: 3_000_000,
            duration_us: 6_000_000,
            damage: [1., 2.],
        };
        let rows = [Some(a); 4];
        let terms = Source::new(rows).unwrap().unwrap();
        assert_eq!((terms.period, terms.ticks), (3 * SECOND, 2));
        for other in [
            None,
            Some(Bleed {
                period_us: 2_000_000,
                ..a
            }),
        ] {
            let mut mixed = rows;
            mixed[3] = other;
            assert!(Source::new(mixed).is_err());
        }
    }

    #[test]
    fn exact_deadlines_and_joint_bolt_outcomes_set_the_periodic_reward() {
        let terms = Source {
            period: SECOND,
            ticks: 6,
            damage: [[[10., 20.], [12., 24.]]; 2],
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
        assert_eq!(law.amount(&terms, SECOND - 1, 0), 24. * 1.2);
        assert_eq!(law.amount(&terms, SECOND, 0), 12.5 * 1.2);
        assert_eq!(law.amount(&terms, SECOND + 1, 0), 10.);
        law.avatar = 0;
        law.borne = (0, 0.);
        law.outcomes[0].starts = 0.1;
        // Only the first outcome is both enraged and eligible to proc.
        assert!((law.amount(&terms, SECOND, 0) - 12.6).abs() < 1e-12);
    }
}
