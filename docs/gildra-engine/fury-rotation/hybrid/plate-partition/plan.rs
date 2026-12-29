//! Exercise the production module independently of solver changes.
#[path = "../../../../../standalone/retail-formulas/selection/partition.rs"]
mod partition;
use std::{hint::black_box, io, time::Instant};

fn main() {
    let keys = io::stdin()
        .lines()
        .map(|line| {
            let tokens: Vec<_> = line
                .unwrap()
                .split_whitespace()
                .map(|s| s.parse::<f64>().unwrap().to_bits())
                .collect();
            assert_eq!(tokens.len(), 35);
            tokens
                .chunks_exact(7)
                .map(|key| <[u64; 7]>::try_from(key).unwrap())
                .collect::<Vec<_>>()
        })
        .collect::<Vec<_>>();
    let ranges = partition::partition(&keys, 32).unwrap();
    for r in ranges {
        println!("{} {}", r.start, r.end);
    }
    for _ in 0..3 {
        let start = Instant::now();
        for _ in 0..1000 {
            black_box(partition::partition(black_box(&keys), 32).unwrap());
        }
        eprintln!("{}", start.elapsed().as_nanos());
    }
}
