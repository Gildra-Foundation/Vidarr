//! Markov projection for feedback from a success counter. The primary
//! state i retains both conditional transition rows P0 and P1. A success
//! advances a modulo-L counter; wrapping selects P1 and all other outcomes
//! select P0. The opportunity law can depend on the primary state.
//!
//! Close the joint distribution as X(i,c) = x(i) Z(g(i),c) / x(g(i)).
//! This is exact for singleton groups. Sharing a group approximates only
//! the conditional counter distribution within that group. The resulting
//! two marginal balance equations are nonlinear. Their residuals measure
//! convergence of the projection, not its error versus an expanded chain.
use super::{
    conditional::Kernel,
    rates::{Rates, Rewards, MAX_LINKS, MAX_STATES},
    Error, Outcome,
};
use std::collections::HashMap;
use std::hash::{BuildHasherDefault, DefaultHasher, Hash};

type Index<S> = HashMap<S, u32, BuildHasherDefault<DefaultHasher>>;
const MAX_GROUPS: usize = 256;
const TOL: f64 = 2e-12;

pub(crate) struct Projected<G, const N: usize> {
    pub rates: Rates<N>,
    pub mean_seconds: f64,
    pub forced_per_second: f64,
    /// Group labels repeated in the same order as the joint counter cells.
    pub labels: Vec<G>,
    pub mass: Vec<f64>,
    pub hits: Vec<f64>,
    /// Marked chain for observables of success windows.
    pub edges: Vec<(u32, u32, f64, bool)>,
}
#[derive(Clone, Copy, Default)]
struct Row {
    group: u32,
    start: [u32; 3],
    rewards: [u32; 2],
}
struct Link {
    to: u32,
    group: u32,
    p: f64,
}
struct Graph<G, const K: usize, const N: usize> {
    rows: Vec<Row>,
    edges: Vec<Link>,
    groups: Vec<(G, Kernel<K>)>,
    rewards: Vec<(f64, [f64; N])>,
}

