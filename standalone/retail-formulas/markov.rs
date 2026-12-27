//! Finite Markov reward equations. The law is evaluated once per distinct
//! state. The unknowns are probabilities at decision boundaries, not at a
//! uniformly sampled time. Rewards can include damage, counts and buff seconds.
use std::collections::BTreeMap;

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

// Bound the dense factorization. A larger state space needs another solver,
// never truncation of the state law.
const LIMIT: usize = 128;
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
    let mut balance = vec![vec![0.; n + 1]; n];
    for (i, row) in rows.iter().enumerate() {
        for edge in row.iter().filter(|e| e.probability > 0.) {
            let j = ids[&edge.next];
            // Exclude self loops explicitly to preserve small exit rates.
            if i != j {
                balance[j][i] += edge.probability;
                balance[i][i] -= edge.probability;
            }
        }
    }
    balance[n - 1].fill(1.);
    let pi = solve(balance)?;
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
