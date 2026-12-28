//! Stationary balance on a sparse graph, with O(states + edges) storage.
//! Separate holding probabilities before solving for the stationary *flux*
//! on the jump chain. This avoids subtraction from one at almost-absorbing
//! states. The only iterations are linear solves on full probability vectors.

use super::Error::{self, InvalidLaw, NonUniqueOrIllConditioned as Singular};

const FLUX_TOL: f64 = 2e-14;
const MAX_RESTARTS: usize = 32;
const MAX_STEPS: usize = 64;

/// Outgoing CSR. Self edges are implicit in the escape probabilities.
/// 'weight' is conditional on leaving the source.
struct Graph {
    start: Vec<usize>,
    dest: Vec<u32>,
    weight: Vec<f64>,
    escape: Vec<f64>,
}

impl Graph {
    fn build(n: usize, edges: impl Iterator<Item = (usize, usize, f64)>) -> Result<Self, Error> {
        if n == 0 {
            return Err(InvalidLaw);
        }
        if n > u32::MAX as usize {
            return Err(Error::TooManyStates);
        }
        let mut entries: Vec<(u32, u32, f64)> = Vec::new();
        let mut last = vec![usize::MAX; n];
        let mut ordered = true;
        for (i, j, p) in edges {
            if i >= n || j >= n || !(p > 0. && p <= 1.) {
                return Err(InvalidLaw);
            }
            // Coalesce duplicate targets in contiguous rows. Interleaved
            // duplicates also work: their terms add in the CSR products.
            if let Some(e) = entries.get_mut(last[j]) {
                if e.0 as usize == i {
                    e.2 += p;
                    continue;
                }
            }
            let source = i as u32;
            ordered &= entries.last().is_none_or(|e| e.0 <= source);
            last[j] = entries.len();
            entries.push((source, j as u32, p));
        }
        drop(last);
        if !ordered {
            entries.sort_unstable_by_key(|e| e.0);
        }
        Self::from_rows(n, &entries)
    }

    /// The reward compiler already holds rows in source order. Borrow its
    /// entries and build the jump chain without a second full edge list.
    fn from_rows(n: usize, edges: &[(u32, u32, f64)]) -> Result<Self, Error> {
        if n == 0 {
            return Err(InvalidLaw);
        }
        if n > u32::MAX as usize {
            return Err(Error::TooManyStates);
        }
        let mut start = Vec::with_capacity(n + 1);
        let mut dest = Vec::with_capacity(edges.len());
        let mut weight = Vec::with_capacity(edges.len());
        let mut escape = Vec::with_capacity(n);
        let mut cursor = 0;
        for i in 0..n {
            let first = weight.len();
            start.push(first);
            let mut total = 0.;
            let mut leaving = 0.;
            while let Some(&(source, j, p)) = edges.get(cursor) {
                if source as usize != i {
                    break;
                }
                // A coalesced probability can round slightly above one.
                if j as usize >= n || !(p > 0. && p <= 1. + super::TOL) {
                    return Err(InvalidLaw);
                }
                cursor += 1;
                total += p;
                if source != j {
                    leaving += p;
                    dest.push(j);
                    weight.push(p);
                }
            }
            if (total - 1.).abs() > super::TOL {
                return Err(InvalidLaw);
            }
            escape.push(leaving);
            for p in &mut weight[first..] {
                *p /= leaving;
            }
        }
        if cursor != edges.len() {
            return Err(InvalidLaw);
        }
        start.push(weight.len());
        Ok(Self {
            start,
            dest,
            weight,
            escape,
        })
    }