pub(crate) fn project<const L: usize, const K: usize, const N: usize, S, G, E>(
    origin: S,
    kernels: &[Kernel<K>],
    label: impl Fn(S) -> Result<(G, usize), E>,
    law: impl Fn(S, bool) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<Projected<G, N>, E>
where
    S: Eq + Hash + Copy,
    G: Eq + Hash + Copy,
    E: From<Error>,
{
    if L == 0
        || K == 0
        || K > 256
        || L > 32
        || kernels.iter().any(|q| {
            q.reset as usize >= K
                || q.miss.iter().any(|&v| v as usize >= K)
                || q.chance.iter().any(|p| !(0. ..=1.).contains(p))
        })
    {
        return Err(Error::InvalidLaw.into());
    }
    let mut ids = Index::default();
    let mut buckets = Index::default();
    let mut store = Rewards::default();
    let mut states = vec![origin];
    ids.insert(origin, 0);
    let mut rows = Vec::new();
    let mut edges: Vec<Link> = Vec::new();
    let mut groups = Vec::new();
    while rows.len() < states.len() {
        let s = states[rows.len()];
        let (key, k) = label(s)?;
        let q = kernels.get(k).ok_or(Error::InvalidLaw)?;
        let group = *buckets.entry((key, k)).or_insert_with(|| {
            groups.push((key, *q));
            (groups.len() - 1) as u32
        });
        if groups.len() > MAX_GROUPS {
            return Err(Error::TooManyStates.into());
        }
        let mut row = Row {
            group,
            ..Default::default()
        };
        let wrap = q.chance.iter().any(|&h| h > 0.);
        for mode in 0..=usize::from(wrap) {
            let first = edges.len();
            row.start[mode] = first as u32;
            row.rewards[mode] = store.row::<_, E>(law(s, mode != 0)?, |next, p| {
                let j = *ids.entry(next).or_insert_with(|| {
                    states.push(next);
                    (states.len() - 1) as u32
                });
                if let Some(old) = edges[first..].iter_mut().find(|e| e.to == j) {
                    old.p += p;
                } else {
                    edges.push(Link { to: j, group: 0, p });
                    if states.len() > MAX_STATES || edges.len() > MAX_LINKS {
                        return Err(Error::TooManyStates.into());
                    }
                }
                Ok(())
            })?;
        }
        if !wrap {
            row.start[1] = edges.len() as u32;
        }
        row.start[2] = edges.len() as u32;
        rows.push(row);
    }
    drop((ids, states, store.known));
    for e in &mut edges {
        e.group = rows[e.to as usize].group;
    }
    let graph = Graph {
        rows,
        edges,
        groups,
        rewards: store.values,
    };
    Ok(graph.balance::<L>()?)
}

/// Constrained residual extrapolation (Anderson mixing) of the coupled
/// balance equations. Compute coefficients from the smaller joint marginal,
/// then apply them to both distributions. This is only a solver step; the
/// full unmodified marginal equations determine acceptance on every pass.
const DEPTH: usize = 6;
struct Candidate {
    diff: Vec<f64>,
    x: Vec<f64>,
    z: Vec<f64>,
}

fn weights(history: &[Candidate]) -> Option<[f64; DEPTH]> {
    // Solve min ||sum a_i r_i||^2 with sum a_i=1. A relative diagonal
    // regularizer keeps nearly parallel residuals from dominating.
    let n = history.len();
    let mut gram = [[0.; DEPTH]; DEPTH];
    let mut trace = 0.;
    for i in 0..n {
        for j in 0..=i {
            gram[i][j] = history[i]
                .diff
                .iter()
                .zip(&history[j].diff)
                .map(|(x, y)| x * y)
                .sum();
        }
        trace += gram[i][i];
    }
    let mut a = [0.; DEPTH];
    for i in 0..n {
        for j in 0..=i {
            let v = gram[i][j] - (0..j).map(|k| gram[i][k] * gram[j][k]).sum::<f64>();
            gram[i][j] = if i == j {
                (v + trace * 1e-12).sqrt()
            } else {
                v / gram[j][j]
            };
        }
        a[i] = (1. - (0..i).map(|j| gram[i][j] * a[j]).sum::<f64>()) / gram[i][i];
    }
    for i in (0..n).rev() {
        a[i] = (a[i] - (i + 1..n).map(|j| gram[j][i] * a[j]).sum::<f64>()) / gram[i][i];
    }
    let total = a.iter().sum::<f64>();
    for v in &mut a {
        *v /= total;
        if !v.is_finite() || v.abs() > 32. {
            return None;
        }
    }
    Some(a)
}
fn accelerate(
    history: &mut Vec<Candidate>,
    x: &mut [f64],
    z: &mut [f64],
    y: &[f64],
    next: &[f64],
    rows: &[Row],
    stride: usize,
) {
    if history.len() == DEPTH {
        history.remove(0);
    }
    let diff = z.iter().zip(next).map(|(a, b)| b - a).collect();
    let smooth = |a: &[f64], b: &[f64]| {
        a.iter()
            .zip(b)
            .map(|(x, y)| 0.25 * x + 0.75 * y)
            .collect::<Vec<_>>()
    };
    history.push(Candidate {
        diff,
        x: smooth(x, y),
        z: smooth(z, next),
    });
    let Some(a) = weights(history) else {
        x.copy_from_slice(&history.last().unwrap().x);
        z.copy_from_slice(&history.last().unwrap().z);
        history.clear();
        return;
    };
    x.fill(0.);
    z.fill(0.);
    for (r, w) in history.iter().zip(a) {
        for (out, v) in x.iter_mut().zip(&r.x) {
            *out += w * v;
        }
        for (out, v) in z.iter_mut().zip(&r.z) {
            *out += w * v;
        }
    }
    // Project the extrapolated guess into the feasible region. Every
    // transition is still present in the next residual evaluation.
    let mut total = 0.;
    for v in x.iter_mut() {
        *v = v.max(0.);
        total += *v;
    }
    let mut marginal = vec![0.; z.len() / stride];
    for (r, v) in rows.iter().zip(x) {
        *v /= total;
        marginal[r.group as usize] += *v;
    }
    for (p, v) in marginal.into_iter().zip(z.chunks_exact_mut(stride)) {
        let mut sum = 0.;
        for w in v.iter_mut() {
            *w = w.max(0.);
            sum += *w;
        }
        if sum > 0. {
            for w in v {
                *w *= p / sum;
            }
        } else {
            v[0] = p;
        }
    }
}
impl<G: Copy, const K: usize, const N: usize> Graph<G, K, N> {
    fn balance<const L: usize>(&self) -> Result<Projected<G, N>, Error> {
        let n = self.rows.len();
        let m = self.groups.len();
        let stride = K * L;
        let mut x = vec![1. / n as f64; n];
        let mut y = vec![0.; n];
        let mut z = vec![0.; m * stride];
        let mut next = z.clone();
        let mut forced = vec![0.; m];
        let mut block = vec![0.; m * m * 2];
        for (i, r) in self.rows.iter().enumerate() {
            for t in 0..L {
                z[r.group as usize * stride + t * K] += x[i] / L as f64;
            }
        }
        let mut history = Vec::new();
        for _ in 0..1024 {
            block.fill(0.);
            y.fill(0.);
            next.fill(0.);
            for (g, (_, q)) in self.groups.iter().enumerate() {
                let v = &z[g * stride..(g + 1) * stride];
                let total = v.iter().sum::<f64>();
                let wrap = v[stride - K..]
                    .iter()
                    .zip(&q.chance)
                    .map(|(p, h)| p * h)
                    .sum::<f64>();
                forced[g] = if total > 0. {
                    (wrap / total).min(1.)
                } else {
                    0.
                };
            }
            // One matrix product updates the full primary marginal and
            // both conditional block flows. Zero-mass rows carry no flow.
            for (r, &mass) in self.rows.iter().zip(&x) {
                if mass == 0. {
                    continue;
                }
                let g = r.group as usize;
                let chance = forced[g];
                for (mode, w) in [1. - chance, chance].into_iter().enumerate() {
                    let b = &mut block[(g * 2 + mode) * m..(g * 2 + mode + 1) * m];
                    for e in &self.edges[r.start[mode] as usize..r.start[mode + 1] as usize] {
                        let f = e.p * mass;
                        y[e.to as usize] += f * w;
                        b[e.group as usize] += f;
                    }
                }
            }
            // Each block row integrates P(mode) against x(i|g). A reset
            // is marked even when the modulo counter does not wrap.
            for (g, (_, q)) in self.groups.iter().enumerate() {
                let v = &z[g * stride..(g + 1) * stride];
                let mut ordinary = [[0.; K]; L];
                let mut wrap = 0.;
                for t in 0..L {
                    let mut hit = 0.;
                    for c in 0..K {
                        let p = v[t * K + c];
                        let h = p * q.chance[c];
                        ordinary[t][q.miss[c] as usize] += p - h;
                        hit += h;
                    }
                    if t + 1 == L {
                        wrap = hit;
                    } else {
                        ordinary[t + 1][q.reset as usize] += hit;
                    }
                }
                for mode in 0..2 {
                    let b = &mut block[(g * 2 + mode) * m..(g * 2 + mode + 1) * m];
                    let total = b.iter().sum::<f64>();
                    if total == 0. {
                        continue;
                    }
                    for (j, p) in b.iter_mut().enumerate() {
                        if *p == 0. {
                            continue;
                        }
                        *p /= total;
                        if mode == 1 {
                            next[j * stride + q.reset as usize] += wrap * *p;
                        } else {
                            let to = &mut next[j * stride..(j + 1) * stride];
                            for (a, w) in to.iter_mut().zip(ordinary.iter().flatten()) {
                                *a += w * *p;
                            }
                        }
                    }
                }
            }
            let residual = x
                .iter()
                .chain(&z)
                .zip(y.iter().chain(&next))
                .map(|(a, b)| (a - b).abs())
                .sum::<f64>();
            if residual < TOL {
                return self.finish::<L>(&x, z, &block, &forced, residual);
            }
            if !residual.is_finite() {
                break;
            }
            accelerate(&mut history, &mut x, &mut z, &y, &next, &self.rows, stride);
        }
        Err(Error::NonUniqueOrIllConditioned)
    }

    fn finish<const L: usize>(
        &self,
        x: &[f64],
        mass: Vec<f64>,
        block: &[f64],
        forced: &[f64],
        residual: f64,
    ) -> Result<Projected<G, N>, Error> {
        let m = self.groups.len();
        let stride = K * L;
        let mut means = [0.; N];
        let mut seconds = 0.;
        let mut marginal = vec![0.; m];
        for (r, &pi) in self.rows.iter().zip(x) {
            let g = r.group as usize;
            marginal[g] += pi;
            for (mode, w) in [1. - forced[g], forced[g]].into_iter().enumerate() {
                let (dt, rewards) = &self.rewards[r.rewards[mode] as usize];
                seconds += pi * w * dt;
                for (a, v) in means.iter_mut().zip(rewards) {
                    *a += pi * w * v;
                }
            }
        }
        let gap = marginal
            .iter()
            .zip(mass.chunks_exact(stride))
            .map(|(a, b)| (a - b.iter().sum::<f64>()).abs())
            .sum::<f64>();
        if gap > 1e-10
            || (x.iter().sum::<f64>() - 1.).abs() > 1e-10
            || mass.iter().chain(x).any(|p| !p.is_finite() || *p < 0.)
        {
            return Err(Error::NonUniqueOrIllConditioned);
        }
        let forced_per_second =
            marginal.iter().zip(forced).map(|(a, b)| a * b).sum::<f64>() / seconds;
        let per_second = means.map(|v| v / seconds);
        if seconds <= 0. || !seconds.is_finite() || per_second.iter().any(|v| !v.is_finite()) {
            return Err(Error::NonFiniteRate);
        }
        let mut edges = Vec::new();
        let mut labels = Vec::with_capacity(mass.len());
        let mut hits = Vec::with_capacity(mass.len());
        for (g, (key, q)) in self.groups.iter().enumerate() {
            for t in 0..L {
                for c in 0..K {
                    let i = labels.len();
                    labels.push(*key);
                    hits.push(mass[i] * q.chance[c]);
                    if marginal[g] == 0. {
                        edges.push((i as u32, i as u32, 1., false));
                        continue;
                    }
                    for (hit, h, to) in [
                        (false, 1. - q.chance[c], t * K + q.miss[c] as usize),
                        (true, q.chance[c], ((t + 1) % L) * K + q.reset as usize),
                    ] {
                        if h == 0. {
                            continue;
                        }
                        let mode = usize::from(hit && t + 1 == L);
                        let b = &block[(g * 2 + mode) * m..(g * 2 + mode + 1) * m];
                        for (j, p) in b.iter().enumerate() {
                            if *p > 0. {
                                if edges.len() >= MAX_LINKS {
                                    return Err(Error::TooManyStates);
                                }
                                edges.push((i as u32, (j * stride + to) as u32, h * p, hit));
                            }
                        }
                    }
                }
            }
        }
        let p = hits.iter().sum::<f64>() / seconds;
        if !(p > 0.) || (p / L as f64 - forced_per_second).abs() > 1e-10 {
            return Err(Error::NonUniqueOrIllConditioned);
        }
        Ok(Projected {
            rates: Rates {
                states: x.len(),
                transitions: self.edges.len(),
                per_second,
                residual: residual.max(gap),
            },
            mean_seconds: seconds,
            forced_per_second,
            labels,
            mass,
            hits,
            edges,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::markov::{marked, stationary};
    fn kernels() -> [Kernel<2>; 2] {
        [0.2, 0.65].map(|p| Kernel {
            chance: [p, 1.],
            reset: 0,
            miss: [1, 0],
        })
    }
    fn law(i: usize, wrap: bool) -> Result<Vec<Outcome<usize, 2>>, Error> {
        let p = if wrap {
            0.95
        } else if i == 0 {
            0.3
        } else {
            0.5
        };
        Ok([(0, 1. - p), (1, p)]
            .map(|(next, probability)| Outcome {
                next,
                probability,
                seconds: 1. + i as f64,
                rewards: [next as f64, f64::from(wrap)],
            })
            .into_iter()
            .collect())
    }
    #[test]
    fn singleton_groups_match_the_full_three_factor_balance() {
        let q = kernels();
        let actual = project::<3, _, _, _, _, _>(0, &q, |i| Ok((i, i)), law).unwrap();
        let full = stationary((0, 0, 0), |(i, t, c): (usize, usize, usize)| {
            let h = q[i].chance[c];
            let mut row = Vec::new();
            for (hit, p) in [(true, h), (false, 1. - h)] {
                for e in law(i, hit && t == 2).unwrap() {
                    row.push(Outcome {
                        next: (e.next, (t + usize::from(hit)) % 3, if hit { 0 } else { 1 }),
                        probability: p * e.probability,
                        seconds: e.seconds,
                        rewards: e.rewards,
                    });
                }
            }
            row
        })
        .unwrap();
        for (x, y) in full.rates.iter().zip(actual.rates.per_second) {
            assert!((x - y).abs() < 1e-11);
        }
        assert!((actual.forced_per_second - full.rates[1]).abs() < 1e-11);
        assert!((actual.mean_seconds - full.mean_seconds).abs() < 1e-11);
        for (&(i, t, c), p) in &full.probabilities {
            let at = i * 6 + t * 2 + c;
            assert_eq!(actual.labels[at], i);
            assert!((actual.mass[at] - p).abs() < 1e-11);
            assert!((actual.hits[at] - p * q[i].chance[c]).abs() < 1e-11);
        }
        let counts =
            marked::tails::<2>(&actual.mass, &actual.edges, &[false; 12], &[(1, false)]).unwrap();
        let marked = counts[0].iter().map(|w| w.mass[0]).sum::<f64>();
        assert!((marked - actual.hits.iter().sum::<f64>()).abs() < 1e-11);
    }

    #[test]
    fn grouped_projection_retains_the_exact_success_to_wrap_ratio() {
        let q = kernels();
        let model = project::<3, _, _, _, _, _>(0, &q, |_| Ok(((), 0)), law).unwrap();
        // One accepted attempt per primary decision; mean attempts
        // per success = 1 + P(fail first attempt).
        assert!((model.forced_per_second * model.mean_seconds - 1. / (1.8 * 3.)).abs() < 1e-11);
        assert!((model.rates.per_second[1] - model.forced_per_second).abs() < 1e-11);
        assert_eq!(model.mass.len(), 6);
    }

    #[test]
    fn invalid_alternate_rows_fail_before_solving() {
        let q = kernels();
        assert!(matches!(
            project::<3, _, _, _, _, _>(
                0,
                &q,
                |i| Ok((i, i)),
                |i, w| if w { Ok(vec![]) } else { law(i, w) }
            ),
            Err(Error::InvalidLaw)
        ));
        assert!(matches!(
            project::<0, _, _, _, _, _>(0, &q, |i| Ok((i, i)), law),
            Err(Error::InvalidLaw)
        ));
    }
}
