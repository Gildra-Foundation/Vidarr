//! Compact reward system for rotations with many states. Compile each row
//! once. Store only successor mass and the row's conditional mean rewards.
//! This is exact for additive rates, even if damage and duration both depend
//! on the destination. There is no assumption of independence.
use super::{iterative, Error, Outcome, TOL};
use std::collections::{BTreeMap, HashMap};
use std::hash::{BuildHasherDefault, DefaultHasher, Hash};

#[derive(Debug)]
pub struct Rates<const N: usize> {
    pub states: usize,
    pub transitions: usize,
    pub per_second: [f64; N],
    pub residual: f64,
}

// Storage limits are hard failures, never probability cutoffs.
pub(super) const MAX_STATES: usize = 1_048_576;
pub(super) const MAX_LINKS: usize = 16_777_216;

#[derive(Clone, Copy, Default)]
struct Sum {
    total: f64,
    lost: f64,
}
impl Sum {
    fn add(&mut self, value: f64) {
        let v = value - self.lost;
        let next = self.total + v;
        self.lost = (next - self.total) - v;
        self.total = next;
    }
}

pub fn stationary<S: Ord + Copy, E: From<Error>, const N: usize>(
    origin: S,
    law: impl FnMut(S) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<Rates<N>, E> {
    Ok(balance(origin, law)?.rates)
}

/// Retain the joint flow for additional rewards which cannot influence the
/// base transition law. Each state and edge remains indexed in discovery order.
pub struct Balance<S, const N: usize> {
    pub rates: Rates<N>,
    pub(crate) states: Vec<S>,
    pub(crate) mass: Vec<f64>,
    pub(crate) edges: Vec<(u32, u32, f64)>,
    pub(crate) mean_seconds: f64,
}

pub fn balance<S: Ord + Copy, E: From<Error>, const N: usize>(
    origin: S,
    law: impl FnMut(S) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<Balance<S, N>, E> {
    let mut ids = BTreeMap::new();
    compile(origin, law, move |key, id| *ids.entry(key).or_insert(id))
}

/// Exact key equality and first-seen indices, with deterministic hashing.
/// The index is never iterated. The order of floating point sums and the
/// choice of the sparse solver's pivots are identical to the ordered map.
pub(crate) fn balance_hashed<S: Eq + Hash + Copy, E: From<Error>, const N: usize>(
    origin: S,
    law: impl FnMut(S) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<Balance<S, N>, E> {
    let mut ids = HashMap::<S, u32, BuildHasherDefault<DefaultHasher>>::default();
    compile(origin, law, move |key, id| *ids.entry(key).or_insert(id))
}

/// Group equal row means, leaving the full state and transition law intact.
#[derive(Default)]
pub(super) struct Rewards<const N: usize> {
    pub values: Vec<(f64, [f64; N])>,
    pub(super) known: HashMap<(u64, [u64; N]), u32, BuildHasherDefault<DefaultHasher>>,
}

impl<const N: usize> Rewards<N> {
    pub fn row<S, E: From<Error>>(
        &mut self,
        outcomes: Vec<Outcome<S, N>>,
        mut visit: impl FnMut(S, f64) -> Result<(), E>,
    ) -> Result<u32, E> {
        let mut total = 0.;
        let mut seconds = 0.;
        let mut rewards = [0.; N];
        for edge in outcomes {
            let p = edge.probability;
            if !(0. ..=1.).contains(&p)
                || !edge.seconds.is_finite()
                || edge.seconds <= 0.
                || edge.rewards.iter().any(|r| !r.is_finite())
            {
                return Err(Error::InvalidLaw.into());
            }
            if p == 0. {
                continue;
            }
            total += p;
            seconds += p * edge.seconds;
            for (r, value) in rewards.iter_mut().zip(edge.rewards) {
                *r += p * value;
            }
            visit(edge.next, p)?;
        }
        if (total - 1.).abs() > TOL {
            return Err(Error::InvalidLaw.into());
        }
        let key = (seconds.to_bits(), rewards.map(f64::to_bits));
        let id = match self.known.get(&key) {
            Some(&id) => id,
            None => {
                let id = self.values.len() as u32;
                self.values.push((seconds, rewards));
                if self.known.len() < 16_384 {
                    self.known.insert(key, id);
                }
                id
            }
        };
        Ok(id)
    }
}
fn compile<S: Copy, E: From<Error>, const N: usize>(
    origin: S,
    mut law: impl FnMut(S) -> Result<Vec<Outcome<S, N>>, E>,
    mut index: impl FnMut(S, u32) -> u32,
) -> Result<Balance<S, N>, E> {
    index(origin, 0);
    let mut states = vec![origin];
    let mut edges: Vec<(u32, u32, f64)> = Vec::new();
    let mut store = Rewards::default();
    let mut means = Vec::new();
    // Different cooldown and resource states often yield the same mean
    // duration and rewards. Limit the lookup table, never the number of
    // distinct reward rows. Reuse requires equality of all floating bits.

    while means.len() < states.len() {
        let i = means.len();
        let outcomes = law(states[i])?;
        let first = edges.len();
        let id = store.row::<_, E>(outcomes, |next, p| {
            let j = index(next, states.len() as u32);
            if j as usize == states.len() {
                states.push(next);
            }
            if let Some((_, _, mass)) = edges[first..].iter_mut().find(|e| e.1 == j) {
                *mass += p;
            } else {
                edges.push((i as u32, j, p));
                if states.len() > MAX_STATES || edges.len() > MAX_LINKS {
                    return Err(Error::TooManyStates.into());
                }
            }
            Ok(())
        })?;
        means.push(id);
    }
    let n = states.len();
    drop(index);
    let Rewards {
        values: rewards_by_id,
        ..
    } = store;
    drop(store.known);
    let pi = iterative::solve_rows(n, &edges)?;
    let mut incoming = vec![Sum::default(); n];
    let transitions = edges.len();
    for &(i, j, p) in &edges {
        incoming[j as usize].add(pi[i as usize] * p);
    }
    let mut mass = Sum::default();
    let mut residual = Sum::default();
    let mut duration = Sum::default();
    let mut rewards = [Sum::default(); N];
    for ((prob, flow), id) in pi.iter().copied().zip(incoming).zip(means) {
        let (seconds, conditional) = rewards_by_id[id as usize];
        if !prob.is_finite() || prob < 0. {
            return Err(Error::NonUniqueOrIllConditioned.into());
        }
        mass.add(prob);
        residual.add((prob - flow.total).abs());
        duration.add(seconds * prob);
        for (sum, r) in rewards.iter_mut().zip(conditional) {
            sum.add(prob * r);
        }
    }
    if (mass.total - 1.).abs() > TOL || residual.total > 1e-10 {
        return Err(Error::NonUniqueOrIllConditioned.into());
    }
    let per_second = rewards.map(|s| s.total / duration.total);
    if duration.total <= 0.
        || !duration.total.is_finite()
        || per_second.iter().any(|x| !x.is_finite())
    {
        return Err(Error::NonFiniteRate.into());
    }
    Ok(Balance {
        states,
        mass: pi,
        edges,
        mean_seconds: duration.total,
        rates: Rates {
            states: n,
            transitions,
            per_second,
            residual: residual.total,
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn index_choice_preserves_discovery_order_and_every_rate() {
        let law = |i: u32| {
            let next = |step, probability| Outcome {
                next: (i + step) % 17,
                probability,
                seconds: 1. + f64::from(i),
                rewards: [f64::from(step), f64::from(i)],
            };
            Ok::<_, Error>(vec![next(7, 0.125), next(1, 0.375), next(7, 0.5)])
        };
        let ordered = balance(6, law).unwrap();
        let indexed = balance_hashed(6, law).unwrap();
        assert_eq!(ordered.states, indexed.states);
        assert_eq!(ordered.edges, indexed.edges);
        assert_eq!(ordered.mass, indexed.mass);
        assert_eq!(ordered.rates.per_second, indexed.rates.per_second);
        assert_eq!(ordered.mean_seconds, indexed.mean_seconds);
    }

    #[test]
    fn collapsing_equal_destinations_preserves_joint_rewards() {
        let law = |s: usize| {
            let term = |probability, seconds, damage| Outcome {
                next: 1 - s,
                probability,
                seconds,
                rewards: [damage, 1.],
            };
            if s == 0 {
                vec![term(0.75, 1., 10.), term(0.25, 9., 90.)]
            } else {
                vec![term(1., 2., 50.)]
            }
        };
        let reference = super::super::stationary(0, law).unwrap();
        let r = stationary(0, |s| Ok::<_, Error>(law(s))).unwrap();
        assert_eq!((r.states, r.transitions), (2, 2));
        for (x, y) in r.per_second.into_iter().zip(reference.rates) {
            assert!((x - y).abs() < 1e-12);
        }
        assert!((r.per_second[0] - 16.).abs() < 1e-12);
    }
    #[test]
    fn sharing_rewards_is_lossless_past_the_lookup_limit() {
        let n = 20_000usize;
        let law = |i: usize| {
            let time = (i % 2 + 1) as f64;
            Ok::<_, Error>(vec![Outcome {
                next: (i + 1) % n,
                seconds: time,
                probability: 1.,
                rewards: [time, (i % 18_000) as f64],
            }])
        };
        let rates = stationary(0, law).unwrap();
        assert_eq!(rates.states, n);
        assert_eq!(rates.per_second[0], 1.);
        let expected = (0..n).map(|i| (i % 18_000) as f64).sum::<f64>() / (n as f64 * 1.5);
        assert!((rates.per_second[1] - expected).abs() < 1e-10);
    }

    #[test]
    fn invalid_and_missing_mechanics_are_errors() {
        let err = stationary::<usize, Error, 1>(0, |_| Ok(vec![])).unwrap_err();
        assert_eq!(err, Error::InvalidLaw);
        let err = stationary::<usize, Error, 1>(0, |_| Err(Error::NonFiniteRate)).unwrap_err();
        assert_eq!(err, Error::NonFiniteRate);
    }
}
