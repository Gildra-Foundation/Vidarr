//! All contrasts are fixed before sampling. The paired null concerns the
//! difference in DPS, not the ratio to a random denominator. Every comparison
//! here has the same fixed duration on both sides and equal group counts.
use std::collections::{BTreeMap, BTreeSet};

type Edge = (usize, usize);

#[derive(Default)]
struct Spread {
    mean: f64,
    m2: f64,
}

#[derive(Default)]
pub(in crate::fury::rotation::hybrid) struct Differences {
    edges: Vec<(Edge, Spread)>,
    groups: usize,
}

pub(in crate::fury::rotation::hybrid) type Errors = BTreeMap<Edge, f64>;

impl Differences {
    /// Add the upper triangle of a single shortlist. Identical builds may
    /// occur under several market IDs and in several different shortlists.
    pub fn plan(ids: &[usize], edges: &mut BTreeSet<Edge>) {
        for (i, &a) in ids.iter().enumerate() {
            for &b in &ids[..i] {
                if a != b {
                    edges.insert((a.min(b), a.max(b)));
                }
            }
        }
    }

    pub fn new(size: usize, edges: BTreeSet<Edge>) -> Option<Self> {
        if edges.iter().any(|&(a, b)| a >= b || b >= size) {
            return None;
        }
        Some(Self {
            edges: edges
                .into_iter()
                .map(|edge| (edge, Spread::default()))
                .collect(),
            groups: 0,
        })
    }

    pub fn observe(&mut self, damage: &[f64]) {
        self.groups += 1;
        let n = self.groups as f64;
        for &mut ((a, b), ref mut spread) in &mut self.edges {
            let delta = damage[a] - damage[b];
            let diff = delta - spread.mean;
            spread.mean += diff / n;
            spread.m2 += diff * (delta - spread.mean);
        }
    }

    pub fn finish(self, groups: usize, seconds: f64) -> Option<Errors> {
        if self.groups != groups || groups < 2 || !seconds.is_finite() || seconds <= 0. {
            return None;
        }
        let n = groups as f64;
        self.edges
            .into_iter()
            .map(|(edge, s)| {
                let error = (s.m2 / (n * (n - 1.))).sqrt() / seconds;
                error.is_finite().then_some((edge, error))
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn edges_include_only_requested_pairs_once_and_reject_bad_endpoints() {
        let mut edges = BTreeSet::new();
        for ids in [&[2, 0, 1, 1][..], &[0, 2, 3], &[3, 3], &[]] {
            Differences::plan(ids, &mut edges);
        }
        assert_eq!(
            edges,
            BTreeSet::from([(0, 1), (0, 2), (0, 3), (1, 2), (2, 3)])
        );
        assert!(Differences::new(4, edges.clone()).is_some());
        assert!(Differences::new(3, edges).is_none());
        for invalid in [(0, 0), (2, 1), (9, 9)] {
            assert!(Differences::new(4, BTreeSet::from([invalid])).is_none());
        }
    }

    #[test]
    fn fixed_horizon_matches_two_pass_contrasts_even_with_shared_noise() {
        // Integer-valued deltas retain all low bits next to the shared noise.
        let mut state = 709627u64;
        let mut draw = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            state >> 32
        };
        for size in 2..=6 {
            for n in [2, 3, 7, 32, 175, 1024] {
                for seconds in [0.0625, 1., 120.] {
                    let mut edges = BTreeSet::new();
                    Differences::plan(&(0..size).collect::<Vec<_>>(), &mut edges);
                    let mut d = Differences::new(size, edges).unwrap();
                    let mut rows = Vec::new();
                    for _ in 0..n {
                        let noise = 1e14 + draw() as f64;
                        let row = (0..size)
                            .map(|id| {
                                noise
                                    + if id < 2 {
                                        id as f64
                                    } else {
                                        (draw() % 10000) as f64
                                    }
                            })
                            .collect::<Vec<_>>();
                        d.observe(&row);
                        rows.push(row);
                    }
                    let result = d.finish(n, seconds).unwrap();
                    assert_eq!(result.len(), size * (size - 1) / 2);
                    for ((a, b), se) in result {
                        let delta = rows
                            .iter()
                            .map(|r| (r[a] - r[b]) / seconds)
                            .collect::<Vec<_>>();
                        let mean = delta.iter().sum::<f64>() / (n as f64);
                        let ss = delta.iter().map(|x| (x - mean).powi(2)).sum::<f64>();
                        let expected = (ss / ((n - 1) * n) as f64).sqrt();
                        assert!((se - expected).abs() <= 1e-12 * expected.max(1.));
                        if (a, b) == (0, 1) {
                            assert_eq!(se, 0.);
                        }
                    }
                }
            }
        }
    }
    #[test]
    fn a_partial_or_nonfinite_sample_is_an_error() {
        let sample = |value, count| {
            let mut d = Differences::new(2, BTreeSet::from([(0, 1)])).unwrap();
            for _ in 0..count {
                d.observe(&[value, 2.]);
            }
            d
        };
        assert!(sample(1., 2).finish(3, 1.).is_none());
        assert!(sample(1., 1).finish(1, 1.).is_none());
        for x in [0., -1., f64::INFINITY, f64::NAN] {
            assert!(sample(1., 3).finish(3, x).is_none());
        }
        assert!(sample(f64::NAN, 2).finish(2, 1.).is_none());
    }
}
