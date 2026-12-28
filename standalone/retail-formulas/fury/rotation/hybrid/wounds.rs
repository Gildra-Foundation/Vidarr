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
    bath_left: u64,
    bath_opening: u64,
    bath_casts: u64,
    bath_ticks: f64,
    bath_damage: f64,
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

#[derive(Clone, Copy, Default)]
pub(super) struct Pending {
    bath_left: u64,
    clock: Rolling,
}

// Exact-state identity uses the bit pattern of the remaining bleed
// weights, including its fractional carry. No rounding during merging.
impl PartialEq for Pending {
    fn eq(&self, other: &Self) -> bool {
        self.key() == other.key()
    }
}
impl Eq for Pending {}
impl PartialOrd for Pending {
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}
impl Ord for Pending {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        self.key().cmp(&other.key())
    }
}

impl Pending {
    pub fn path(self) -> Path {
        Path {
            bath_left: self.bath_left,
            clock: self.clock,
            ..Path::default()
        }
    }

    pub fn key(self) -> (u64, [u64; 5]) {
        (self.bath_left, self.clock.key())
    }
}

pub(super) const N: usize = 12;
impl Path {
    pub fn start(&mut self) {
        *self = Self {
            bath_left: self.bath_left,
            bath_opening: self.bath_left,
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
        reck_left: u64,
        stacks: Option<super::storm::berserk::Frame<'_>>,
    ) -> Result<(), Failure> {
        let length = if terms.is_some() {
            Terms::interval(model, action, delta)?.length
        } else {
            // No bleed clock. Manual Thunder waits can be off the Thane lattice.
            0
        };
        self.observe_through(
            model, state, action, length, effects, terms, reck_left, stacks,
        )
    }

    /// The clock and rolling weight are the only history needed after
    /// a decision. A terminal interval may end between GCD thirds.
    pub(super) fn observe_through(
        &mut self,
        model: &Model,
        state: State,
        action: Option<Action>,
        length: u64,
        effects: &[Effect; 4],
        terms: Option<&Terms>,
        reck_left: u64,
        stacks: Option<super::storm::berserk::Frame<'_>>,
    ) -> Result<(), Failure> {
        self.observe_through_with_overwhelmed(
            model,
            state,
            action,
            length,
            effects,
            terms,
            reck_left,
            stacks,
            |_| 1.,
        )
    }

    /// The caller resolves the target's multiplier at each tick offset in
    /// thirds of a microsecond. The pending rolling weight stays unmodified.
    pub(super) fn observe_through_with_overwhelmed(
        &mut self,
        model: &Model,
        state: State,
        action: Option<Action>,
        length: u64,
        effects: &[Effect; 4],
        terms: Option<&Terms>,
        reck_left: u64,
        stacks: Option<super::storm::berserk::Frame<'_>>,
        overwhelmed: impl Fn(u64) -> f64,
    ) -> Result<(), Failure> {
        match action {
            Some(Action::Bloodbath) if terms.is_none() => {
                return Err(markov::Error::InvalidLaw.into())
            }
            Some(Action::Execute) => self.execute += 1,
            Some(Action::Rampage) => self.rampage += 1,
            Some(Action::RagingBlow) => self.raging_blow += 1,
            _ => (),
        }
        let Some(terms) = terms else {
            return Ok(());
        };
        let execute = action == Some(Action::Execute);
        self.elapsed += length;
        let mut law = None;
        let tick = || TickLaw::new(model, state, action, effects);
        if let Some(source) = terms
            .wounds
            .as_ref()
            .filter(|_| execute || self.clock.active())
        {
            self.active +=
                self.clock
                    .advance(source.period, source.ticks, execute, length, |t, weight| {
                        let reward = law.get_or_insert_with(tick);
                        let tick = stacks.map_or(source, |f| {
                            f.periodic(t)
                                .wounds
                                .as_ref()
                                .expect("same Deep Wounds clock")
                        });
                        self.damage += weight * reward.amount(tick, t, reck_left) * overwhelmed(t);
                        self.ticks += 1;
                        self.weight += weight;
                    })?;
        }
        let applied = action == Some(Action::Bloodbath);
        if applied || self.bath_left > 0 {
            let (left, [damage, ticks]) = terms.bath_reward_with_overwhelmed(
                law.get_or_insert_with(tick),
                reck_left,
                length,
                applied,
                self.bath_left,
                stacks,
                overwhelmed,
            )?;
            self.bath_left = left;
            self.bath_casts += u64::from(applied);
            self.bath_damage += damage;
            self.bath_ticks += ticks;
        }
        Ok(())
    }

    pub(super) fn pending(&self) -> Pending {
        Pending {
            bath_left: self.bath_left,
            clock: self.clock,
        }
    }

    pub(super) fn damage(&self) -> [f64; 2] {
        [self.damage, self.bath_damage]
    }

    fn bath_carry(&self, period: u64, ticks: u64) -> Result<f64, Failure> {
        // The outstanding duration need not be a full number of periods.
        // Count a partial first period as one tick on both sides of the cut.
        let pending = self.bath_left.div_ceil(period);
        let opening = self.bath_opening.div_ceil(period);
        let carry = pending as f64 - opening as f64;
        if self.bath_ticks + carry != self.bath_casts as f64 * ticks as f64 {
            return Err(markov::Error::InvalidLaw.into());
        }
        Ok(carry)
    }

    pub fn totals(self, terms: Option<&Terms>) -> Result<[f64; N], Failure> {
        let carry = self.clock.remaining_weight() - self.opening;
        let granted = terms
            .and_then(|t| t.wounds.as_ref())
            .map_or(0., |s| s.ticks as f64 * self.execute as f64);
        let bath_carry = match terms.and_then(|t| t.bloodbath.as_ref()) {
            Some(source) => self.bath_carry(source.period, source.ticks)?,
            None if self.bath_left == 0 && self.bath_opening == 0 && self.bath_casts == 0 => 0.,
            None => return Err(markov::Error::InvalidLaw.into()),
        };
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
            self.bath_damage,
            self.bath_ticks,
            bath_carry,
        ])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn overwhelmed_changes_neither_the_rolling_weight_nor_the_bloodbath_clock() {
        use crate::fury::{
            bloodbath::Bleed,
            rotation::{storm::odyn::tests::prepared, wounds::storm::Source},
        };
        let phases = prepared();
        let state = State::default();
        let model = phases.at(state).0;
        let source = || {
            Source::new(
                [Some(Bleed {
                    period_us: 1_000_000,
                    duration_us: 3_000_000,
                    damage: [100.; 2],
                }); 4],
            )
            .unwrap()
        };
        let terms = Terms {
            wounds: source(),
            bloodbath: source(),
        };
        let mut effects = [Effect::default(); 4];
        effects[0].probability = 1.;
        let mut path = Path {
            bath_left: 2 * SECOND + 1,
            ..Default::default()
        };
        path.clock
            .advance(SECOND, 3, true, SECOND - 1, |_, _| unreachable!())
            .unwrap();
        let mut plain = path.pending().path();
        let length = SECOND + 1;
        plain
            .observe_through(model, state, None, length, &effects, Some(&terms), 0, None)
            .unwrap();
        path.observe_through_with_overwhelmed(
            model,
            state,
            None,
            length,
            &effects,
            Some(&terms),
            0,
            None,
            |t| if t < SECOND + 1 { 1.05 } else { 1. },
        )
        .unwrap();
        assert_eq!(plain.damage(), [200.; 2]);
        assert_eq!(path.damage(), [205.; 2]);
        assert_eq!(path.pending().key(), plain.pending().key());
        assert_eq!((path.ticks, path.weight, path.bath_ticks), (2, 2., 2.));
    }

