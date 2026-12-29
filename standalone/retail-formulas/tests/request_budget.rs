use retail_formulas::selection::requests::{bounded, BoundedError, Error, Memory, MemoryError};
use std::{
    sync::atomic::{AtomicUsize, Ordering::SeqCst},
    thread,
};

fn budget(limit_bytes: usize, shared_bytes: usize, request_bytes: &[usize]) -> Memory<'_> {
    Memory {
        limit_bytes,
        shared_bytes,
        request_bytes,
    }
}

#[test]
fn preflight_rejects_late_and_overflowing_costs_without_dispatch() {
    use MemoryError::*;
    let max = usize::MAX;
    let invalid = [
        (budget(32, 0, &[]), EmptyRequests),
        (budget(0, 0, &[1]), ZeroLimit),
        (
            budget(16, 17, &[1]),
            Shared {
                required: 17,
                limit: 16,
            },
        ),
        (
            budget(8, 8, &[1]),
            Request {
                index: 0,
                required: 1,
                available: 0,
            },
        ),
        (budget(8, 3, &[1, 2, 3, 4, 0]), ZeroRequest { index: 4 }),
        (
            budget(8, 3, &[1, 2, 3, 4, 6, 0]),
            Request {
                index: 4,
                required: 6,
                available: 5,
            },
        ),
        (
            budget(max, 1, &[1, usize::MAX]),
            Request {
                index: 1,
                required: max,
                available: max - 1,
            },
        ),
        (
            budget(max, max, &[1]),
            Request {
                index: 0,
                required: 1,
                available: 0,
            },
        ),
    ];
    for (memory, why) in invalid {
        let expected = Err(why);
        assert_eq!(memory.validate(), expected);
        let got = bounded(
            memory,
            1,
            1,
            |_, _| -> Result<(), ()> { panic!("dispatched before preflight") },
            |_, _| panic!("reduced"),
        );
        assert_eq!(got, expected.map_err(BoundedError::Memory));
    }
}

#[test]
fn worker_and_residency_limits_still_apply_to_single_job() {
    for (workers, resident, why) in [(0, 1, Error::ZeroWorkers), (1, 0, Error::ZeroResident)] {
        assert_eq!(
            bounded(
                budget(1, 0, &[1]),
                workers,
                resident,
                |_, _| -> Result<(), ()> { panic!() },
                |_, _| panic!()
            ),
            Err(BoundedError::Execution(why))
        );
    }
}

// Independent oracle uses wider sums and counts round-robin worker assignments.
fn plan(memory: Memory<'_>, workers: usize, resident: usize) -> Vec<(usize, usize)> {
    let n = workers.min(thread::available_parallelism().map_or(1, |x| x.get()));
    let mut result = Vec::new();
    while result.len() < memory.request_bytes.len() {
        let rest = &memory.request_bytes[result.len()..];
        let width = (1..=rest.len().min(n).min(resident))
            .rev()
            .find(|&w| {
                memory.shared_bytes as u128 + rest[..w].iter().map(|&k| k as u128).sum::<u128>()
                    <= memory.limit_bytes as u128
            })
            .unwrap();
        let end = result.len() + width;
        result.extend((0..width).map(|i| (end, (i..n).step_by(width).count())));
    }
    result
}

#[test]
fn exact_fit_and_oversized_sums_use_consecutive_waves() {
    let max = usize::MAX;
    let large = [max - 1, 1, max, 1, max - 2, 1];
    let overflow = [1, max - 1, max - 2, 1, max - 1];
    for memory in [
        budget(max, 0, &large),
        budget(max, 1, &overflow),
        budget(8, 2, &[4, 3, 1, 2, 6, 5, 1]),
        budget(11, 7, &[1, 2, 1, 1, 1, 3]),
    ] {
        let expected = plan(memory, 7, 5);
        let mut got = Vec::new();
        let started = AtomicUsize::new(0);
        bounded(
            memory,
            7,
            5,
            |i, share| {
                started.fetch_add(1, SeqCst);
                Ok::<_, ()>((i, share))
            },
            |index, (i, share)| {
                assert_eq!((index, i), (got.len(), index));
                got.push((started.load(SeqCst), share));
            },
        )
        .unwrap();
        assert_eq!(got, expected);
    }
}

#[test]
fn generated_queues_match_wide_sums_and_canonical_errors() {
    struct Live<'a> {
        index: usize,
        data: Vec<u8>,
        bytes: &'a AtomicUsize,
    }
    impl Drop for Live<'_> {
        fn drop(&mut self) {
            self.bytes.fetch_sub(self.data.len(), SeqCst);
        }
    }
    let mut seed = 0x65b02au32;
    let mut draw = || {
        seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
        (seed >> 8) as usize
    };
    for case in 0..192 {
        let n = 1 + draw() % 24;
        let workers = 1 + draw() % 8;
        let resident = 1 + draw() % 7;
        let private = 1 + draw() % 65536;
        let shared = draw() % 16384;
        let costs = (0..n).map(|_| 1 + draw() % private).collect::<Vec<_>>();
        let memory = budget(shared + private, shared, &costs);
        let expected = plan(memory, workers, resident);
        let fail = if case % 2 == 0 { n } else { draw() % n };
        let visits: Vec<_> = (0..n).map(|_| AtomicUsize::new(0)).collect();
        let charged = AtomicUsize::new(shared);
        let mut reduced = 0;
        let result = bounded(
            memory,
            workers,
            resident,
            |i, share| {
                assert_eq!(visits[i].fetch_add(1, SeqCst), 0);
                assert_eq!(expected[i].1, share);
                assert!(charged.fetch_add(costs[i], SeqCst) + costs[i] <= memory.limit_bytes);
                let live = Live {
                    index: i,
                    data: vec![i as u8; costs[i]],
                    bytes: &charged,
                };
                if i >= fail {
                    Err(i)
                } else {
                    Ok(live)
                }
            },
            |index, row| {
                assert_eq!((index, row.index), (reduced, reduced));
                assert_eq!(row.data[0], index as u8);
                reduced += 1;
            },
        );
        assert_eq!(reduced, fail);
        assert_eq!(charged.into_inner(), shared);
        let end = if fail == n {
            result.unwrap();
            n
        } else {
            assert_eq!(
                result,
                Err(BoundedError::Execution(Error::Request {
                    index: fail,
                    source: fail
                }))
            );
            expected[fail].0
        };
        for (i, total) in visits.into_iter().enumerate() {
            assert_eq!(total.into_inner(), usize::from(i < end));
        }
    }
}
