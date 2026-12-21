
// Offline-only counters for all iterations in one request. The production
// build neither collects these events nor changes the order of RNG draws.
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};

static ROLLS: AtomicU64 = AtomicU64::new(0);
static HITS: AtomicU64 = AtomicU64::new(0);
static BLOCKED: AtomicU64 = AtomicU64::new(0);

pub fn blocked() {
    BLOCKED.fetch_add(1, Relaxed);
}

pub fn roll(draw: f64, chance: f64, now: f64, last: Option<f64>) {
    assert_eq!(chance, 0.01);
    assert!(last.is_none_or(|t| now - t >= 2.0 - 1e-9));
    ROLLS.fetch_add(1, Relaxed);
    if draw < 0.01 {
        HITS.fetch_add(1, Relaxed);
    }
}

pub fn counts() -> [u64; 3] {
    [ROLLS.swap(0, Relaxed), HITS.swap(0, Relaxed), BLOCKED.swap(0, Relaxed)]
}
