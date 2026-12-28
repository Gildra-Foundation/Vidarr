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
mod observed;
use super::{
    rates::{Rates, Rewards, MAX_LINKS, MAX_STATES},
    Error, Outcome,
};
use std::collections::HashMap;
use std::hash::{BuildHasherDefault, DefaultHasher, Hash};

#[derive(Clone, Copy)]
pub(crate) struct Band<M> {
    pub mode: M,
    pub power: usize,
    /// Optional guarantee by the caller: decisions and outcomes are
    /// identical to this earlier band if its holding time ends strictly
    /// before the indicated microsecond cutoff.
    pub shared_before: Option<(usize, u64)>,
}

#[derive(Clone, Copy)]
struct Row {
    start: u32,
    end: u32,
    delay: u16,
    owner: u16,
    mean: u32,
}
struct Kernel {
    power: usize,
    rows: Vec<Row>,
    edges: Vec<(u32, f64)>,
}

struct Product<const N: usize> {
    factors: Vec<Kernel>,
    rewards: Vec<(f64, [f64; N])>,
    delays: usize,
    links: usize,
}

impl<const N: usize> Product<N> {
    #[inline]
    fn edges(&self, row: &Row) -> &[(u32, f64)] {
        &self.factors[row.owner as usize].edges[row.start as usize..row.end as usize]
    }

    // Contract the product with an entire probability vector. For reward
    // evaluation accumulate the geometric sum of the decision blocks first.
    fn apply(&self, x: &[f64], mut totals: Option<&mut [f64]>) -> Vec<f64> {
        let n = x.len();
        let mut coeff = vec![vec![0.; n]; self.delays + 1];
        coeff[0].copy_from_slice(x);
        let mut visits = vec![0.; n];
        for k in &self.factors {
            if totals.is_some() {
                visits.fill(0.);
            }
            for _ in 0..k.power {
                let (front, rest) = coeff.split_first_mut().unwrap();
                if totals.is_some() {
                    for (v, &a) in visits.iter_mut().zip(front.iter()) {
                        *v += a;
                    }
                }

                for (row, &mass) in k.rows.iter().zip(front.iter()) {
                    if mass != 0. {
                        let dest = &mut rest[row.delay as usize - 1];
                        for &(j, p) in self.edges(row) {
                            dest[j as usize] += mass * p;
                        }
                    }
                }
                front.fill(0.);
                coeff.rotate_left(1);
            }
            if let Some(t) = totals.as_deref_mut() {
                for (row, &v) in k.rows.iter().zip(&visits) {
                    let (seconds, rewards) = &self.rewards[row.mean as usize];
                    t[N] += v * seconds;
                    for (sum, &r) in t.iter_mut().zip(rewards) {
                        *sum += v * r;
                    }
                }
            }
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
            for k in self.factors.iter().rev() {
                for _ in 0..k.power {
                    coeff.rotate_right(1);
                    let (front, rest) = coeff.split_first_mut().unwrap();
                    for (row, v) in k.rows.iter().zip(front) {
                        let dest = &rest[row.delay as usize - 1];
                        *v = self.edges(row).iter().any(|&(j, _)| dest[j as usize]);
                    }
                }
            }
            let mut changed = false;
            for (hit, &pre) in reached.iter_mut().zip(&coeff[0]) {
                changed |= pre && !*hit;
                *hit |= pre;
            }
            if reached.iter().all(|&v| v) {
                return true;
            }
            if !changed {
                break;
            }
        }
        false
    }

