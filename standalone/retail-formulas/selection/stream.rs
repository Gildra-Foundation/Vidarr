//! Top five from a generator whose output order need not match tie order.
use super::{parallel, Choice, Error, NonZeroUsize};

const WINDOW: usize = 1024;
const LIMIT: usize = 5;

/// Consume at most one window ahead, retaining only five earlier payloads.
/// Higher scores win. For equal scores (including signed zeros) prefer a
/// smaller key, then the earlier input. Indices always refer to the stream.
/// An error discards the ranking and identifies the first invalid input.
pub fn top_five<T: Send + Sync, K: Ord, E: Send + Sync>(
    inputs: impl IntoIterator<Item = T>,
    workers: usize,
    key: impl Fn(&T) -> K,
    evaluate: impl Fn(&T) -> Result<f64, E> + Sync,
) -> Result<Vec<Choice<T>>, Error<E>> {
    let workers = NonZeroUsize::new(workers).ok_or(Error::ZeroWorkers)?;
    let mut inputs = inputs.into_iter().fuse();
    let mut batch = Vec::with_capacity(WINDOW);
    let mut scores = Vec::with_capacity(WINDOW);
    let mut best = Vec::<(K, Choice<T>)>::with_capacity(LIMIT);
    let mut offset = 0;
    loop {
        batch.extend(inputs.by_ref().take(WINDOW));
        if batch.is_empty() {
            break;
        }
        parallel::ordered(
            batch.len(),
            workers,
            |i| {
                let index = offset + i;
                let score =
                    evaluate(&batch[i]).map_err(|source| Error::Candidate { index, source })?;
                if !score.is_finite() {
                    return Err(Error::NonFinite { index });
                }
                Ok(score)
            },
            |_, score| scores.push(score),
        )?;

        // All worker borrows have ended. Move each payload exactly once.
        // Tied rows already in best have smaller global indices.
        for (value, priority) in batch.drain(..).zip(scores.drain(..)) {
            let index = offset;
            offset += 1;
            let tie = key(&value);
            let pos = best.partition_point(|(k, prev)| {
                prev.priority > priority || (prev.priority == priority && *k <= tie)
            });
            if pos < LIMIT {
                if best.len() == LIMIT {
                    best.pop();
                }
                best.insert(
                    pos,
                    (
                        tie,
                        Choice {
                            index,
                            priority,
                            value,
                        },
                    ),
                );
            }
        }
    }
    Ok(best.into_iter().map(|(_, row)| row).collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};

    #[test]
    fn generated_streams_match_a_full_stable_sort() {
        let mut state = 0x582e_d5ae_u32;
        let mut draw = || {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            state >> 8
        };
        for trial in 0..128 {
            let n = match trial {
                0..=7 => trial,
                8..=10 => 1024 + trial - 9,
                11 => 4099,
                _ => draw() as usize % 211,
            };
            let rows = (0..n)
                .map(|i| {
                    let score = if trial == 11 {
                        if i % 2 == 0 {
                            -0.
                        } else {
                            0.
                        }
                    } else {
                        match draw() % 9 {
                            0 => f64::MIN,
                            1 => f64::MAX,
                            x => f64::from(x) - 5.,
                        }
                    };
                    (i, draw() % 7, score)
                })
                .collect::<Vec<_>>();
            let mut oracle = rows.clone();
            oracle.sort_by(|a, b| b.2.partial_cmp(&a.2).unwrap().then(a.1.cmp(&b.1)));
            oracle.truncate(5);
            for workers in [1, 8] {
                let visits = (0..n).map(|_| AtomicUsize::new(0)).collect::<Vec<_>>();
                let best = top_five(
                    rows.iter().copied(),
                    workers,
                    |v| v.1,
                    |v| {
                        visits[v.0].fetch_add(1, Relaxed);
                        Ok::<_, ()>(v.2)
                    },
                )
                .unwrap();
                assert!(visits.iter().all(|v| v.load(Relaxed) == 1));
                assert_eq!(best.len(), oracle.len());
                for (choice, expected) in best.iter().zip(&oracle) {
                    assert_eq!(choice.index, expected.0);
                    assert_eq!(choice.value, *expected);
                    assert_eq!(choice.priority.to_bits(), expected.2.to_bits());
                }
            }
        }
    }

    #[test]
    fn memory_is_bounded_even_when_later_rows_keep_winning() {
        struct Row<'a>(usize, &'a AtomicUsize);
        impl Drop for Row<'_> {
            fn drop(&mut self) {
                self.1.fetch_sub(1, Relaxed);
            }
        }
        let live = AtomicUsize::new(0);
        let mut peak = 0;
        let input = (0..65_539).map(|i| {
            peak = peak.max(live.fetch_add(1, Relaxed) + 1);
            assert!(peak <= 1024 + 5);
            Row(i, &live)
        });
        let best = top_five(input, 4, |_| (), |row| Ok::<_, ()>(row.0 as f64)).unwrap();
        assert_eq!(
            best.iter().map(|r| r.index).collect::<Vec<_>>(),
            [65538, 65537, 65536, 65535, 65534]
        );
        assert_eq!(live.load(Relaxed), 5);
        drop(best);
        assert_eq!(live.load(Relaxed), 0);
    }

    #[test]
    fn first_invalid_input_has_a_global_index_and_no_later_window_is_read() {
        assert_eq!(
            top_five(0..1, 0, |_| (), |_| Ok::<_, ()>(0.)),
            Err(Error::ZeroWorkers)
        );
        for workers in [1, 8] {
            for score in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
                for candidate_first in [true, false] {
                    let stream = (0..).inspect(|&i| assert!(i < 3072));
                    let result = top_five(
                        stream,
                        workers,
                        |_| (),
                        |&i| match i {
                            2050 if candidate_first => Err(i),
                            2050 | 2051 => Ok(score),
                            2052 => Err(i),
                            _ => Ok(1.),
                        },
                    );
                    let error = if candidate_first {
                        Error::Candidate {
                            index: 2050,
                            source: 2050,
                        }
                    } else {
                        Error::NonFinite { index: 2050 }
                    };
                    assert_eq!(result, Err(error));
                }
            }
        }
    }
}
