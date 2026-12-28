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
        // After the most recent success the counter starts at a reset.
        // Order counters by the minimum number of misses from any reset.
        // Tail k+1 in m decisions can have at most m-k-1 such misses.
        // The bound uses the union of all kernels, never a mass threshold.
        let mut laws = self.laws.clone();
        laws.sort_unstable_by_key(|&q| std::ptr::from_ref(q));
        laws.dedup_by(|a, b| std::ptr::eq(*a, *b));
        let mut possible = [false; K];
        for q in &laws {
            possible[q.reset as usize] = true;
        }
        let mut columns = Vec::with_capacity(K);
        let mut rank = [usize::MAX; K];
        let mut widths = vec![0];
        for _ in 0..=max {
            let first = columns.len();
            for c in 0..K {
                if possible[c] && rank[c] == usize::MAX {
                    rank[c] = columns.len();
                    columns.push(c);
                }
            }
            widths.push(columns.len());
            for &c in &columns[first..] {
                for q in &laws {
                    possible[q.miss[c] as usize] = true;
                }
            }
        }
        let mut target = vec![0.; columns.len() * n];
        let mut source = vec![0.; columns.len() * n];
        let mut success = vec![0.; n * (max + 1)];
        let mut out_index = Vec::with_capacity(requests.len());
        for extra in [false, true] {
            let Some(limit) = requests.iter().filter(|q| q.1 == extra).map(|q| q.0).max() else {
                continue;
            };
            for row in success.chunks_exact_mut(n).take(limit + 1) {
                row.copy_from_slice(&hits);
            }
            for k in 0..C.min(limit + usize::from(extra)) {
                if extra && k == 0 {
                    let width = widths[1];
                    target[..width * n].fill(0.);
                    for &(i, j, p) in self.edges {
                        let i = i as usize;
                        if delayed[i] {
                            target[j as usize * width + rank[self.laws[i].reset as usize]] +=
                                p * hits[i];
                        }
                    }
                }
                let extra_count = usize::from(extra);
                for m in k.saturating_sub(extra_count)..=limit {
                    let depth = m + extra_count - k;
                    let width = widths[depth];
                    let next_width = if m < limit { widths[depth + 1] } else { 0 };
                    // For a fixed k, overwrite the previous order's reset
                    // masses after using them in the matrix product.
                    out_index.clear();
                    out_index.extend(
                        requests
                            .iter()
                            .enumerate()
                            .filter(|(_, r)| **r == (m, extra))
                            .map(|(i, _)| i),
                    );
                    let current = &mut success[m * n..(m + 1) * n];
                    source[..n * next_width].fill(0.);
                    for (i, &q) in self.laws.iter().enumerate() {
                        let x = &target[i * width..(i + 1) * width];
                        let y = &mut source[i * next_width..(i + 1) * next_width];
                        let mut mass = 0.;
                        let mut hit = 0.;
                        for (&v, &c) in x.iter().zip(&columns) {
                            let w = v * q.chance[c];
                            if next_width > 0 {
                                y[rank[q.miss[c] as usize]] += v - w;
                            }
                            mass += v;
                            hit += w;
                        }
                        if next_width > 0 {
                            y[rank[q.reset as usize]] += current[i];
                        }
                        current[i] = hit;
                        for &r in &out_index {
                            results[r][i].mass[k] = mass;
                            results[r][i].hit[k] = hit;
                        }
                    }
                    if m < limit {
                        target[..n * next_width].fill(0.);
                        for &(i, j, p) in self.edges {
                            let a = i as usize * next_width;
                            let b = j as usize * next_width;
                            let from = &source[a..a + next_width];
                            let to = &mut target[b..b + next_width];
                            for (v, w) in to.iter_mut().zip(from) {
                                *v += w * p;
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
    fn separated_resets_and_sparse_misses_match_the_count_polynomial() {
        let b = rates::balance(0usize, |i| {
            Ok::<_, Error>(vec![Outcome {
                next: 1 - i,
                probability: 1.,
                seconds: 1.,
                rewards: [1.],
            }])
        })
        .unwrap();
        let kernels = [
            Kernel {
                chance: [0.25; 6],
                miss: [0, 4, 2, 1, 0, 3],
                reset: 5,
            },
            Kernel {
                chance: [0.5; 6],
                miss: [4, 0, 2, 3, 5, 0],
                reset: 1,
            },
        ];
        let joint = b.joint(&kernels, |i| Ok::<_, Error>((i, 0.))).unwrap();
        let values = joint
            .tails::<5>(&[true, false], &[(2, false), (2, true), (4, false)])
            .unwrap();
        // Alternating base rows have mass 1/2. For two decisions the
        // generating polynomial is (3+z)(1+z)/8. Only row 1 has a delayed
        // third opportunity with probability 1/4. Four use the square.
        let expected = [
            [5., 1., 0., 0., 0.],
            [23., 8., 1., 0., 0.],
            [55., 31., 9., 1., 0.],
        ];
        for (index, denominators) in [[16., 16.], [16., 64.], [128., 128.]].iter().enumerate() {
            for (row, &denominator) in denominators.iter().enumerate() {
                let expected = expected[if index == 1 && row == 0 { 0 } else { index }];
                for (k, &count) in expected.iter().enumerate() {
                    let mass = count / denominator;
                    assert!((values[index][row].mass[k] - mass).abs() < 1e-12);
                    assert!(
                        (values[index][row].hit[k] - mass * kernels[row].chance[0]).abs() < 1e-12
                    );
                }
            }
        }
    }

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