    #[test]
    fn pending_history_keeps_both_deadlines_and_forgets_all_earned_damage() {
        let mut path = Path {
            bath_left: 531,
            damage: 120.,
            bath_damage: 35.,
            ..Default::default()
        };
        path.clock
            .advance(300, 6, true, 90, |_, _| unreachable!())
            .unwrap();
        let key = path.pending().key();
        let mut next = path.pending().path();
        assert_eq!(next.damage(), [0., 0.]);
        assert_eq!(next.pending().key(), key);
        next.clock
            .advance(300, 6, false, 1, |_, _| unreachable!())
            .unwrap();
        assert_ne!(next.pending().key(), key);
        assert_eq!(next.clock.remaining_weight(), path.clock.remaining_weight());
        let mut tick = None;
        next.clock
            .advance(300, 6, false, 209, |t, w| tick = Some((t, w)))
            .unwrap();
        assert_eq!(tick, Some((209, 1.)));
    }

    #[test]
    fn bloodbath_ticks_conserve_partial_intervals_over_the_warmup_cut() {
        let period = 3 * SECOND;
        let mut path = Path {
            bath_left: period + 1,
            bath_ticks: 27.,
            bath_damage: 100.,
            bath_casts: 15,
            ..Default::default()
        };
        path.start();
        assert_eq!(path.bath_left, period + 1);
        assert_eq!(path.bath_damage, 0.);
        assert_eq!(path.bath_carry(period, 2).unwrap(), 0.);
        path.bath_left -= 1;
        path.bath_ticks += 1.;
        assert_eq!(path.bath_carry(period, 2).unwrap(), -1.);
        path.bath_left += period * 2;
        assert!(path.bath_carry(period, 2).is_err());
        path.bath_casts += 1;
        assert_eq!(path.bath_carry(period, 2).unwrap(), 1.);
    }
}
