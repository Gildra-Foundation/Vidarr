//! Compare the same eight allocations with and without a byte reservation.
#[path = "../../../../../standalone/retail-formulas/markov/parallel.rs"]
#[allow(dead_code)]
pub mod parallel;
mod markov {
    pub use super::parallel;
}
#[path = "../../../../../standalone/retail-formulas/selection/requests.rs"]
mod requests;
use std::{
    hint::black_box,
    sync::atomic::{AtomicUsize, Ordering::SeqCst},
};

fn main() {
    assert!(std::thread::available_parallelism().unwrap().get() >= 4);
    let limit = std::env::args().nth(1).unwrap().parse::<usize>().unwrap();
    const MIB: usize = 1 << 20;
    let shared = black_box(vec![31u8; 8 * MIB]);
    let costs = [5, 11, 4, 8, 7, 9, 3, 13].map(|mib| mib * MIB);
    let live = AtomicUsize::new(shared.len());
    let peak = AtomicUsize::new(shared.len());
    let mut ids = Vec::new();
    let evaluate = |i: usize, workers: usize| {
        let bytes = black_box(vec![i as u8 + 1; costs[i]]);
        let resident = live.fetch_add(bytes.len(), SeqCst) + bytes.len();
        peak.fetch_max(resident, SeqCst);
        Ok::<_, ()>((bytes, workers))
    };
    let reduce = |i: usize, (bytes, workers): (Vec<u8>, usize)| {
        assert_eq!(i, ids.len());
        assert_eq!(bytes.first(), bytes.last());
        ids.push(workers);
        live.fetch_sub(bytes.len(), SeqCst);
        drop(bytes);
    };
    match limit {
        0 => requests::ordered(costs.len(), 4, 4, evaluate, reduce).unwrap(),
        _ => requests::bounded(
            requests::Memory {
                limit_bytes: limit * MIB,
                shared_bytes: shared.len(),
                request_bytes: &costs,
            },
            4,
            4,
            evaluate,
            reduce,
        )
        .unwrap(),
    }
    assert_eq!(ids.len(), costs.len());
    assert_eq!(live.into_inner(), black_box(&shared).len());
    println!(
        "{} {}",
        peak.into_inner() / MIB,
        ids.iter()
            .map(usize::to_string)
            .collect::<Vec<_>>()
            .join("+")
    );
}
