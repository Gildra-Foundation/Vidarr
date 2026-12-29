//! Divide one CPU allowance across independent requests. Each request can
//! still parallelize its own preparation, selection and verification.
use crate::markov::parallel;
use std::thread;

#[derive(Debug, PartialEq, Eq)]
pub enum Error<E> {
    ZeroWorkers,
    ZeroResident,
    Request { index: usize, source: E },
}

/// Process a batch in bounded waves, including the calling thread. At most
/// `max_resident` requests or finished results are live in the scheduler.
/// Choose that limit using a per-request memory bound, including scratch.
/// The limit excludes shared inputs and output retained by the consumer.
///
/// The second argument to `evaluate` is the request's worker allowance.
/// The inner ordered scheduler also enforces that limit. Only results
/// preceding the first failing index reach `reduce`, in canonical order.
/// Already admitted peers finish. No subsequent wave starts on failure.
pub fn ordered<T: Send, E: Send>(
    count: usize,
    workers: usize,
    max_resident: usize,
    evaluate: impl Fn(usize, usize) -> Result<T, E> + Sync,
    mut reduce: impl FnMut(usize, T),
) -> Result<(), Error<E>> {
    if workers == 0 {
        return Err(Error::ZeroWorkers);
    }
    if max_resident == 0 {
        return Err(Error::ZeroResident);
    }
    let budget = parallel::capacity(workers);
    let mut start = 0;
    while start < count {
        let n = (count - start).min(max_resident).min(budget);
        let run = |lane| {
            let share = budget / n + usize::from(lane < budget % n);
            parallel::with_budget(share, || evaluate(start + lane, share))
        };
        let batch = thread::scope(|scope| {
            let mut peers = Vec::with_capacity(n - 1);
            for lane in 1..n {
                // A failed spawn only shortens this wave. The caller still
                // advances by at least one request.
                let Ok(handle) = thread::Builder::new().spawn_scoped(scope, move || run(lane))
                else {
                    break;
                };
                peers.push(handle);
            }
            let mut results = Vec::with_capacity(peers.len() + 1);
            results.push(run(0));
            for handle in peers {
                results.push(
                    handle
                        .join()
                        .unwrap_or_else(|e| std::panic::resume_unwind(e)),
                );
            }
            results
        });
        for result in batch {
            let value = result.map_err(|source| Error::Request {
                index: start,
                source,
            })?;
            parallel::with_budget(1, || reduce(start, value));
            start += 1;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        num::NonZeroUsize,
        sync::{
            atomic::{AtomicUsize, Ordering::SeqCst},
            Condvar, Mutex,
        },
        time::Duration,
    };

    #[test]
    fn zero_limits_fail_without_dispatch_even_for_empty_batches() {
        for count in [0, 1] {
            for (workers, resident, expected) in
                [(0, 1, Error::ZeroWorkers), (1, 0, Error::ZeroResident)]
            {
                assert_eq!(
                    ordered(
                        count,
                        workers,
                        resident,
                        |_, _| -> Result<(), ()> { panic!() },
                        |_, _| panic!()
                    ),
                    Err(expected)
                );
            }
        }
    }

    #[test]
    fn generated_waves_bound_live_results_and_match_the_sequential_prefix() {
        struct Row<'a>(usize, &'a AtomicUsize);
        impl Drop for Row<'_> {
            fn drop(&mut self) {
                self.1.fetch_sub(1, SeqCst);
            }
        }
        let mut seed = 0x592f43u32;
        let mut draw = || {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            (seed >> 8) as usize
        };
        let caller = thread::current().id();
        for case in 0..128 {
            let count = draw() % 24;
            let workers = 1 + draw() % 8;
            let resident = 1 + draw() % 6;
            let budget = workers.min(thread::available_parallelism().map_or(1, NonZeroUsize::get));
            let lanes = resident.min(budget);
            let stop = if case % 2 == 0 || count == 0 {
                count
            } else {
                draw() % count
            };
            let called: Vec<_> = (0..count).map(|_| AtomicUsize::new(0)).collect();
            let live = AtomicUsize::new(0);
            let mut prefix = 0;
            let result = ordered(
                count,
                workers,
                resident,
                |index, share| {
                    let pos = index % lanes;
                    let width = lanes.min(count - index + pos);
                    assert_eq!(share, (pos..budget).step_by(width).count());
                    assert_eq!(parallel::capacity(usize::MAX), share);
                    assert_eq!(called[index].fetch_add(1, SeqCst), 0);
                    if index >= stop {
                        return Err(index);
                    }
                    assert!(live.fetch_add(1, SeqCst) < lanes);
                    Ok(Row(index, &live))
                },
                |i, row| {
                    assert_eq!(thread::current().id(), caller);
                    assert_eq!(parallel::capacity(8), 1);
                    assert_eq!((i, row.0), (prefix, prefix));
                    prefix += 1;
                },
            );
            assert_eq!(prefix, stop);
            assert_eq!(live.into_inner(), 0);
            if stop < count {
                assert_eq!(
                    result,
                    Err(Error::Request {
                        index: stop,
                        source: stop
                    })
                );
                assert!(called[stop..].iter().map(|n| n.load(SeqCst)).sum::<usize>() <= lanes);
            } else {
                result.unwrap();
            }
        }
    }

    #[test]
    fn requests_and_inner_workers_reach_the_same_total_cap() {
        let budget = 5.min(thread::available_parallelism().map_or(1, NonZeroUsize::get));
        let requests = budget.min(2);
        // Keep a worker at the gate until the full allowance is in use.
        // A timeout catches serialization without hanging failed tests.
        let entered = (Mutex::new(Vec::new()), Condvar::new());
        let caller = thread::current().id();
        let mut shares = vec![];
        ordered(
            requests,
            5,
            2,
            |index, share| {
                if index == 0 {
                    assert_eq!(thread::current().id(), caller);
                }
                // Over-request here to check enforcement independently of the caller.
                parallel::ordered(
                    64,
                    NonZeroUsize::new(8).unwrap(),
                    |_| {
                        let id = thread::current().id();
                        let mut ids = entered.0.lock().unwrap();
                        if !ids.contains(&id) {
                            ids.push(id);
                        }
                        entered.1.notify_all();
                        let (ids, _) = entered
                            .1
                            .wait_timeout_while(ids, Duration::from_secs(3), |v| v.len() < budget)
                            .unwrap();
                        let n = ids.len();
                        drop(ids);
                        assert_eq!(n, budget);
                        assert_eq!(parallel::capacity(8), 1);
                        Ok::<_, ()>(())
                    },
                    |_, _| {},
                )?;
                Ok::<_, ()>(share)
            },
            |_, share| shares.push(share),
        )
        .unwrap();
        assert_eq!(shares.iter().sum::<usize>(), budget);
        let threads = entered.0.into_inner().unwrap();
        assert!(threads.contains(&caller));
        assert_eq!(threads.len(), budget);
        println!(
            "budget={budget} shares={shares:?} inner_threads={}",
            threads.len()
        );
    }

    #[test]
    fn recursive_batches_stay_local_and_unwinding_restores_capacity() {
        let original = parallel::capacity(8);
        let result = std::panic::catch_unwind(|| {
            ordered(
                1,
                1,
                1,
                |_, _| -> Result<(), ()> { panic!("cancel") },
                |_, _| {},
            )
            .unwrap();
        });
        assert!(result.is_err());
        assert_eq!(parallel::capacity(8), original);
        parallel::ordered(
            8,
            NonZeroUsize::new(2).unwrap(),
            |_| {
                let owner = thread::current().id();
                ordered(
                    3,
                    8,
                    2,
                    |_, share| {
                        assert_eq!(thread::current().id(), owner);
                        assert_eq!(share, 1);
                        Ok::<_, ()>(())
                    },
                    |_, _| {},
                )
            },
            |_, _| {},
        )
        .unwrap();
    }
}
