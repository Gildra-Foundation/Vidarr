//! Joint stationary probabilities for a secondary process without feedback.
//! If base state i determines a conditional kernel Q_i, the joint transition
//! (i,a) -> (j,b) has weight P_ij Q_i(a,b). Keep P once. Solve for the whole
//! joint distribution X = P^T [X_i Q_i]_i with the known marginal X 1 = pi.
//! This is not valid if the secondary process changes any base transition.
use super::{rates::Balance, Error};

/// On success the counter has a common reset state, otherwise a
/// deterministic successor. A row can also represent no opportunities.
#[derive(Clone, Copy)]
pub struct Kernel<const K: usize> {
    pub chance: [f64; K],
    pub miss: [u8; K],
    pub reset: u8,
}

#[derive(Debug)]
pub struct Additional {
    pub events_per_second: f64,
    pub reward_per_second: f64,
    pub residual: f64,
}

/// Stationary mass by base row and counter, together with the conditional
/// law that was checked by the solver. All fields are tied to the same graph.
pub struct Joint<'a, const K: usize> {
    pub rates: Additional,
    pub(crate) mass: Vec<[f64; K]>,
    pub(crate) laws: Vec<&'a Kernel<K>>,
    pub(crate) edges: &'a [(u32, u32, f64)],
}

impl<S: Copy, const N: usize> Balance<S, N> {
    /// Each row selects a kernel and the conditional reward for a success.
    /// The success reward may depend on i but not the counter itself.
    pub fn conditional<const K: usize, E: From<Error>>(
        &self,
        kernels: &[Kernel<K>],
        select: impl Fn(S) -> Result<(usize, f64), E>,
    ) -> Result<Additional, E> {
        Ok(self.joint(kernels, select)?.rates)
    }