    /// Iterative Tarjan traversal. When a component closes, any edge
    /// leaving it must point into an already completed component.
    fn recurrent(&self) -> Result<Vec<usize>, Error> {
        let n = self.escape.len();
        let mut index = vec![0; n];
        let mut low = vec![0; n];
        let mut pending = Vec::new();
        let mut frames = Vec::new();
        let mut recurrent = Vec::new();
        let mut count = 0;
        for root in 0..n {
            if index[root] != 0 {
                continue;
            }
            frames.push((root, self.start[root]));
            while let Some(&mut (v, ref mut next)) = frames.last_mut() {
                if index[v] == 0 {
                    count += 1;
                    index[v] = count;
                    low[v] = count;
                    pending.push(v);
                }
                if *next < self.start[v + 1] {
                    let child = self.dest[*next] as usize;
                    *next += 1;
                    if index[child] == 0 {
                        frames.push((child, self.start[child]));
                    } else {
                        low[v] = low[v].min(index[child]);
                    }
                    continue;
                }
                frames.pop();
                if let Some(&(parent, _)) = frames.last() {
                    low[parent] = low[parent].min(low[v]);
                }
                if low[v] == index[v] {
                    let begin = pending.iter().rposition(|&w| w == v).unwrap();
                    let component = &pending[begin..];
                    let closed = component.iter().all(|&w| {
                        self.dest[self.start[w]..self.start[w + 1]]
                            .iter()
                            .all(|&j| index[j as usize] != usize::MAX)
                    });
                    if closed {
                        if !recurrent.is_empty() {
                            return Err(Singular);
                        }
                        recurrent.extend_from_slice(component);
                    }
                    for &w in component {
                        index[w] = usize::MAX;
                    }
                    pending.truncate(begin);
                }
            }
        }
        recurrent.sort_unstable();
        Ok(recurrent)
    }

    /// Write Q^T = L + U with strictly triangular factors. In ascending
    /// index order, solve y = x + L y then replace x by T x = U y.
    /// The two operations share one buffer: contributions to higher indices
    /// feed the triangular solve, contributions to lower ones are the result.
    fn sweep(&self, rows: &[usize], x: &mut [f64], mut flux: Option<&mut [f64]>) {
        for &i in rows {
            let value = std::mem::take(&mut x[i]);
            if let Some(ref mut y) = flux {
                y[i] = value;
            }
            let range = self.start[i]..self.start[i + 1];
            for (&j, &p) in self.dest[range.clone()].iter().zip(&self.weight[range]) {
                x[j as usize] += p * value;
            }
        }
    }

    /// Bv = (I-T)v + basis * sum(v). The rank-one term fixes the
    /// free normalization without replacing a sparse row by a dense one.
    fn apply(&self, rows: &[usize], basis: &[f64], v: &[f64], out: &mut [f64]) {
        out.copy_from_slice(v);
        self.sweep(rows, out, None);
        let mass = sum(v);
        for i in 0..v.len() {
            out[i] = v[i] - out[i] + mass * basis[i];
        }
    }

    /// Restarted BiCGSTAB for Bx = basis. T preserves mass. With a single
    /// closed class and sum(basis)=1, B is nonsingular even for a periodic
    /// class. Leaving out the rank-one term lets roundoff along the null
    /// direction grow during Krylov iterations on large nonnormal chains.
    fn stationary_flux(&self, rows: &[usize]) -> Result<Vec<f64>, Error> {
        let n = self.escape.len();
        let mut x = vec![0.; n];
        // x = U 1 is already exact for a single directed cycle in any order.
        for &i in rows {
            for j in self.start[i]..self.start[i + 1] {
                let k = self.dest[j] as usize;
                if k < i {
                    x[k] += self.weight[j];
                }
            }
        }
        normalize(&mut x)?;
        let basis = x.clone();
        let mut r = vec![0.; n];
        let mut shadow = vec![0.; n];
        let mut p = vec![0.; n];
        let mut v = vec![0.; n];
        let mut t = vec![0.; n];
        for _ in 0..MAX_RESTARTS {
            normalize(&mut x)?;
            r.copy_from_slice(&x);
            self.sweep(rows, &mut r, None);
            for (a, &b) in r.iter_mut().zip(&x) {
                *a -= b;
            }
            // Recompute the true residual on each restart. Never accept a
            // recursively updated residual as proof of convergence.
            if l1(&r) <= FLUX_TOL {
                if x.iter().any(|&y| y < -FLUX_TOL) {
                    return Err(Singular);
                }
                for y in &mut x {
                    *y = y.max(0.);
                }
                self.sweep(rows, &mut x, Some(&mut r));
                return Ok(r);
            }
            shadow.copy_from_slice(&r);
            p.copy_from_slice(&r);
            let mut rho = dot(&r, &r);
            for _ in 0..MAX_STEPS {
                self.apply(rows, &basis, &p, &mut v);
                let alpha = rho / dot(&shadow, &v);
                if !alpha.is_finite() {
                    break;
                }
                for i in 0..n {
                    x[i] += alpha * p[i];
                    r[i] -= alpha * v[i];
                }
                if l1(&r) <= FLUX_TOL {
                    break;
                }
                self.apply(rows, &basis, &r, &mut t);
                let omega = dot(&t, &r) / dot(&t, &t);
                if !omega.is_finite() || omega == 0. {
                    break;
                }
                for i in 0..n {
                    x[i] += omega * r[i];
                    r[i] -= omega * t[i];
                }
                let next = dot(&shadow, &r);
                let beta = (next / rho) * (alpha / omega);
                if next == 0. || !beta.is_finite() || l1(&r) <= FLUX_TOL {
                    break;
                }
                for i in 0..n {
                    p[i] = r[i] + beta * (p[i] - omega * v[i]);
                }
                rho = next;
            }
        }
        Err(Singular)
    }
}