    fn balance(&self, n: usize) -> Result<(Rates<N>, f64, Vec<f64>), Error> {
        let mut x = vec![1. / n as f64; n];
        let mut sums = vec![0.; N + 1];
        let mut measure = false;
        const DEPTH: usize = 16;
        let mut history: Vec<(Vec<f64>, Vec<f64>)> = Vec::new();
        for _ in 0..256 {
            let mut y = self.apply(&x, measure.then_some(sums.as_mut_slice()));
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
            if let Some(weights) = super::mixing::weights::<_, DEPTH>(&history, |entry| &entry.0) {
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

pub(crate) struct Balance<S, M, const N: usize> {
    pub rates: Rates<N>,
    pub seconds: f64,
    mass: Vec<f64>,
    states: Vec<S>,
    modes: Vec<M>,
    product: Product<N>,
}

/// A row must have a fixed holding time on the given rational microsecond
/// lattice. Rows are shared by all powers of a factor. Enumerate the union
/// of mode closures; unreachable cross-section states have zero mass.
pub(crate) fn stationary<S: Eq + Hash + Copy, M: Copy, E: From<Error>, const N: usize>(
    origin: S,
    bands: &[Band<M>],
    unit_us: u64,
    divisor: u64,
    max_delay: usize,
    law: impl FnMut(S, M) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<(Rates<N>, f64), E> {
    let b = balance(origin, bands, unit_us, divisor, max_delay, law)?;
    Ok((b.rates, b.seconds))
}

/// A row must have a fixed holding time on the given rational microsecond
/// lattice. Rows are shared by all powers of a factor. Enumerate the union
/// of mode closures; unreachable cross-section states have zero mass.
pub(crate) fn balance<S: Eq + Hash + Copy, M: Copy, E: From<Error>, const N: usize>(
    origin: S,
    bands: &[Band<M>],
    unit_us: u64,
    divisor: u64,
    max_delay: usize,
    mut law: impl FnMut(S, M) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<Balance<S, M, N>, E> {
    if divisor == 0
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
    let mut ids = HashMap::<S, u32, BuildHasherDefault<DefaultHasher>>::default();
    ids.insert(origin, 0);
    let mut states = vec![origin];
    let mut factors: Vec<_> = bands
        .iter()
        .map(|b| Kernel {
            power: b.power,
            rows: Vec::new(),
            edges: Vec::new(),
        })
        .collect();
    let mut store = Rewards::default();
    let mut links = 0;
    let mut i = 0;
    while i < states.len() {
        for (owner, b) in bands.iter().enumerate() {
            // The logical graph and discovery order are unchanged. Reuse
            // both the edge slice and the mean of an identical row.
            if let Some((source, cut)) = b.shared_before {
                let base = factors[source].rows[i];
                let micros = unit_us
                    .checked_mul(u64::from(base.delay))
                    .and_then(|v| v.checked_add(divisor / 2))
                    .ok_or(Error::InvalidLaw)?
                    / divisor;
                if micros < cut {
                    links += (base.end - base.start) as usize;
                    if links > MAX_LINKS {
                        return Err(Error::TooManyStates.into());
                    }
                    factors[owner].rows.push(base);
                    continue;
                }
            }
            let k = &mut factors[owner];
            let outcomes = law(states[i], b.mode)?;
            let seconds = outcomes.first().ok_or(Error::InvalidLaw)?.seconds;
            let d = (seconds * 1e6 * divisor as f64 / unit_us as f64).round() as usize;
            if d == 0
                || d > max_delay
                || outcomes.iter().any(|o| o.seconds != seconds)
                || ((unit_us as f64 * d as f64 / divisor as f64).round() - seconds * 1e6).abs()
                    > 1e-7
            {
                return Err(Error::InvalidLaw.into());
            }
            let start = k.edges.len();
            let mean = store.row::<_, E>(outcomes, |s, p| {
                let j = *ids.entry(s).or_insert_with(|| {
                    states.push(s);
                    (states.len() - 1) as u32
                });
                if let Some((_, mass)) = k.edges[start..].iter_mut().find(|e| e.0 == j) {
                    *mass += p;
                } else {
                    k.edges.push((j, p));
                    links += 1;
                    if links > MAX_LINKS || states.len() > MAX_STATES {
                        return Err(Error::TooManyStates.into());
                    }
                }
                Ok(())
            })?;
            k.rows.push(Row {
                end: k.edges.len() as u32,
                start: start as u32,
                owner: owner as u16,
                delay: d as u16,
                mean,
            });
        }
        i += 1;
    }
    drop(ids);
    let product = Product {
        factors,
        rewards: store.values,
        delays: max_delay,
        links,
    };
    drop(store.known);
    let (rates, seconds, mass) = product.balance(i)?;
    Ok(Balance {
        rates,
        seconds,
        mass,
        states,
        modes: bands.iter().map(|b| b.mode).collect(),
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
            stationary::<_, _, Error, 1>(false, &bands, 1_000_000, 1, 2, |s, m| Ok(row(s, m)))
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
            let b = balance::<_, _, Error, 1>(false, &bands, 1_000_000, 1, 2, |s, m| {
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
                false,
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
    fn never_round_an_unrepresentable_holding_law() {
        let bands = [Band {
            shared_before: None,
            mode: true,
            power: 1,
        }];
        for value in [0., 1.001, 2., 4.] {
            assert_eq!(
                stationary::<_, _, Error, 1>(false, &bands, 1_000_000, 1, 2, |s, m| {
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
