//! Finite Markov reward equations. The law is evaluated once per distinct
//! state. The unknowns are probabilities at decision boundaries, not at a
//! uniformly sampled time. Rewards can include damage, counts and buff seconds.
use std::collections::BTreeMap;
mod sparse;
pub mod iterative;
pub mod rates;
pub mod conditional;
pub mod window;
pub(crate) mod marked;
pub(crate) mod feedback;
pub(crate) mod cycle;
mod mixing;
pub(crate) mod rolling;
pub(crate) mod renewal;
pub(crate) mod sample;
pub(crate) mod parallel;

pub struct Outcome<S, const N: usize> {
    pub next: S,
    pub probability: f64,
    pub seconds: f64,
    pub rewards: [f64; N],
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    InvalidLaw,
    TooManyStates,
    NonUniqueOrIllConditioned,
    NonFiniteRate,
}

#[derive(Debug)]
pub struct Solution<S, const N: usize> {
    pub probabilities: BTreeMap<S, f64>,
    pub mean_seconds: f64,
    pub rates: [f64; N],
}

// Keep the direct dense reference for small controls.
const DENSE_LIMIT: usize = 128;
const LIMIT: usize = 16384;
const TOL: f64 = 1e-12;

/// Compile all positive-probability rows reachable from origin and solve
/// pi P = pi, sum(pi) = 1. Periodic chains are allowed. Multiple closed
/// classes require a separate calculation of absorption probabilities.
pub fn stationary<S: Ord + Copy, const N: usize>(
    origin: S,
    law: impl Fn(S) -> Vec<Outcome<S, N>>,
) -> Result<Solution<S, N>, Error> {
    let mut ids = BTreeMap::from([(origin, 0)]);
    let mut states = vec![origin];
    let mut rows = Vec::new();
    while rows.len() < states.len() {
        let row = law(states[rows.len()]);
        let mut total = 0.;
        for edge in &row {
            let p = edge.probability;
            if !(0. ..=1.).contains(&p)
                || !edge.seconds.is_finite()
                || edge.seconds <= 0.
                || edge.rewards.iter().any(|r| !r.is_finite())
            {
                return Err(Error::InvalidLaw);
            }
            total += p;
            if p > 0. {
                ids.entry(edge.next).or_insert_with(|| {
                    states.push(edge.next);
                    states.len() - 1
                });
                if states.len() > LIMIT {
                    return Err(Error::TooManyStates);
                }
            }
        }
        if (total - 1.).abs() > TOL {
            return Err(Error::InvalidLaw);
        }
        rows.push(row);
    }

    let n = states.len();
    let edges = rows.iter().enumerate().flat_map(|(i, row)| {
        let ids = &ids;
        row.iter()
            .filter(|e| e.probability > 0.)
            .map(move |e| (i, ids[&e.next], e.probability))
    });
    let pi = if n > DENSE_LIMIT {
        sparse::solve(n, edges)?
    } else {
        dense(n, edges)?
    };
    let mut incoming = vec![0.; n];
    let mut mean_seconds = 0.;
    let mut rates = [0.; N];
    for (row, &mass) in rows.iter().zip(&pi) {
        for edge in row.iter().filter(|e| e.probability > 0.) {
            let joint = mass * edge.probability;
            incoming[ids[&edge.next]] += joint;
            mean_seconds += joint * edge.seconds;
            for (sum, reward) in rates.iter_mut().zip(edge.rewards) {
                *sum += joint * reward;
            }
        }
    }
    if pi.iter().zip(incoming).any(|(a, b)| (a - b).abs() > TOL)
        || (pi.iter().sum::<f64>() - 1.).abs() > TOL
    {
        return Err(Error::NonUniqueOrIllConditioned);
    }
    for rate in &mut rates {
        *rate /= mean_seconds;
    }
    if !mean_seconds.is_finite() || mean_seconds <= 0. || rates.iter().any(|v| !v.is_finite()) {
        return Err(Error::NonFiniteRate);
    }
    Ok(Solution {
        probabilities: states.into_iter().zip(pi).collect(),
        mean_seconds,
        rates,
    })
}

fn dense(n: usize, edges: impl Iterator<Item = (usize, usize, f64)>) -> Result<Vec<f64>, Error> {
    let mut balance = vec![vec![0.; n + 1]; n];
    for (i, j, p) in edges {
        if i != j {
            balance[j][i] += p;
            balance[i][i] -= p;
        }
    }
    balance[n - 1].fill(1.);
    solve(balance)
}

