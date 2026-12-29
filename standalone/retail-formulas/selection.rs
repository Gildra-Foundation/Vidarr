//! Ordered preselection shared by all metrics. A caller supplies feasible
//! options in canonical order (e.g. total price, then stable offer IDs).
//! The objective is maximized. Costs can be supplied as negative values.
//! There is no combat, sampling, or baseline convention at this layer.
pub mod pairs;
pub mod partition;
pub mod precision;
pub mod requests;
pub mod rounds;
pub mod stream;
pub use partition::partition;

use crate::markov::parallel;
use std::num::NonZeroUsize;

#[derive(Debug, PartialEq)]
pub enum Error<E> {
    ZeroWorkers,
    NonFinite { index: usize },
    Candidate { index: usize, source: E },
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Choice<T> {
    pub index: usize,
    pub priority: f64,
    pub value: T,
}

/// Evaluate each option once and retain at most five complete inputs.
/// Only the worker window and the finalists are resident. Equal scores,
/// including signed zeros, preserve input order. Reject a broken option
/// even if five higher-scoring options have already been found.
pub fn top_five<T: Send + Sync, E: Send + Sync>(
    count: usize,
    workers: usize,
    evaluate: impl Fn(usize) -> Result<(f64, T), E> + Sync,
) -> Result<Vec<Choice<T>>, Error<E>> {
    const LIMIT: usize = 5;
    let workers = NonZeroUsize::new(workers).ok_or(Error::ZeroWorkers)?;
    let mut best = Vec::<Choice<T>>::with_capacity(count.min(LIMIT));
    parallel::ordered(
        count,
        workers,
        |index| {
            let (priority, value) =
                evaluate(index).map_err(|source| Error::Candidate { index, source })?;
            if !priority.is_finite() {
                return Err(Error::NonFinite { index });
            }
            Ok(Choice {
                index,
                priority,
                value,
            })
        },
        |_, choice| {
            let pos = best.partition_point(|prev| prev.priority >= choice.priority);
            if pos < LIMIT {
                if best.len() == LIMIT {
                    best.pop();
                }
                best.insert(pos, choice);
            }
        },
    )?;
    Ok(best)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};

    // Reproducible, deliberately collision-heavy cases. The oracle keeps
    // every row and performs a stable sort independently of the reducer.
    #[test]
    fn generated_objectives_agree_with_full_stable_sort() {
        let mut state = 0xf1a5_708b_u32;
        let mut draw = || {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            state
        };
        for trial in 0..256 {
            let size = match trial {
                0..=7 => trial,
                8..=10 => 1024 + trial - 9,
                11 => 4099,
                _ => draw() as usize % 379,
            };
            let values = (0..size)
                .map(|_| match draw() % 13 {
                    0 => -0.,
                    1 => 0.,
                    2 => f64::MIN,
                    3 => f64::MAX,
                    x => f64::from(x) - 8.,
                })
                .collect::<Vec<_>>();
            let mut ids: Vec<_> = (0..size).collect();
            ids.sort_by(|&a, &b| values[b].partial_cmp(&values[a]).unwrap());
            ids.truncate(5);
            let visits: Vec<_> = (0..size).map(|_| AtomicUsize::new(0)).collect();
            let workers = [1, 2, 4, 8][trial % 4];
            let best = top_five(size, workers, |i| {
                visits[i].fetch_add(1, Ordering::Relaxed);
                Ok::<_, ()>((values[i], i * 3))
            })
            .unwrap();
            assert!(visits.iter().all(|n| n.load(Ordering::Relaxed) == 1));
            assert_eq!(best.len(), ids.len());
            for (row, key) in best.iter().zip(ids) {
                assert_eq!(
                    (row.index, row.value, row.priority.to_bits()),
                    (key, key * 3, values[key].to_bits()),
                    "trial {trial}"
                );
            }
        }
    }

    #[test]
    fn partial_rankings_do_not_hide_invalid_options_or_misreport_their_index() {
        assert_eq!(
            top_five(1, 0, |_| Ok::<_, ()>((2., ()))),
            Err(Error::ZeroWorkers)
        );
        for workers in [1, 4] {
            for score in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
                assert_eq!(
                    top_five(1027, workers, |i| Ok::<_, ()>((
                        if i == 1025 { score } else { 1. },
                        i
                    ))),
                    Err(Error::NonFinite { index: 1025 })
                );
            }
            assert_eq!(
                top_five(1900, workers, |i| if i > 30 {
                    Err(i * 2)
                } else {
                    Ok((1., i))
                }),
                Err(Error::Candidate {
                    index: 31,
                    source: 62
                })
            );
        }
    }
}
