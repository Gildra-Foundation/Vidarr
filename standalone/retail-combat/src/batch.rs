//! Indexed evaluation of already prepared candidate inputs. Every worker
//! uses the same immutable plan and owns the state it creates for one input.
use std::num::NonZeroUsize;

pub fn evaluate<T: Sync, R: Send, E: Send>(
    inputs: &[T],
    workers: NonZeroUsize,
    score: impl Fn(&T) -> Result<R, E> + Sync,
) -> Result<Vec<R>, E> {
    if inputs.len() < 2 || workers.get() == 1 {
        return inputs.iter().map(score).collect();
    }
    let size = inputs.len().div_ceil(workers.get());
    std::thread::scope(|scope| {
        let handles: Vec<_> = inputs
            .chunks(size)
            .map(|part| {
                let f = &score;
                scope.spawn(move || part.iter().map(f).collect::<Result<Vec<_>, E>>())
            })
            .collect();
        let mut results = Vec::with_capacity(inputs.len());
        // Stable input order and error selection, independent of completion order.
        for handle in handles {
            results.extend(handle.join().expect("combat worker panicked")?);
        }
        Ok(results)
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn same_order_and_first_error_for_all_worker_counts() {
        let inputs: Vec<_> = (0..23).collect();
        for n in [1, 2, 4, 50] {
            let workers = NonZeroUsize::new(n).unwrap();
            let values = evaluate(&inputs, workers, |&i| Ok::<_, usize>(i * i)).unwrap();
            assert_eq!(values, inputs.iter().map(|i| i * i).collect::<Vec<_>>());
            assert_eq!(
                evaluate(&inputs, workers, |&i| if i == 5 || i == 18 {
                    Err(i)
                } else {
                    Ok(i)
                }),
                Err(5)
            );
            assert_eq!(
                evaluate(&[] as &[i32], workers, |&i| Ok::<_, usize>(i)),
                Ok(vec![])
            );
        }
    }
}
