//! Markov renewal at successive activations of a shared fixed cooldown.
//! A band contributes a power of its delay companion matrix. If P_d is
//! the submatrix of rows holding for d units, this matrix maps
//! (x0, x1, ...) to (x1 + x0 P_1, x2 + x0 P_2, ...). At the final cut,
//! sum the columns: the first available decision starts the next cycle,
//! including any overshoot in the *preceding* holding reward.
//!
//! Solve x = x B for the product B. Only a few coefficient vectors are
//! needed, even for long powers. No trajectory, encounter length, or
//! independence assumption at changes of band enters these equations.
mod aura;
#[cfg(test)]
mod aura_tests;
mod compile;
pub(crate) use compile::{accelerated, accelerated_delayed};
#[cfg(test)]
mod conditional_tests;
mod observed;
mod strips;
mod support;
use super::{
    rates::{Rates, Rewards, MAX_LINKS, MAX_STATES},
    Error, Outcome,
};
use std::hash::Hash;
use support::Support;

#[derive(Clone, Copy)]
pub(crate) struct Band<M> {
    pub mode: M,
    pub power: usize,
    /// Optional guarantee by the caller: decisions and outcomes are
    /// identical to this earlier band if its holding time ends strictly
    /// before the indicated microsecond cutoff.
    pub shared_before: Option<(usize, u64)>,
}

#[derive(Clone, Copy, Default)]
struct Row {
    start: u32,
    end: u32,
    delay: u16,
    owner: u16,
    mean: u32,
}
struct Kernel {
    degrees: std::ops::Range<usize>,
    rows: Vec<Row>,
    edges: Vec<(u32, f64)>,
}

// Ordinary products use wall-clock degree directly. With cooldown
// reductions, one elapsed degree can have several distinct residuals.
// The packed polynomial has a separate stride for each (delay, cost).
// All deadlines and credits are in units of 1/divisor microseconds.
#[derive(Clone, Copy, PartialEq, Eq)]
struct Step {
    delay: u16,
    saved: u64,
}
struct Credit {
    classes: Vec<Vec<usize>>,
    costs: Vec<Step>,
    nodes: Vec<Residual>,
}
struct Residual {
    age: usize,
    stride: Vec<usize>,
    shortest: usize,
    left: u64,
}

struct Product<const N: usize> {
    unit: u64,
    divisor: u64,
    credit: Option<Credit>,
    factors: Vec<Kernel>,
    support: Vec<Support>,
    // Empty for the ordinary fixed-band product, which indexes rows by state.
    schedule: Vec<Vec<u32>>,
    // The final homogeneous powers share a single state-to-row table,
    // even if their sets of reachable states are all different.
    tail_rows: Vec<u32>,
    rewards: Vec<(f64, [f64; N])>,
    delays: usize,
    links: usize,
}

impl<const N: usize> Product<N> {
    #[inline]
    fn stride(&self, degree: usize, band: usize, slot: usize, row: &Row) -> usize {
        match &self.credit {
            None => row.delay as usize,
            Some(c) => c.nodes[degree].stride[c.classes[band][slot]],
        }
    }

    #[inline]
    fn edges(&self, row: &Row) -> &[(u32, f64)] {
        &self.factors[row.owner as usize].edges[row.start as usize..row.end as usize]
    }