fn dot(x: &[f64], y: &[f64]) -> f64 {
    x.iter().zip(y).map(|(a, b)| a * b).sum()
}

fn l1(x: &[f64]) -> f64 {
    x.iter().map(|v| v.abs()).sum()
}

fn sum(x: &[f64]) -> f64 {
    x.chunks(64).map(|c| c.iter().sum::<f64>()).sum()
}

fn normalize(x: &mut [f64]) -> Result<(), Error> {
    let mass = sum(x);
    if !mass.is_finite() || mass <= 0. {
        return Err(Singular);
    }
    for v in x {
        *v /= mass;
    }
    Ok(())
}

/// Solve pi P = pi, sum(pi) = 1 for a finite row-normalized chain.
/// Edges carry positive (source, destination, probability) entries.
/// Multiple closed classes or insufficient numerical accuracy fail closed.
pub fn solve(
    n: usize,
    edges: impl Iterator<Item = (usize, usize, f64)>,
) -> Result<Vec<f64>, Error> {
    solve_graph(Graph::build(n, edges)?)
}

pub(super) fn solve_rows(n: usize, edges: &[(u32, u32, f64)]) -> Result<Vec<f64>, Error> {
    solve_graph(Graph::from_rows(n, edges)?)
}

fn solve_graph(graph: Graph) -> Result<Vec<f64>, Error> {
    let n = graph.escape.len();
    let rows = graph.recurrent()?;
    if rows.len() == 1 {
        let mut pi = vec![0.; n];
        pi[rows[0]] = 1.;
        return Ok(pi);
    }
    let mut pi = graph.stationary_flux(&rows)?;
    // Occupancy = flux / escape. Common scaling keeps the ratios bounded.
    let scale = rows.iter().map(|&i| graph.escape[i]).fold(1., f64::min);
    for &i in &rows {
        pi[i] *= scale / graph.escape[i];
    }
    normalize(&mut pi)?;
    let mut balance = vec![0.; n];
    for &i in &rows {
        let mass = pi[i] * graph.escape[i];
        balance[i] -= mass;
        for j in graph.start[i]..graph.start[i + 1] {
            balance[graph.dest[j] as usize] += mass * graph.weight[j];
        }
    }
    if (sum(&pi) - 1.).abs() <= super::TOL && l1(&balance) <= super::TOL {
        Ok(pi)
    } else {
        Err(Singular)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::markov::{dense, sparse};

    fn check(pi: &[f64], expected: &[f64]) {
        assert_eq!(pi.len(), expected.len());
        assert!(pi.iter().all(|p| p.is_finite() && *p >= 0.));
        let error = pi
            .iter()
            .zip(expected)
            .map(|(a, b)| (a - b).abs())
            .sum::<f64>();
        assert!(error < 1e-11, "L1 error {error}");
    }

    #[test]
    fn compiled_rows_preserve_self_loops_and_periodic_classes() {
        for edges in [
            vec![(0, 0, 1.)],
            vec![(0, 1, 1.), (1, 0, 1.)],
            vec![(0, 0, 1.), (0, 1, 1e-20), (1, 0, 2e-20), (1, 1, 1.)],
            vec![(0, 0, 0.5), (0, 1, 0.5), (1, 0, 0.75), (1, 1, 0.25)],
        ] {
            let n = edges.last().unwrap().0 as usize + 1;
            let general = solve(
                n,
                edges
                    .iter()
                    .rev()
                    .map(|&(i, j, p)| (i as usize, j as usize, p)),
            )
            .unwrap();
            check(&solve_rows(n, &edges).unwrap(), &general);
        }
        for invalid in [
            vec![(1, 0, 1.), (0, 1, 1.)],
            vec![(0, 0, 1.), (1, 1, 1.), (0, 0, 1.)],
            vec![(0, 0, 1.)],
            vec![(0, 2, 1.), (1, 0, 1.)],
            vec![(0, 0, 1.), (1, 1, f64::NAN)],
        ] {
            assert_eq!(solve_rows(2, &invalid), Err(InvalidLaw));
        }
    }

    #[test]
    fn compares_against_both_direct_solvers() {
        for n in [7, 29, 90] {
            let mut edges = vec![(0, 0, 0.5), (0, 1, 0.5), (1, 0, 0.25), (1, 2, 0.75)];
            for i in 2..n {
                let advance = 2 + (i - 1) % (n - 2);
                let branch = 2 + (7 * i + 3) % (n - 2);
                let p = (i % 5 + 1) as f64 * 0.1;
                edges.extend([
                    (i, advance, 0.1),
                    (i, branch, 0.6 - p),
                    (i, i, p),
                    (i, advance, 0.3),
                ]);
            }
            let pi = solve(n, edges.iter().copied()).unwrap();
            assert_eq!(pi[..2], [0., 0.]);
            check(&pi, &dense(n, edges.iter().copied()).unwrap());
            check(&pi, &sparse::solve(n, edges.iter().copied()).unwrap());
            edges.sort_unstable_by_key(|e| (e.1, e.2.to_bits()));
            check(&pi, &solve(n, edges.into_iter()).unwrap());
        }
    }

    #[test]
    fn detects_terminal_components_even_with_cycles_and_long_transients() {
        let edges = [(0, 1, 0.5), (0, 3, 0.5), (1, 2, 1.), (2, 1, 1.), (3, 3, 1.)];
        assert_eq!(solve(4, edges.into_iter()), Err(Singular));
        let n = 100_000;
        let pi = solve(n, (0..n).map(|i| (i, (i + 1).min(n - 1), 1.))).unwrap();
        assert_eq!(pi[n - 1], 1.);
        assert!(pi[..n - 1].iter().all(|&x| x == 0.));
        assert_eq!(solve(1, [(0, 0, 1.)].into_iter()), Ok(vec![1.]));
    }

    #[test]
    fn independent_periodic_and_rare_escape_balances() {
        // Period two. Every transition into state 0 puts the next
        // marginal on states 1 and 2 in a 3:1 ratio.
        let edges = [(0, 1, 0.75), (0, 2, 0.25), (1, 0, 1.), (2, 0, 1.)];
        check(&solve(3, edges.into_iter()).unwrap(), &[0.5, 0.375, 0.125]);
        // A 3-cycle of jumps. The self probabilities round to 1 in f64;
        // the off-diagonal flows remain positive and give 4:2:1 holding times.
        let tiny = (0..3).flat_map(|i| [(i, i, 1.), (i, (i + 1) % 3, 1e-20 * (1 << i) as f64)]);
        check(&solve(3, tiny).unwrap(), &[4. / 7., 2. / 7., 1. / 7.]);
    }

    fn product_control(groups: usize) {
        // Product of a doubly stochastic walk on groups and a 3-state
        // chain. The shifts are permutations for powers of two. Balance
        // a = 0.75 b + 0.5 c and b = 0.6 a + 0.5 c gives 35:32:22.
        let branches = [
            [(1, 0.6), (2, 0.4)],
            [(2, 0.25), (0, 0.75)],
            [(0, 0.5), (1, 0.5)],
        ];
        let edges = (0..groups * 3).flat_map(|i| {
            let g = i / 3;
            [
                (g + 1) % groups,
                (7 * g + 2) % groups,
                (11 * g + 3) % groups,
                (17 * g + 4) % groups,
            ]
            .into_iter()
            .flat_map(move |h| branches[i % 3].map(|(j, p)| (i, h * 3 + j, p / 4.)))
        });
        let pi = solve(groups * 3, edges).unwrap();
        let expected = (0..groups * 3)
            .map(|i| [35., 32., 22.][i % 3] / (89. * groups as f64))
            .collect::<Vec<_>>();
        check(&pi, &expected);
    }

    #[test]
    fn nonreversible_product() {
        product_control(128);
    }

    #[test]
    #[cfg_attr(debug_assertions, ignore = "large sparse control for release builds")]
    fn large_nonreversible_product() {
        product_control(32768);
    }

    #[test]
    fn rejects_invalid_edges_and_empty_rows() {
        for e in [(0, 1, 1.), (0, 0, 0.7), (0, 0, f64::NAN), (0, 0, -0.5)] {
            assert_eq!(solve(1, std::iter::once(e)), Err(InvalidLaw));
        }
        assert_eq!(solve(2, std::iter::once((0, 0, 1.))), Err(InvalidLaw));
    }
}