    /// Retain the joint law for observables depending on prior successes.
    pub fn joint<'a, const K: usize, E: From<Error>>(
        &'a self,
        kernels: &'a [Kernel<K>],
        select: impl Fn(S) -> Result<(usize, f64), E>,
    ) -> Result<Joint<'a, K>, E> {
        if K == 0
            || K > 256
            || kernels.iter().any(|q| {
                q.reset as usize >= K
                    || q.miss.iter().any(|&j| j as usize >= K)
                    || q.chance.iter().any(|p| !(0. ..=1.).contains(p))
            })
        {
            return Err(Error::InvalidLaw.into());
        }
        let mut rows = Vec::with_capacity(self.states.len());
        let mut common = false;
        for (&state, &mass) in self.states.iter().zip(&self.mass) {
            let (index, reward) = select(state)?;
            let q = kernels.get(index).ok_or(Error::InvalidLaw)?;
            if !reward.is_finite() {
                return Err(Error::InvalidLaw.into());
            }
            // The base has one recurrent class. A recurrent row with a
            // common reset couples any two counter distributions eventually.
            common |= mass > 0. && q.chance.iter().all(|&p| p > 0.);
            rows.push((q, reward));
        }
        if !common {
            return Err(Error::NonUniqueOrIllConditioned.into());
        }
        let mut x = vec![[0.; K]; rows.len()];
        for (row, &mass) in x.iter_mut().zip(&self.mass) {
            row[0] = mass;
        }
        // Balance stores all outgoing edges of each row consecutively.
        // Fuse Q and P: only one transformed row has to stay live.
        let groups: Vec<_> = self.edges.chunk_by(|a, b| a.0 == b.0).collect();
        let mut rhs = vec![[0.; K]; rows.len()];
        // Fixed-point iteration on all matrix entries, starting with the
        // stationary base marginal. No elapsed time or encounter length.
        for _ in 0..512 {
            let mut events = 0.;
            let mut reward = 0.;
            rhs.fill([0.; K]);
            for &edges in &groups {
                let i = edges[0].0 as usize;
                let (q, value) = rows[i];
                let source = &x[i];
                let mut dest = [0.; K];
                let mut success = 0.;
                for k in 0..K {
                    let p = source[k] * q.chance[k];
                    success += p;
                    dest[q.miss[k] as usize] += source[k] - p;
                }
                dest[q.reset as usize] += success;
                events += success;
                reward += success * value;
                for &(_, j, p) in edges {
                    let to = &mut rhs[j as usize];
                    for k in 0..K {
                        to[k] += p * dest[k];
                    }
                }
            }
            // Independent, shorter partial sums expose contiguous SIMD lanes.
            let mut errors = [0.; K];
            for (a, b) in x.iter().zip(&rhs) {
                for k in 0..K {
                    errors[k] += (a[k] - b[k]).abs();
                }
            }
            let residual = errors.iter().sum::<f64>();
            if residual < 1e-12 {
                let marginal = x
                    .iter()
                    .zip(&self.mass)
                    .map(|(r, p)| (r.iter().sum::<f64>() - p).abs())
                    .sum::<f64>();
                if !(marginal <= 1e-10) {
                    return Err(Error::NonUniqueOrIllConditioned.into());
                }
                let events_per_second = events / self.mean_seconds;
                let reward_per_second = reward / self.mean_seconds;
                if !events_per_second.is_finite() || !reward_per_second.is_finite() {
                    return Err(Error::NonFiniteRate.into());
                }
                return Ok(Joint {
                    mass: x,
                    laws: rows.into_iter().map(|(q, _)| q).collect(),
                    edges: &self.edges,
                    rates: Additional {
                        events_per_second,
                        reward_per_second,
                        residual,
                    },
                });
            }
            std::mem::swap(&mut x, &mut rhs);
        }
        Err(Error::NonUniqueOrIllConditioned.into())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::markov::{rates, stationary, Outcome};

    #[test]
    fn conditional_reset_agrees_with_expanded_chain_and_partial_lockout() {
        let q = [
            Kernel {
                chance: [0.3, 1., 0.],
                miss: [1, 0, 0],
                reset: 0,
            },
            Kernel {
                chance: [0.6, 1., 0.6],
                miss: [1, 0, 1],
                reset: 2,
            },
        ];
        let base = |i: usize| {
            vec![
                Outcome {
                    next: 1 - i,
                    probability: 0.75,
                    seconds: 1.,
                    rewards: [1.],
                },
                Outcome {
                    next: i,
                    probability: 0.25,
                    seconds: 2. + i as f64,
                    rewards: [1.],
                },
            ]
        };
        let value = |i| [4., 11.][i];
        let reference = stationary((0usize, 0usize), |(i, k)| {
            let mut edges = Vec::new();
            for e in base(i) {
                let p = q[i].chance[k];
                for (probability, j, rewards) in [
                    (p, q[i].reset, [1., value(i)]),
                    (1. - p, q[i].miss[k], [0.; 2]),
                ] {
                    edges.push(Outcome {
                        next: (e.next, j as usize),
                        probability: e.probability * probability,
                        seconds: e.seconds,
                        rewards,
                    });
                }
            }
            edges
        })
        .unwrap();
        let b = rates::balance(0, |i| Ok::<_, Error>(base(i))).unwrap();
        let result = b
            .conditional(&q, |i| Ok::<_, Error>((i, value(i))))
            .unwrap();
        assert!((reference.rates[0] - result.events_per_second).abs() < 1e-12);
        assert!((reference.rates[1] - result.reward_per_second).abs() < 1e-11);
        assert!(result.residual < 1e-12);
        assert_eq!(
            b.conditional(&q, |_| Ok::<_, Error>((0, 0.))).unwrap_err(),
            Error::NonUniqueOrIllConditioned
        );
        assert_eq!(
            b.conditional(&q, |_| Ok::<_, Error>((2, 0.))).unwrap_err(),
            Error::InvalidLaw
        );
    }
}