    #[inline]
    fn indices(&self, degree: usize) -> impl Iterator<Item = (usize, usize)> + '_ {
        let map = self.schedule.get(degree);
        self.support[degree]
            .indices()
            .enumerate()
            .map(move |(j, i)| {
                let slot = match map {
                    Some(v) => v[j] as usize,
                    None if !self.tail_rows.is_empty() => self.tail_rows[i] as usize,
                    None => i,
                };
                (i, slot)
            })
    }

    // Contract the product with an entire probability vector. For reward
    // evaluation accumulate the geometric sum of the decision blocks first.
    fn apply(&self, x: &[f64], mut totals: Option<&mut [f64]>) -> Vec<f64> {
        let n = x.len();
        let mut coeff = vec![vec![0.; n]; self.delays + 1];
        let mut returns = vec![0.; n];
        coeff[0].copy_from_slice(x);
        let mut visits = Vec::<f64>::new();
        for (band, k) in self.factors.iter().enumerate() {
            if totals.is_some() {
                visits.resize(k.rows.len(), 0.);
                visits.fill(0.);
            }
            for degree in k.degrees.clone() {
                let (front, rest) = coeff.split_first_mut().unwrap();
                for (i, slot) in self.indices(degree) {
                    let mass = std::mem::take(&mut front[i]);
                    if mass != 0. {
                        if totals.is_some() {
                            visits[slot] += mass;
                        }
                        let row = &k.rows[slot];
                        let stride = self.stride(degree, band, slot, row);
                        let dest = if stride == 0 {
                            &mut returns
                        } else {
                            &mut rest[stride - 1]
                        };
                        if let Some(t) = totals.as_deref_mut() {
                            if let Some(c) = &self.credit {
                                let saved = c.costs[c.classes[band][slot]].saved;
                                t[N + 1] += mass * saved as f64 / self.divisor as f64;
                                if stride == 0 {
                                    let elapsed = self.unit * u64::from(row.delay);
                                    let excess = elapsed + saved - c.nodes[degree].left;
                                    t[N + 2] += mass * excess as f64 / self.divisor as f64;
                                }
                            }
                        }
                        for &(j, p) in self.edges(row) {
                            dest[j as usize] += mass * p;
                        }
                    }
                }
                coeff.rotate_left(1);
            }
            if let Some(t) = totals.as_deref_mut() {
                for (row, &v) in k.rows.iter().zip(&visits) {
                    if v == 0. {
                        continue;
                    }
                    let (seconds, rewards) = &self.rewards[row.mean as usize];
                    // Input rows use rounded microseconds for weapon motion.
                    // Measure physical time on the same lattice as the aura
                    // clocks, even when nothing shortens the cooldown.
                    let elapsed = if self.divisor > 1 {
                        f64::from(row.delay) * self.unit as f64 / self.divisor as f64 / 1e6
                    } else {
                        *seconds
                    };
                    t[N] += v * elapsed;
                    for (sum, &r) in t.iter_mut().zip(rewards) {
                        *sum += v * r;
                    }
                }
            }
        }
        if self.credit.is_some() {
            return returns;
        }
        let (first, rest) = coeff.split_first_mut().unwrap();
        for other in rest {
            for (p, q) in first.iter_mut().zip(other) {
                *p += *q;
            }
        }
        std::mem::take(first)
    }

    // A small residual alone cannot distinguish multiple closed classes.
    // In the Boolean semiring compute U <- U ∪ preimage_B(U), starting
    // with an atom of the candidate law. If every state can reach that
    // atom, the finite product has exactly one closed class. This tests
    // the product, not the (possibly irreducible) union of all factors.
    fn unique(&self, x: &[f64]) -> bool {
        let n = x.len();
        let anchor = x
            .iter()
            .enumerate()
            .max_by(|a, b| a.1.total_cmp(b.1))
            .unwrap()
            .0;
        let mut reached = vec![false; n];
        reached[anchor] = true;
        let mut coeff = vec![reached.clone(); self.delays + 1];
        for _ in 0..n.min(256) {
            for c in &mut coeff {
                c.copy_from_slice(&reached);
            }
            for (band, k) in self.factors.iter().enumerate().rev() {
                for degree in k.degrees.clone().rev() {
                    coeff.rotate_right(1);
                    let (front, rest) = coeff.split_first_mut().unwrap();
                    for (i, slot) in self.indices(degree) {
                        let row = &k.rows[slot];
                        let stride = self.stride(degree, band, slot, row);
                        let dest = if stride == 0 {
                            &reached
                        } else {
                            &rest[stride - 1]
                        };
                        front[i] = self.edges(row).iter().any(|&(j, _)| dest[j as usize]);
                    }
                }
            }
            let mut changed = false;
            for i in self.support[0].indices() {
                changed |= coeff[0][i] && !reached[i];
                reached[i] |= coeff[0][i];
            }
            if self.support[0].indices().all(|i| reached[i]) {
                return true;
            }
            if !changed {
                break;
            }
        }
        false
    }

    fn balance(&self, n: usize) -> Result<(Rates<N>, f64, Vec<f64>, ClockRates), Error> {
        let mass = 1. / self.support[0].indices().count() as f64;
        let mut x = vec![0.; n];
        for i in self.support[0].indices() {
            x[i] = mass;
        }
        let mut sums = vec![0.; N + 3];
        let mut strips = strips::Strips::new(self, n);
        let mut measure = false;
        const DEPTH: usize = 16;
        let mut history: Vec<(Vec<f64>, Vec<f64>)> = Vec::new();
        for _ in 0..256 {
            // Validate convergence and measure rewards with the original
            // sparse product, independent of the iteration layout.
            let mut y = match &mut strips {
                Some(plan) if !measure => plan.apply(self, &x),
                _ => self.apply(&x, measure.then_some(sums.as_mut_slice())),
            };
            let total: f64 = y.iter().sum();
            let residual: f64 = x.iter().zip(&y).map(|(a, b)| (a - b).abs()).sum();
            if !residual.is_finite() || (total - 1.).abs() > 1e-10 {
                break;
            }
            if measure {
                let duration = sums[N];
                if residual > 1e-10 || duration <= 0. || !duration.is_finite() || !self.unique(&x) {
                    break;
                }
                let per_second = std::array::from_fn(|i| sums[i] / duration);
                if per_second.iter().any(|r| !r.is_finite()) {
                    return Err(Error::NonFiniteRate);
                }
                return Ok((
                    Rates {
                        states: n,
                        transitions: self.links,
                        per_second,
                        residual,
                    },
                    duration,
                    x,
                    ClockRates {
                        reduction: sums[N + 1] / 1e6 / duration,
                        excess: sums[N + 2] / 1e6 / duration,
                    },
                ));
            }
            measure = residual < 1e-11;
            for v in &mut y {
                *v /= total;
            }
            if measure {
                x = y;
                continue;
            }
            if history.len() == DEPTH {
                history.remove(0);
            }
            let diff = x.iter().zip(&y).map(|(a, b)| b - a).collect();
            history.push((diff, y));
            if let Some(weights) = super::mixing::weights::<_, DEPTH>(
                &history,
                super::mixing::Scale::PerResidual,
                |entry| &entry.0,
            ) {
                x.fill(0.);
                for ((_, image), weight) in history.iter().zip(weights) {
                    for (a, b) in x.iter_mut().zip(image) {
                        *a += weight * b;
                    }
                }
                // Restore a feasible guess. Acceptance always uses the
                // original stochastic product, never a mixed residual.
                let mut sum = 0.;
                for v in &mut x {
                    *v = v.max(0.);
                    sum += *v;
                }
                for v in &mut x {
                    *v /= sum;
                }
            } else {
                x = history.pop().unwrap().1;
                history.clear();
            }
        }
        Err(Error::NonUniqueOrIllConditioned)
    }
}

