//! Independent, coarse-grained work in a single non-nested thread budget.
//! Workers only publish jobs. The caller reduces them in input order.
use std::{
    cell::Cell,
    num::NonZeroUsize,
    sync::{
        atomic::{AtomicUsize, Ordering},
        OnceLock,
    },
    thread,
};

// Bound scratch memory even when a search has many more jobs than cores.
const WINDOW: usize = 1024;

thread_local! {
    static BUSY: Cell<bool> = const { Cell::new(false) };
}

// Each top-level call owns its budget, including the calling thread.
// Recursive work stays on the current thread, even in a reducer or
// inside a serial outer call. Restore the flag on early returns and panic.
struct Participation {
    nested: bool,
}

impl Participation {
    fn enter() -> Self {
        Self {
            nested: BUSY.replace(true),
        }
    }
}

impl Drop for Participation {
    fn drop(&mut self) {
        BUSY.set(self.nested);
    }
}

pub(crate) fn ordered<T: Send + Sync, E: Send + Sync>(
    count: usize,
    workers: NonZeroUsize,
    evaluate: impl Fn(usize) -> Result<T, E> + Sync,
    mut reduce: impl FnMut(usize, T),
) -> Result<(), E> {
    let participation = Participation::enter();
    let mut limit = if participation.nested {
        1
    } else {
        workers.get().min(count)
    };
    if limit > 1 {
        limit = limit.min(thread::available_parallelism().map_or(1, NonZeroUsize::get));
    }
    if limit <= 1 {
        for i in 0..count {
            reduce(i, evaluate(i)?);
        }
        return Ok(());
    }

    for start in (0..count).step_by(WINDOW) {
        let n = (count - start).min(WINDOW);
        let slots: Vec<_> = (0..n).map(|_| OnceLock::new()).collect();
        let cursor = AtomicUsize::new(0);
        let work = || loop {
            let i = cursor.fetch_add(1, Ordering::Relaxed);
            if i >= n {
                break;
            }
            // Each index is claimed once. Reading waits for the join.
            if slots[i].get_or_init(|| evaluate(start + i)).is_err() {
                // All lower indices are already claimed. Finish those in
                // flight, but stop dispatching the rest of the window.
                // Reduction reaches the first error before any empty slot.
                cursor.fetch_max(n, Ordering::Relaxed);
                break;
            }
        };
        let worker = || {
            let _participation = Participation::enter();
            work();
        };
        thread::scope(|scope| {
            // The caller works too. If the OS cannot create another
            // thread, the remaining workers consume its share.
            for _ in 1..limit.min(n) {
                if thread::Builder::new().spawn_scoped(scope, &worker).is_err() {
                    break;
                }
            }
            work();
        });
        for (i, slot) in slots.into_iter().enumerate() {
            reduce(start + i, slot.into_inner().expect("unclaimed job")?);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bounded_windows_reduce_once_in_order() {
        for n in [0, 1, 21, WINDOW + 3] {
            for workers in [1, 3, 8] {
                let active = AtomicUsize::new(0);
                let mut output = Vec::new();
                ordered(
                    n,
                    NonZeroUsize::new(workers).unwrap(),
                    |i| {
                        assert!(active.fetch_add(1, Ordering::SeqCst) < workers);
                        if i % 3 == 0 {
                            thread::yield_now();
                        }
                        active.fetch_sub(1, Ordering::SeqCst);
                        Ok::<_, ()>(i * i)
                    },
                    |i, x| {
                        assert_eq!(i, output.len());
                        output.push(x);
                    },
                )
                .unwrap();
                assert_eq!(output, (0..n).map(|i| i * i).collect::<Vec<_>>());
            }
        }
    }

    #[test]
    fn first_failure_in_canonical_order_wins() {
        let mut output = vec![];
        let result = ordered(
            20,
            NonZeroUsize::new(4).unwrap(),
            |i| if i == 2 || i == 5 { Err(i) } else { Ok(i) },
            |_, value| output.push(value),
        );
        assert_eq!(result, Err(2));
        assert_eq!(output, vec![0, 1]);
    }
}

#[cfg(test)]
mod properties;
