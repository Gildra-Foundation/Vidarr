//! Property checks on generated job lists. The oracle walks the list
//! sequentially, independently of window boundaries or completion order.
use super::*;
use crate::markov::sample::Stream;
use std::sync::{Condvar, Mutex};
use std::time::Duration;

struct ResultSlot<'a>(usize, &'a AtomicUsize);

impl Drop for ResultSlot<'_> {
    fn drop(&mut self) {
        self.1.fetch_sub(1, Ordering::SeqCst);
    }
}

fn available() -> usize {
    thread::available_parallelism().map_or(1, NonZeroUsize::get)
}

#[test]
fn generated_lists_match_the_sequential_prefix_and_release_all_slots() {
    const SEED: u64 = 57_312;
    const CASES: usize = 128;
    let mut total = 0;
    let mut failures = 0;
    let mut max_live = 0;
    for case in 0..CASES {
        let mut rng = Stream::new(SEED, case);
        let count = match case % 16 {
            0 => 0,
            1 => 1,
            2 => WINDOW - 1,
            3 => WINDOW,
            4 => WINDOW + 1,
            _ => (rng.uniform() * (3 * WINDOW) as f64) as usize,
        };
        let request = 1 + (rng.uniform() * 8.) as usize;
        let workers = NonZeroUsize::new(request).unwrap();
        let concurrency = request.min(available()).min(count);
        let mut jobs: Vec<_> = (0..count)
            .map(|_| (rng.uniform() * 100_000.) as usize)
            .collect();
        if case % 2 == 0 && count > 0 {
            for _ in 0..=case % 5 {
                jobs[(rng.uniform() * count as f64) as usize] = 0;
            }
        }
        let failure = jobs.iter().position(|&n| n == 0);
        let prefix = failure.unwrap_or(count);
        let called: Vec<_> = (0..count).map(|_| AtomicUsize::new(0)).collect();
        let active = AtomicUsize::new(0);
        let live = AtomicUsize::new(0);
        let peak = AtomicUsize::new(0);
        let mut output = Vec::new();
        let caller = thread::current().id();
        let result = ordered(
            count,
            workers,
            |i| {
                assert!(active.fetch_add(1, Ordering::SeqCst) < concurrency);
                assert_eq!(called[i].fetch_add(1, Ordering::Relaxed), 0);
                if jobs[i] % 17 == 0 {
                    thread::yield_now();
                }
                let row = if jobs[i] == 0 {
                    Err(i)
                } else {
                    peak.fetch_max(live.fetch_add(1, Ordering::SeqCst) + 1, Ordering::SeqCst);
                    Ok(ResultSlot(jobs[i], &live))
                };
                active.fetch_sub(1, Ordering::SeqCst);
                row
            },
            |i, slot| {
                assert_eq!(thread::current().id(), caller);
                assert_eq!(active.load(Ordering::SeqCst), 0);
                assert_eq!(i, output.len());
                output.push(slot.0);
            },
        );
        assert_eq!(result, failure.map_or(Ok(()), Err), "case {case}");
        assert_eq!(output, jobs[..prefix], "case {case}");
        assert_eq!(live.load(Ordering::SeqCst), 0);
        assert_eq!(active.load(Ordering::SeqCst), 0);
        let high = peak.load(Ordering::SeqCst);
        assert!(
            high <= if concurrency <= 1 {
                concurrency
            } else {
                WINDOW.min(count)
            }
        );
        let evaluated = called
            .iter()
            .take_while(|n| n.load(Ordering::Relaxed) == 1)
            .count();
        assert!(called[evaluated..]
            .iter()
            .all(|n| n.load(Ordering::Relaxed) == 0));
        assert!(evaluated >= prefix + usize::from(failure.is_some()));
        if failure.is_some() {
            assert!(evaluated <= (prefix / WINDOW + 1) * WINDOW);
            failures += 1;
        }
        max_live = max_live.max(high);
        total += count;
    }
    println!("seed={SEED} cases={CASES} jobs={total} failures={failures} max_live={max_live}");
}

#[test]
fn all_errors_stop_dispatch_without_evaluating_a_whole_window() {
    let calls = AtomicUsize::new(0);
    let result = ordered(
        WINDOW * 2,
        NonZeroUsize::new(2).unwrap(),
        |i| {
            calls.fetch_add(1, Ordering::Relaxed);
            Err::<(), _>(i)
        },
        |_, _| unreachable!(),
    );
    assert_eq!(result, Err(0));
    let calls = calls.into_inner();
    println!("all_errors calls={calls} workers=2");
    assert!(calls <= 2);
}

#[test]
fn two_jobs_overlap_and_a_delayed_lower_error_wins() {
    if available() < 2 {
        return;
    }
    let gate = (Mutex::new(false), Condvar::new());
    let result = ordered(
        WINDOW,
        NonZeroUsize::new(2).unwrap(),
        |i| {
            if i == 0 {
                // A finite timeout detects unintended serialization without
                // deadlocking the tests on failure.
                let (ready, _) = gate
                    .1
                    .wait_timeout_while(gate.0.lock().unwrap(), Duration::from_secs(5), |ready| {
                        !*ready
                    })
                    .unwrap();
                assert!(*ready, "no second worker");
            } else {
                *gate.0.lock().unwrap() = true;
                gate.1.notify_one();
            }
            Err::<(), _>(i)
        },
        |_, _| unreachable!(),
    );
    assert_eq!(result, Err(0));
}

#[test]
fn nested_evaluation_and_reduction_stay_on_the_owning_thread() {
    for budget in [1, 2] {
        let migrated = AtomicUsize::new(0);
        let inner = || {
            let owner = thread::current().id();
            ordered(
                WINDOW,
                NonZeroUsize::new(2).unwrap(),
                |i| {
                    if thread::current().id() != owner {
                        migrated.fetch_add(1, Ordering::Relaxed);
                    }
                    if i == 0 {
                        // Let a mistakenly spawned helper enter the callback
                        // even on systems that schedule the caller first.
                        thread::sleep(Duration::from_millis(5));
                    }
                    Ok::<_, ()>(i)
                },
                |i, n| assert_eq!(n, i),
            )
            .unwrap();
        };
        ordered(
            4,
            NonZeroUsize::new(budget).unwrap(),
            |i| {
                inner();
                Ok::<_, ()>(i)
            },
            |_, _| inner(),
        )
        .unwrap();
        let migrated = migrated.into_inner();
        println!("outer_workers={budget} nested_jobs_on_other_threads={migrated}");
        assert_eq!(migrated, 0);
    }
}