#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct ClockRates {
    pub reduction: f64,
    pub excess: f64,
}

pub(crate) struct Balance<S, M, const N: usize> {
    pub clock: ClockRates,
    pub rates: Rates<N>,
    pub seconds: f64,
    mass: Vec<f64>,
    states: Vec<S>,
    modes: Vec<M>,
    product: Product<N>,
}

/// The origins specify possible states at the first activation. Check
/// uniqueness on their full forward closure under the renewal product.
/// Each row must have a fixed holding time on the specified lattice.
#[cfg(test)]
pub(crate) fn stationary<S: Eq + Hash + Copy, M: Copy, E: From<Error>, const N: usize>(
    origins: &[S],
    bands: &[Band<M>],
    unit_us: u64,
    divisor: u64,
    max_delay: usize,
    law: impl FnMut(S, M) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<(Rates<N>, f64), E> {
    let b = balance(origins, bands, unit_us, divisor, max_delay, law)?;
    Ok((b.rates, b.seconds))
}

/// The origins specify possible states at the first activation. Check
/// uniqueness on their full forward closure under the renewal product.
/// Each row must have a fixed holding time on the specified lattice.
pub(crate) fn balance<S: Eq + Hash + Copy, M: Copy, E: From<Error>, const N: usize>(
    origins: &[S],
    bands: &[Band<M>],
    unit_us: u64,
    divisor: u64,
    max_delay: usize,
    law: impl FnMut(S, M) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<Balance<S, M, N>, E> {
    if origins.is_empty()
        || divisor == 0
        || unit_us < divisor
        || bands.is_empty()
        || bands.len() > u16::MAX as usize
        || bands
            .iter()
            .enumerate()
            .any(|(i, b)| b.shared_before.is_some_and(|(source, _)| source >= i))
        || bands.iter().any(|b| b.power == 0)
        || max_delay == 0
        || max_delay > 256
    {
        return Err(Error::InvalidLaw.into());
    }
    let (states, product) = compile::product(origins, bands, unit_us, divisor, max_delay, law)?;
    let (rates, seconds, mass, clock) = product.balance(states.len())?;
    Ok(Balance {
        clock,
        rates,
        seconds,
        mass,
        states,
        modes: bands.iter().map(|b| b.mode).collect(),
        product,
    })
}

/// State-dependent mode selection for a finite product of delay matrices.
/// The coefficient index is measured in units of unit_us / divisor.
/// The mode must contain every aspect of that index used by the row law.
/// Neither time nor a sampled path is added to the stationary state.
pub(crate) fn conditional<S: Eq + Hash + Copy, M: Eq + Copy, E: From<Error>, const N: usize>(
    origins: &[S],
    count: usize,
    unit_us: u64,
    divisor: u64,
    max_delay: usize,
    mode: impl Fn(S, usize) -> M,
    law: impl FnMut(S, M) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<Balance<S, M, N>, E> {
    conditional_tail(
        origins,
        count..count,
        unit_us,
        divisor,
        max_delay,
        mode,
        law,
    )
}

/// As for conditional(), but require the same mode for each reachable
/// state in the final powers tail.start..tail.end. The compiler checks
/// equality at every reachable pair. The support remains degree-specific.
pub(crate) fn conditional_tail<
    S: Eq + Hash + Copy,
    M: Eq + Copy,
    E: From<Error>,
    const N: usize,
>(
    origins: &[S],
    tail: std::ops::Range<usize>,
    unit_us: u64,
    divisor: u64,
    max_delay: usize,
    mode: impl Fn(S, usize) -> M,
    law: impl FnMut(S, M) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<Balance<S, M, N>, E> {
    let count = tail.end;
    if tail.start > count {
        return Err(Error::InvalidLaw.into());
    }
    if origins.is_empty()
        || count == 0
        || count > MAX_STATES
        || divisor == 0
        || unit_us < divisor
        || max_delay == 0
        || max_delay > 256
    {
        return Err(Error::InvalidLaw.into());
    }
    let (states, product, modes) =
        compile::conditional(origins, tail, unit_us, divisor, max_delay, mode, law)?;
    let (rates, seconds, mass, clock) = product.balance(states.len())?;
    Ok(Balance {
        clock,
        rates,
        seconds,
        mass,
        states,
        modes,
        product,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn row(s: bool, active: bool) -> Vec<Outcome<bool, 1>> {
        let p = if active {
            0.8
        } else if s {
            0.4
        } else {
            0.1
        };
        let seconds = if s { 2. } else { 1. };
        [(true, p), (false, 1. - p)]
            .map(|(next, probability)| Outcome {
                next,
                probability,
                seconds,
                rewards: [f64::from(active && s)],
            })
            .into()
    }
    #[test]
    fn product_matches_expanded_chain_including_gaps_and_overshoot() {
        let bands = [
            Band {
                shared_before: None,
                mode: true,
                power: 2,
            },
            Band {
                shared_before: None,
                mode: false,
                power: 3,
            },
        ];
        let (r, period) =
            stationary::<_, _, Error, 1>(&[false], &bands, 1_000_000, 1, 2, |s, m| Ok(row(s, m)))
                .unwrap();
        let exact = super::super::stationary((false, 0), |(s, t)| {
            row(s, t < 2)
                .into_iter()
                .map(|e| {
                    let end = t + e.seconds as u32;
                    Outcome {
                        next: (e.next, if end >= 5 { 0 } else { end }),
                        probability: e.probability,
                        seconds: e.seconds,
                        rewards: [e.rewards[0], f64::from(t == 0)],
                    }
                })
                .collect()
        })
        .unwrap();
        assert!((period - 1. / exact.rates[1]).abs() < 1e-10);
        assert!(period > 5. && period < 6.);
        assert!((r.per_second[0] - exact.rates[0]).abs() < 1e-11);
        assert_eq!(r.states, 2);
        assert!(r.residual < 1e-10);
    }

    #[test]
    fn share_only_rows_strictly_inside_the_common_interval() {
        let run = |shared_before| {
            let bands = [
                Band {
                    mode: false,
                    power: 2,
                    shared_before: None,
                },
                Band {
                    mode: true,
                    power: 1,
                    shared_before,
                },
            ];
            let mut calls = 0;
            let b = balance::<_, _, Error, 1>(&[false], &bands, 1_000_000, 1, 2, |s, m| {
                calls += 1;
                // Both modes agree on the short row. The 2-second row
                // reaching the boundary changes probabilities and reward.
                Ok(row(s, s && m))
            })?;
            let held: usize = b.product.factors.iter().map(|k| k.edges.len()).sum();
            Ok::<_, Error>((
                b.rates.per_second,
                b.seconds,
                b.rates.transitions,
                held,
                calls,
            ))
        };
        let full = run(None).unwrap();
        let compressed = run(Some((0, 2_000_000))).unwrap();
        assert_eq!(
            (full.0, full.1, full.2),
            (compressed.0, compressed.1, compressed.2)
        );
        assert_eq!((full.3, full.4), (8, 4));
        assert_eq!((compressed.3, compressed.4), (6, 3));
        assert_eq!(run(Some((1, 1))), Err(Error::InvalidLaw));
    }

    #[test]
    fn reject_distinct_closed_classes_of_the_product() {
        let swap = |power| {
            stationary::<_, _, Error, 1>(
                &[false, true],
                &[Band {
                    mode: (),
                    power,
                    shared_before: None,
                }],
                1_000_000,
                1,
                1,
                |s, _| {
                    Ok(vec![Outcome {
                        next: !s,
                        probability: 1.,
                        seconds: 1.,
                        rewards: [f64::from(s)],
                    }])
                },
            )
        };
        // A single swap is periodic but irreducible. Two give the
        // identity: a uniform initial guess also has zero residual.
        assert_eq!(swap(1).unwrap().0.per_second, [0.5]);
        assert_eq!(swap(2).unwrap_err(), Error::NonUniqueOrIllConditioned);
    }

    #[test]
    fn only_legal_activation_rows_and_positive_branches_enter_the_product() {
        let bands = [
            Band {
                mode: true,
                power: 1,
                shared_before: None,
            },
            Band {
                mode: false,
                power: 2,
                shared_before: Some((0, 3_000_000)),
            },
        ];
        // Only zero is legal at the cut. Its output has 129 possible
        // values, including one extremely rare state. All cross the cut
        // by a different path than the zero-probability edge.
        let mut calls = vec![];
        let result =
            balance::<_, _, Error, 1>(&[0, 0], &bands, 1_000_000, 1, 3, |s: u32, active| {
                calls.push((s, active));
                assert_eq!(s == 0, active);
                if active {
                    let mut outcomes: Vec<_> = (1..=128)
                        .map(|next| Outcome {
                            next,
                            probability: 1. / 128.,
                            seconds: 1.,
                            rewards: [0.],
                        })
                        .collect();
                    for (next, probability) in [(129, 1e-40), (130, 0.)] {
                        outcomes.push(Outcome {
                            next,
                            probability,
                            seconds: 1.,
                            rewards: [0.],
                        });
                    }
                    Ok(outcomes)
                } else {
                    Ok(vec![Outcome {
                        next: 0,
                        probability: 1.,
                        seconds: 3.,
                        rewards: [4.],
                    }])
                }
            })
            .unwrap();
        assert_eq!(calls.len(), 130);
        assert!(calls.contains(&(129, false)));
        assert!(!calls.contains(&(130, false)));
        assert_eq!(result.rates.transitions, 258);
        assert_eq!(result.rates.per_second, [1.]);
        assert_eq!(result.seconds, 4.);
        assert_eq!(result.product.support[0].indices().collect::<Vec<_>>(), [0]);
        assert_eq!(result.product.support[1].indices().count(), 129);
        assert_eq!(result.product.support[2].indices().count(), 0);
    }

    #[test]
    fn reject_two_reachable_classes_even_when_only_one_origin_is_supplied() {
        let bands = [Band {
            mode: (),
            power: 1,
            shared_before: None,
        }];
        let result = stationary::<_, _, Error, 1>(&[0], &bands, 1_000_000, 1, 1, |s, _| {
            Ok([1, 2]
                .into_iter()
                .map(|next| Outcome {
                    next,
                    probability: if s == 0 { 0.5 } else { f64::from(s == next) },
                    seconds: 1.,
                    rewards: [1.],
                })
                .collect())
        });
        assert_eq!(result.unwrap_err(), Error::NonUniqueOrIllConditioned);
    }

    #[test]
    fn fractional_holds_keep_unit_uptime_on_a_fixed_deadline() {
        for unit in [1_000_000u64, 1_000_001] {
            let b = conditional_tail::<_, _, Error, 1>(
                &[()],
                0..3,
                unit,
                3,
                1,
                |_, _| (),
                |_, _| {
                    Ok(vec![Outcome {
                        next: (),
                        probability: 1.,
                        seconds: ((unit + 1) / 3) as f64 / 1e6,
                        rewards: [unit as f64 / 3e6],
                    }])
                },
            )
            .unwrap();
            assert!((b.seconds - unit as f64 / 1e6).abs() < 1e-12);
            assert!((b.rates.per_second[0] - 1.).abs() < 1e-12);
        }
    }

    #[test]
    fn never_round_an_unrepresentable_holding_law() {
        let bands = [Band {
            shared_before: None,
            mode: true,
            power: 1,
        }];
        for value in [0., 1.001, 2., 4.] {
            assert_eq!(
                stationary::<_, _, Error, 1>(&[false], &bands, 1_000_000, 1, 2, |s, m| {
                    let mut edges = row(s, m);
                    edges[0].seconds = value;
                    Ok(edges)
                })
                .unwrap_err(),
                Error::InvalidLaw
            );
        }
    }
}
