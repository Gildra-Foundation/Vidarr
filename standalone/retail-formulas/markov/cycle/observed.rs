//! Conditional rewards on an already solved periodic product. A mark is
//! a deterministic function of its previous value, mode and source row.
//! It can influence rewards but not transition probabilities. Lift the
//! companion operator to (mark, state) only in this final contraction.
use super::{Balance, Error, MAX_LINKS};
use std::collections::{btree_map::Entry, BTreeMap};

impl<S: Copy, M: Copy, const N: usize> Balance<S, M, N> {
    /// `row` receives the conditional means and integer holding degree.
    /// Additional rewards must already be conditional expectations given
    /// the row and mark. No factorization between marks and states is made.
    /// A mark persisting across the renewal cut would require a coupled
    /// boundary law. Reject it instead of discarding its residual reward.
    pub(crate) fn observe<L: Ord + Copy, E: From<Error>, const K: usize>(
        &self,
        reset: L,
        mut row: impl FnMut(S, M, &[f64; N], u64, L) -> Result<(L, [f64; K]), E>,
    ) -> Result<[f64; K], E> {
        // A mark cannot create new destinations. Pack every column
        // using exactly the structural support of its target degree.
        let support = &self.product.support;
        let ranks: Vec<_> = support.iter().map(|s| s.ranks()).collect();
        let initial: Vec<_> = support[0].indices().map(|i| self.mass[i]).collect();
        let mut cells = initial.len();
        let mut blocks = vec![BTreeMap::new(); self.product.delays + 1];
        blocks[0].insert(reset, initial);
        let mut sums = [0.; K];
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
                            let (next, reward) = row(
                                self.states[i],
                                mode,
                                &self.product.rewards[r.mean as usize].1,
                                u64::from(r.delay),
                                mark,
                            )?;
                            for (v, w) in sums.iter_mut().zip(reward) {
                                *v += p * w;
                            }
                            // An overshoot returns to degree zero, even
                            // if the row would skip several coefficients.
                            let target = ranks.get(degree + r.delay as usize).unwrap_or(&ranks[0]);
                            let dest = match rest[r.delay as usize - 1].entry(next) {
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
        let mut flow = vec![0.; ranks[0].len];
        for block in blocks {
            for (mark, column) in block {
                if mark != reset {
                    return Err(Error::InvalidLaw.into());
                }
                for (v, p) in flow.iter_mut().zip(column) {
                    *v += p;
                }
            }
        }
        let residual: f64 = flow
            .iter()
            .zip(support[0].indices().map(|i| self.mass[i]))
            .map(|(x, y)| (x - y).abs())
            .sum();
        if !residual.is_finite() || residual > 1e-10 {
            return Err(Error::NonUniqueOrIllConditioned.into());
        }
        let rates = sums.map(|v| v / self.seconds);
        if rates.iter().any(|v| !v.is_finite()) {
            return Err(Error::NonFiniteRate.into());
        }
        Ok(rates)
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
        assert_eq!(
            b.observe::<_, Error, 1>(false, |_, _, _, _, _| Ok((true, [0.]))),
            Err(Error::InvalidLaw)
        );
        assert_eq!(
            b.observe::<_, Error, 1>(false, |_, _, _, _, _| Ok((false, [f64::NAN]))),
            Err(Error::NonFiniteRate)
        );
    }
}
