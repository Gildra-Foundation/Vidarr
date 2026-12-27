//! Finite count distributions over a stationary joint chain. Write its
//! transition as F + S for misses and successes. Tail k of the count over
//! a window of width m satisfies V(k,m) = F^T V(k,m-1) + S^T V(k-1,m-1).
//! V(0,m) is the joint stationary law. Each successful row resets the
//! counter, so only a scalar per base row is needed between tail orders.
//! The width is an algebraic degree, not a sampled history or fight length.
use super::{conditional::Joint, Error};

/// Joint mass at each base row for at least 1..=C prior successes, and
/// its intersection with a success on the current decision.
#[derive(Clone, Copy, Debug)]
pub struct Tails<const C: usize> {
    pub mass: [f64; C],
    pub hit: [f64; C],
}

impl<const K: usize> Joint<'_, K> {
    pub fn successes(&self) -> Vec<f64> {
        self.mass
            .iter()
            .zip(&self.laws)
            .map(|(x, q)| x.iter().zip(q.chance).map(|(p, h)| p * h).sum())
            .collect()
    }

    /// Each request (m, extra) counts all successes in the previous m
    /// decisions. If extra is true, also count the preceding decision
    /// only for rows marked delayed. This permits an exact partial window
    /// when a subset of abilities hits later within the decision interval.
    pub fn tails<const C: usize>(
        &self,
        delayed: &[bool],
        requests: &[(usize, bool)],
    ) -> Result<Vec<Vec<Tails<C>>>, Error> {
        let n = self.mass.len();
        if delayed.len() != n || requests.is_empty() || C == 0 {
            return Err(Error::InvalidLaw);
        }
        let max = requests.iter().map(|q| q.0).max().unwrap();
        // Hard failure rather than a partial or truncated count law.
        let width = (max as u128 + 1) + 2 * K as u128 + 2 * C as u128 * requests.len() as u128;
        if max > 4096 || width * n as u128 > 90_000_000 {
            return Err(Error::TooManyStates);
        }
        let hits = self.successes();
        let mut results = vec![
            vec![
                Tails {
                    mass: [0.; C],
                    hit: [0.; C]
                };
                n
            ];
            requests.len()
        ];
        let mut source = vec![[0.; K]; n];
        let mut target = vec![[0.; K]; n];
        for extra in [false, true] {
            let Some(limit) = requests.iter().filter(|q| q.1 == extra).map(|q| q.0).max() else {
                continue;
            };
            let mut success = vec![hits.clone(); limit + 1];
            for k in 0..C.min(limit + usize::from(extra)) {
                target.fill([0.; K]);
                if extra && k == 0 {
                    for &(i, j, p) in self.edges {
                        let i = i as usize;
                        if delayed[i] {
                            target[j as usize][self.laws[i].reset as usize] += p * hits[i];
                        }
                    }
                }
                for m in 0..=limit {
                    // For a fixed k, overwrite the previous order's reset
                    // masses after using them in the matrix product.
                    let out_index = requests
                        .iter()
                        .enumerate()
                        .filter(|(_, r)| **r == (m, extra))
                        .map(|(i, _)| i)
                        .collect::<Vec<_>>();
                    for (i, ((x, y), q)) in target
                        .iter()
                        .zip(source.iter_mut())
                        .zip(&self.laws)
                        .enumerate()
                    {
                        let mut mass = 0.;
                        let mut hit = 0.;
                        y.fill(0.);
                        for c in 0..K {
                            let w = x[c] * q.chance[c];
                            y[q.miss[c] as usize] += x[c] - w;
                            mass += x[c];
                            hit += w;
                        }
                        y[q.reset as usize] += success[m][i];
                        success[m][i] = hit;
                        for &r in &out_index {
                            results[r][i].mass[k] = mass;
                            results[r][i].hit[k] = hit;
                        }
                    }
                    if m < limit {
                        target.fill([0.; K]);
                        for &(i, j, p) in self.edges {
                            let (from, to) = (&source[i as usize], &mut target[j as usize]);
                            for c in 0..K {
                                to[c] += from[c] * p;
                            }
                        }
                    }
                }
            }
        }
        for rows in &results {
            for ((r, x), &hit) in rows.iter().zip(&self.mass).zip(&hits) {
                let (mut prev, mut both) = (x.iter().sum::<f64>(), hit);
                for (&m, &h) in r.mass.iter().zip(&r.hit) {
                    if !(h >= 0.
                        && h <= m + 1e-12
                        && m <= prev + 1e-12
                        && h <= both + 1e-12
                        && both - h <= prev - m + 1e-12)
                    {
                        return Err(Error::InvalidLaw);
                    }
                    (prev, both) = (m, h);
                }
            }
        }
        Ok(results)
    }
}

#[cfg(test)]
mod tests {
    use crate::markov::{conditional::Kernel, rates, Error, Outcome};

    #[test]
    fn exact_binomial_counts_and_delayed_boundary() {
        let b = rates::balance(0, |i| {
            Ok::<_, Error>(vec![Outcome {
                next: 1 - i,
                probability: 1.,
                seconds: 1.,
                rewards: [1.],
            }])
        })
        .unwrap();
        let k = [Kernel {
            chance: [0.5],
            miss: [0],
            reset: 0,
        }];
        let joint = b.joint(&k, |_| Ok::<_, Error>((0, 0.))).unwrap();
        let v = joint
            .tails::<4>(
                &[false, true],
                &[(2, false), (2, true), (0, false), (0, true), (2, true)],
            )
            .unwrap();
        // Stationary row masses are one half. Only row 0 is preceded
        // by a delayed opportunity at lag three.
        assert_eq!(v[0][0].mass, [0.375, 0.125, 0., 0.]);
        assert_eq!(v[1][1].mass, v[0][0].mass);
        assert_eq!(v[1][0].mass, [0.4375, 0.25, 0.0625, 0.]);
        assert_eq!(v[4][0].hit, [0.21875, 0.125, 0.03125, 0.]);
        assert_eq!(v[2][0].mass, [0.; 4]);
        assert_eq!(v[3][0].mass, [0.25, 0., 0., 0.]);
        assert_eq!(v[3][1].mass, [0.; 4]);
        assert!(joint
            .tails::<4>(&[false, true], &[(usize::MAX, true)])
            .is_err());
    }

    #[test]
    fn resets_couple_recent_counts_to_the_current_hazard() {
        // After a success the next chance is 1/2. A failure guarantees
        // success. At stationarity the two counter masses are 2/3 and 1/3.
        let b = rates::balance(0, |_| {
            Ok::<_, Error>(vec![Outcome {
                next: 0,
                probability: 1.,
                seconds: 1.,
                rewards: [1.],
            }])
        })
        .unwrap();
        let k = [Kernel {
            chance: [0.5, 1.],
            miss: [1, 0],
            reset: 0,
        }];
        let joint = b.joint(&k, |_| Ok::<_, Error>((0, 0.))).unwrap();
        let values = joint
            .tails::<3>(&[false], &[(1, false), (2, false)])
            .unwrap();
        let close = |a: f64, b: f64| assert!((a - b).abs() < 2e-12);
        close(values[0][0].mass[0], 2. / 3.);
        close(values[0][0].hit[0], 1. / 3.);
        close(values[1][0].mass[0], 1.);
        close(values[1][0].mass[1], 1. / 3.);
        close(values[1][0].hit[0], 2. / 3.);
        close(values[1][0].hit[1], 1. / 6.);
    }
}
