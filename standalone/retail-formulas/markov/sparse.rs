//! Sparse state elimination for the steady-state balance equations.
//! Eliminate a state k by substituting
//!     pi[k] = sum_i pi[i] P[i,k] / sum_{j != k} P[k,j].
//! This is the GTH reduction with a low-fill elimination order. Explicit
//! off-diagonal flows avoid the subtraction 1 - P[k,k] near absorbing states.
use super::Error;
use std::collections::{BTreeMap, BTreeSet};

type Links = BTreeMap<usize, f64>;
type Order = BTreeSet<(usize, usize)>;

// Bound fill-in as well as initial state count. Never prune rare transitions.
const MAX_LINKS: usize = 2_000_000;
const MAX_PRODUCTS: usize = 25_000_000;

#[derive(Default)]
struct Vertex {
    // Keep outgoing weights in only one place. Sources index the reverse graph.
    targets: Links,
    sources: BTreeSet<usize>,
}
impl Vertex {
    fn priority(&self, i: usize) -> (usize, usize) {
        (
            if self.targets.is_empty() {
                usize::MAX
            } else {
                self.targets.len().saturating_mul(self.sources.len())
            },
            i,
        )
    }
}

pub(super) fn solve(
    n: usize,
    edges: impl Iterator<Item = (usize, usize, f64)>,
) -> Result<Vec<f64>, Error> {
    let mut graph: Vec<Vertex> = (0..n).map(|_| Vertex::default()).collect();
    let mut links = 0;
    for (i, j, p) in edges {
        if i == j {
            continue;
        }
        *graph[i].targets.entry(j).or_default() += p;
        if graph[j].sources.insert(i) {
            links += 1;
        }
        if links > MAX_LINKS {
            return Err(Error::TooManyStates);
        }
    }
    let mut order: Order = graph
        .iter()
        .enumerate()
        .map(|(i, v)| v.priority(i))
        .collect();
    let mut equations = Vec::with_capacity(n);
    let mut work = 0;
    while order.len() > 1 {
        let (cost, k) = order.pop_first().unwrap();
        if cost == usize::MAX {
            // At least two terminal classes remain. No unique stationary law.
            return Err(Error::NonUniqueOrIllConditioned);
        }
        work += cost;
        if work > MAX_PRODUCTS {
            return Err(Error::TooManyStates);
        }
        let Vertex { targets, sources } = std::mem::take(&mut graph[k]);
        let total: f64 = targets.values().sum();
        if total <= 0. || !total.is_finite() {
            return Err(Error::NonUniqueOrIllConditioned);
        }
        for &i in sources.iter().chain(targets.keys()) {
            order.remove(&graph[i].priority(i));
        }
        for &j in targets.keys() {
            graph[j].sources.remove(&k);
        }
        links -= targets.len();
        let mut incoming = Vec::with_capacity(sources.len());
        for &i in &sources {
            let flow = graph[i].targets.remove(&k).unwrap();
            incoming.push((i, flow));
            for (&j, &p) in &targets {
                if i == j {
                    continue;
                }
                let via = flow * (p / total);
                if via == 0. {
                    return Err(Error::NonUniqueOrIllConditioned);
                }
                *graph[i].targets.entry(j).or_default() += via;
                if graph[j].sources.insert(i) {
                    // Stored incoming coefficients count against the link budget too.
                    links += 1;
                    if links > MAX_LINKS {
                        return Err(Error::TooManyStates);
                    }
                }
            }
        }
        equations.push((k, total, incoming));
        for &i in sources.iter().chain(targets.keys()) {
            order.insert(graph[i].priority(i));
        }
    }

    let mut pi = vec![0.; n];
    pi[order.pop_first().unwrap().1] = 1.;
    for (k, total, incoming) in equations.into_iter().rev() {
        pi[k] = incoming.into_iter().map(|(i, p)| pi[i] * p).sum::<f64>() / total;
    }
    let sum: f64 = pi.iter().sum();
    if !sum.is_finite() {
        return Err(Error::NonUniqueOrIllConditioned);
    }
    for p in &mut pi {
        *p /= sum;
    }
    Ok(pi)
}
