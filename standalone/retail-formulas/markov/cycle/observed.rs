//! Conditional rewards on an already solved periodic product. A mark is
//! a deterministic function of its previous value, mode and source row.
//! It can influence rewards but not transition probabilities. Lift the
//! companion operator to (mark, state) only in this final contraction.
use super::{support::Ranks, Balance, Error, MAX_LINKS};
use std::collections::{btree_map::Entry, BTreeMap};

mod exits;
type Columns<L> = BTreeMap<L, Vec<f64>>;

impl<S: Copy, M: Copy, const N: usize> Balance<S, M, N> {
    /// `row` receives the conditional means and integer holding degree.
    /// Additional rewards must already be conditional expectations given
    /// the row and mark. No factorization between marks and states is made.
    /// A mark persisting across the renewal cut would require a coupled
    /// boundary law. Reject it instead of discarding its residual reward.
    pub(crate) fn observe<L: Ord + Copy, E: From<Error>, const K: usize>(
        &self,
        reset: L,
        row: impl FnMut(S, M, &[f64; N], u64, L) -> Result<(L, [f64; K]), E>,
    ) -> Result<[f64; K], E> {
        self.observed_rates(reset, None, row)
    }

    /// For a finite-memory mark that can cross a cut but forgets its initial
    /// value within one product. The first application constructs the joint
    /// boundary law from the last `memory` lattice degrees. Earlier
    /// degrees propagate the full state marginal without splitting it.
    /// The second measures rewards and verifies the entire joint law.
    pub(crate) fn observe_periodic<L: Ord + Copy, E: From<Error>, const K: usize>(
        &self,
        reset: L,
        memory: usize,
        row: impl FnMut(S, M, &[f64; N], u64, L) -> Result<(L, [f64; K]), E>,
    ) -> Result<[f64; K], E> {
        self.observed_rates(reset, Some(memory), row)
    }

    fn observed_rates<L: Ord + Copy, E: From<Error>, const K: usize>(
        &self,
        reset: L,
        memory: Option<usize>,
        mut row: impl FnMut(S, M, &[f64; N], u64, L) -> Result<(L, [f64; K]), E>,
    ) -> Result<[f64; K], E> {
        // A mark cannot create new destinations. Pack every column
        // using exactly the structural support of its target degree.
        let support = &self.product.support;
        let ranks: Vec<_> = support.iter().map(|s| s.ranks()).collect();
        let initial: Vec<_> = support[0].indices().map(|i| self.mass[i]).collect();
        let mut boundary = BTreeMap::from([(reset, initial)]);
        if let Some(depth) = memory {
            let start = support.len().saturating_sub(depth);
            boundary = self.advance_marks(&ranks, boundary, start, None, None, &mut row)?;
        }
        let mut sums = [0.; K];
        let mut flow =
            self.advance_marks(&ranks, boundary.clone(), 0, Some(&mut sums), None, &mut row)?;
        if memory.is_none() && flow.keys().any(|&mark| mark != reset) {
            return Err(Error::InvalidLaw.into());
        }
        // Compare all (mark, state) cells, including marks present on
        // only one side. Equal marginal laws need not imply stationarity.
        for (mark, before) in boundary {
            if let Some(after) = flow.get_mut(&mark) {
                for (p, q) in after.iter_mut().zip(before) {
                    *p -= q;
                }
            } else {
                flow.insert(mark, before);
            }
        }
        let residual: f64 = flow.into_values().flatten().map(f64::abs).sum();
        if !residual.is_finite() || residual > 1e-10 {
            return Err(Error::NonUniqueOrIllConditioned.into());
        }
        let rates = sums.map(|v| v / self.seconds);
        if rates.iter().any(|v| !v.is_finite()) {
            return Err(Error::NonFiniteRate.into());
        }
        Ok(rates)
    }