fn solve(mut a: Vec<Vec<f64>>) -> Result<Vec<f64>, Error> {
    let n = a.len();
    for col in 0..n {
        let pivot = (col..n)
            .max_by(|&i, &j| a[i][col].abs().total_cmp(&a[j][col].abs()))
            .unwrap();
        a.swap(pivot, col);
        let (top, below) = a.split_at_mut(col + 1);
        let row = &top[col];
        if row[col].abs() < f64::EPSILON * n as f64 {
            return Err(Error::NonUniqueOrIllConditioned);
        }
        for other in below {
            let ratio = other[col] / row[col];
            for j in col + 1..=n {
                other[j] -= ratio * row[j];
            }
        }
    }
    let mut pi = vec![0.; n];
    for i in (0..n).rev() {
        let rest = (i + 1..n).map(|j| pi[j] * a[i][j]).sum::<f64>();
        let x = (a[i][n] - rest) / a[i][i];
        if !(-TOL..=1. + TOL).contains(&x) {
            return Err(Error::NonUniqueOrIllConditioned);
        }
        pi[i] = x.clamp(0., 1.);
    }
    Ok(pi)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn edge(next: usize, probability: f64, seconds: f64, damage: f64) -> Outcome<usize, 1> {
        Outcome {
            next,
            probability,
            seconds,
            rewards: [damage],
        }
    }
    #[test]
    fn rates_weight_correlated_damage_and_duration() {
        let result = stationary(0, |s| match s {
            0 => vec![edge(1, 0.25, 2., 40.), edge(0, 0.75, 1., 0.)],
            _ => vec![edge(0, 0.5, 4., 100.), edge(1, 0.5, 3., 80.)],
        })
        .unwrap();
        // p0/4 = p1/2. Over three mean transitions we earn 110 in 6 seconds.
        assert!((result.probabilities[&0] - 2. / 3.).abs() < 1e-12);
        assert!((result.mean_seconds - 2.).abs() < 1e-12);
        assert!((result.rates[0] - 110. / 6.).abs() < 1e-12);
    }
    #[test]
    fn handles_transient_and_periodic_states_without_a_burn_in() {
        let r = stationary(0, |s| match s {
            0 => vec![edge(1, 1., 1., 9999.), edge(3, 0., 1., 0.)],
            1 => vec![edge(2, 1., 2., 60.)],
            _ => vec![edge(1, 1., 1., 0.)],
        })
        .unwrap();
        assert_eq!(
            r.probabilities,
            BTreeMap::from([(0, 0.), (1, 0.5), (2, 0.5)])
        );
        assert_eq!(r.rates, [20.]);
    }
    #[test]
    fn refuses_ambiguous_or_unbounded_laws() {
        let fork = stationary(0, |s| {
            if s == 0 {
                vec![edge(1, 0.3, 1., 1.), edge(2, 0.7, 1., 1.)]
            } else {
                vec![edge(s, 1., 1., 1.)]
            }
        });
        assert_eq!(fork.unwrap_err(), Error::NonUniqueOrIllConditioned);
        assert_eq!(
            stationary(0, |s| vec![edge(s + 1, 1., 1., 1.)]).unwrap_err(),
            Error::TooManyStates
        );
    }
    #[test]
    fn sparse_and_dense_agree_with_duplicate_edges_and_transient_states() {
        let n = 90;
        let mut edges = vec![(0, 1, 1.)];
        for i in 1..n {
            let next = 1 + i % (n - 1);
            let other = 1 + (7 * i + 2) % (n - 1);
            edges.extend([(i, next, 0.3), (i, next, 0.1), (i, i, 0.1), (i, other, 0.5)]);
        }
        let reference = dense(n, edges.iter().copied()).unwrap();
        let sparse = sparse::solve(n, edges.into_iter()).unwrap();
        for (x, y) in reference.iter().zip(sparse) {
            assert!((x - y).abs() < 1e-12);
        }
    }

    #[test]
    fn sparse_periodic_chain_has_exact_rates_and_excludes_the_opening() {
        let result = stationary(0, |s| {
            if s == 0 {
                vec![edge(1, 1., 1., 9999.)]
            } else {
                vec![edge(
                    1 + s % 2048,
                    1.,
                    if s % 2 == 0 { 1. } else { 3. },
                    14.,
                )]
            }
        })
        .unwrap();
        assert_eq!(result.probabilities.len(), 2049);
        assert_eq!(result.probabilities[&0], 0.);
        assert_eq!(result.rates, [7.]);
    }

    #[test]
    fn sparse_elimination_does_not_mix_closed_classes() {
        let edges = (0..200).flat_map(|s| [(s, 200, 0.4), (s, 201, 0.6)]);
        assert_eq!(
            sparse::solve(202, edges).unwrap_err(),
            Error::NonUniqueOrIllConditioned
        );
    }

    #[test]
    fn refuses_invalid_rows() {
        for (p, t, d) in [
            (0.8, 1., 0.),
            (f64::NAN, 1., 0.),
            (1., 0., 1.),
            (1., 1., f64::INFINITY),
        ] {
            assert_eq!(
                stationary(0, |_| vec![edge(0, p, t, d)]).unwrap_err(),
                Error::InvalidLaw
            );
        }
    }
}