    fn advance_marks<L: Ord + Copy, E: From<Error>, const K: usize>(
        &self,
        ranks: &[Ranks<'_>],
        initial: Columns<L>,
        start: usize,
        mut sums: Option<&mut [f64; K]>,
        mut exits: Option<&mut [Columns<L>]>,
        row: &mut impl FnMut(S, M, &[f64; N], u64, L) -> Result<(L, [f64; K]), E>,
    ) -> Result<Columns<L>, E> {
        // A low-credit branch can leave the last-memory region again.
        // Forget that prefix entirely so a skipped row cannot freeze an
        // additive duration. Only a single reset mark seeds the first pass.
        let reset = if sums.is_none() {
            if initial.len() != 1 {
                return Err(Error::InvalidLaw.into());
            }
            initial.keys().next().copied()
        } else {
            None
        };
        let mut cells: usize = initial.values().map(Vec::len).sum();
        let mut flow = Columns::new();
        let mut blocks = vec![BTreeMap::new(); self.product.delays + 1];
        blocks[0] = initial;
        for (index, k) in self.product.factors.iter().enumerate() {
            for degree in k.degrees.clone() {
                let (front, rest) = blocks.split_first_mut().unwrap();
                for (mark, source) in std::mem::take(front) {
                    for (pos, (i, slot)) in self.product.indices(degree).enumerate() {
                        let p = source[pos];
                        let r = &k.rows[slot];
                        if p > 0. {
                            let mode = self.modes[if self.product.schedule.is_empty()
                                && self.product.tail_rows.is_empty()
                            {
                                index
                            } else {
                                slot
                            }];
                            let skip = match &self.product.credit {
                                Some(c) => {
                                    sums.is_none() && c.nodes[degree].shortest > ranks.len() - start
                                }
                                None => degree < start,
                            };
                            let (next, reward) = if skip {
                                (reset.ok_or(Error::InvalidLaw)?, [0.; K])
                            } else {
                                row(
                                    self.states[i],
                                    mode,
                                    &self.product.rewards[r.mean as usize].1,
                                    u64::from(r.delay),
                                    mark,
                                )?
                            };
                            if let Some(totals) = sums.as_deref_mut() {
                                for (v, w) in totals.iter_mut().zip(reward) {
                                    *v += p * w;
                                }
                            }
                            // An overshoot returns to degree zero, even
                            // if the row would skip several coefficients.
                            let stride = self.product.stride(degree, index, slot, r);
                            let (target, block) = if stride == 0 {
                                let dest = if let Some(blocks) = exits.as_deref_mut() {
                                    &mut blocks
                                        [self.product.credit.as_ref().unwrap().nodes[degree].age]
                                } else {
                                    &mut flow
                                };
                                (&ranks[0], dest)
                            } else {
                                (
                                    ranks.get(degree + stride).unwrap_or(&ranks[0]),
                                    &mut rest[stride - 1],
                                )
                            };
                            let dest = match block.entry(next) {
                                Entry::Occupied(e) => e.into_mut(),
                                Entry::Vacant(e) => {
                                    cells += target.len;
                                    if cells > MAX_LINKS {
                                        return Err(Error::TooManyStates.into());
                                    }
                                    e.insert(vec![0.; target.len])
                                }
                            };
                            for &(j, prob) in self.product.edges(r) {
                                dest[target.index(j)] += p * prob;
                            }
                        }
                    }
                    cells -= source.len();
                }
                blocks.rotate_left(1);
            }
        }
        for block in blocks {
            for (mark, column) in block {
                match flow.entry(mark) {
                    Entry::Vacant(e) => {
                        e.insert(column);
                    }
                    Entry::Occupied(mut e) => {
                        for (v, p) in e.get_mut().iter_mut().zip(column) {
                            *v += p;
                        }
                    }
                }
            }
        }
        Ok(flow)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::markov::{
        cycle::{balance, Band},
        stationary, Outcome,
    };

    fn law(s: bool, active: bool) -> Vec<Outcome<bool, 1>> {
        let p = if s { 0.25 } else { 0.75 };
        [true, false]
            .map(|next| Outcome {
                next,
                seconds: if s { 2. } else { 1. },
                probability: if next { p } else { 1. - p },
                rewards: [f64::from(active && !s)],
            })
            .into()
    }
    #[test]
    fn extended_mark_matches_full_joint_law_with_nonuniform_delays() {
        let bands = [
            Band {
                shared_before: None,
                mode: true,
                power: 2,
            },
            Band {
                shared_before: None,
                mode: false,
                power: 4,
            },
        ];
        let b = balance::<_, _, Error, 1>(&[false], &bands, 1_000_000, 1, 2, |s, m| Ok(law(s, m)))
            .unwrap();
        let reward = |s: bool, left: u64, grant: f64, d: u64| {
            let remaining = left + 2 * grant as u64;
            (
                remaining.saturating_sub(d),
                [remaining.min(d) as f64 * if s { 3. } else { 1. }],
            )
        };
        let rates = b
            .observe::<_, Error, 1>(0u64, |s, _, r, d, left| Ok(reward(s, left, r[0], d)))
            .unwrap();
        let exact = stationary((false, 0, 0), |(s, t, left)| {
            law(s, t < 2)
                .into_iter()
                .map(|e| {
                    let d = e.seconds as u64;
                    let (after, rewards) = reward(s, left, e.rewards[0], d);
                    let end = t + d;
                    Outcome {
                        next: (e.next, if end >= 6 { 0 } else { end }, after),
                        probability: e.probability,
                        seconds: e.seconds,
                        rewards,
                    }
                })
                .collect()
        })
        .unwrap();
        assert!((rates[0] - exact.rates[0]).abs() < 1e-10);
        let periodic = b
            .observe_periodic::<_, Error, 1>(0u64, 6, |s, _, r, d, left| {
                Ok(reward(s, left, r[0], d))
            })
            .unwrap();
        assert!((periodic[0] - exact.rates[0]).abs() < 1e-10);
        assert_eq!(
            b.observe::<_, Error, 1>(false, |_, _, _, _, _| Ok((true, [0.]))),
            Err(Error::InvalidLaw)
        );
        assert_eq!(
            b.observe::<_, Error, 1>(false, |_, _, _, _, _| Ok((false, [f64::NAN]))),
            Err(Error::NonFiniteRate)
        );
    }

    #[test]
    fn eight_second_stacks_cross_ninety_second_cut_with_six_second_bleed() {
        // A three-second unit keeps the full joint reference small.
        // Two stack opportunities at 84 and 87 s give correlated timers
        // at the next cut. The bleed starts there and expires at 6 s.
        let bands = [(0, 1), (1, 27), (2, 2)].map(|(mode, power)| Band {
            mode,
            power,
            shared_before: None,
        });
        let transition = |s, mode| {
            let mut edges = law(s, mode == 2);
            for edge in &mut edges {
                edge.seconds = 3.;
            }
            edges
        };
        let balance = balance::<_, _, Error, 1>(&[false], &bands, 3_000_000, 1, 1, |s, m| {
            Ok(transition(s, m))
        })
        .unwrap();
        let update = |s: bool, mode, grant, [a, b, bleed]: [u8; 3]| {
            let (a, b) = if grant { (b, 8) } else { (a, b) };
            let bleed = if mode == 0 {
                assert_eq!(bleed, 0);
                6
            } else {
                bleed
            };
            let stack_seconds = a.min(3) + b.min(3);
            let overlap = a.min(bleed.min(3)) + b.min(bleed.min(3));
            let reward = [
                f64::from(stack_seconds),
                f64::from(bleed.min(3)),
                f64::from(overlap) * if s { 2. } else { 1. },
            ];
            ([a, b, bleed].map(|v| v.saturating_sub(3)), reward)
        };
        let observe = |s, mode, r: &[f64; 1], delay, mark| {
            assert_eq!(delay, 1);
            Ok::<_, Error>(update(s, mode, r[0] == 1., mark))
        };
        let reset = [0; 3];
        assert_eq!(balance.observe(reset, observe), Err(Error::InvalidLaw));
        let rates = balance.observe_periodic(reset, 3, observe).unwrap();
        assert_eq!(rates, balance.observe_periodic(reset, 30, observe).unwrap());
        assert_eq!(
            balance.observe_periodic(reset, 1, observe),
            Err(Error::NonUniqueOrIllConditioned)
        );
        let reference = stationary((false, 0, reset), |(s, time, mark)| {
            let mode = if time == 0 {
                0
            } else if time >= 84 {
                2
            } else {
                1
            };
            transition(s, mode)
                .into_iter()
                .map(|edge| {
                    let (next, rewards) = update(s, mode, edge.rewards[0] == 1., mark);
                    Outcome {
                        next: (edge.next, (time + 3) % 90, next),
                        seconds: edge.seconds,
                        probability: edge.probability,
                        rewards,
                    }
                })
                .collect()
        })
        .unwrap();
        for (rate, expected) in rates.iter().zip(reference.rates) {
            assert!((rate - expected).abs() < 1e-10);
        }
        assert!((rates[0] * 90. - 8.).abs() < 1e-10);
        assert!((rates[1] * 90. - 6.).abs() < 1e-10);
        assert!(rates[2] > 0.);
    }

    #[test]
    fn rejects_joint_drift_even_with_stationary_marginals() {
        let band = Band {
            mode: (),
            power: 1,
            shared_before: None,
        };
        let b = balance::<_, _, Error, 1>(&[false], &[band], 1_000_000, 1, 1, |s, _| {
            Ok(vec![Outcome {
                next: !s,
                seconds: 1.,
                probability: 1.,
                rewards: [0.],
            }])
        })
        .unwrap();
        // After the first product the mark is opposite to the state.
        // After the second it is equal. Both marginals stay uniform.
        assert_eq!(
            b.observe_periodic(None, 1, |s, _, _, _, mark| Ok((mark.or(Some(s)), [1.]))),
            Err(Error::NonUniqueOrIllConditioned)
        );
        assert_eq!(
            b.observe_periodic(false, 1, |_, _, _, _, mark| Ok((!mark, [1.]))),
            Err(Error::NonUniqueOrIllConditioned)
        );
    }
}
