//! Partition compatible requests before dispatch, preserving their order.
//! Solve a bounded suffix problem so a full batch need not split a repeated
//! group of options immediately after it.
use std::ops::Range;

/// Also bound metadata, paired contrasts and the suffix lookahead when
/// every list is identical, or has no alternatives.
pub const MAX_LISTS: usize = 32;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    ZeroLimit,
    TooMany { index: usize, len: usize },
    Overflow,
    Allocation,
}

#[derive(Clone, Copy)]
struct Plan {
    evaluations: usize,
    batches: usize,
    next: usize,
}

/// Minimize the sum of one shared baseline plus distinct alternatives per
/// contiguous batch. Break ties by fewer batches, then longer first batch.
/// Keys must be exact and omit the shared baseline. The caller must enforce
/// compatibility, persist the lists and keep all local IDs for verification.
///
/// Each list and the union of each batch must fit `limit` alternatives.
/// An empty list still needs the baseline. An empty queue needs no work.
/// Scratch holds one plan per suffix and at most `limit` borrowed keys.
pub fn partition<K: Ord>(keys: &[Vec<K>], limit: usize) -> Result<Vec<Range<usize>>, Error> {
    if limit == 0 {
        return Err(Error::ZeroLimit);
    }
    let mut longest = 0;
    for (index, row) in keys.iter().enumerate() {
        if row.len() > limit {
            return Err(Error::TooMany {
                index,
                len: row.len(),
            });
        }
        longest = longest.max(row.len());
    }

    // Reuse a sorted array of references across windows. Reserve at most
    // what MAX_LISTS rows can contribute, even with a huge caller limit.
    let mut seen: Vec<&K> = Vec::new();
    seen.try_reserve_exact(limit.min(longest.saturating_mul(MAX_LISTS)))
        .map_err(|_| Error::Allocation)?;
    let n = keys.len();
    let mut plans = Vec::new();
    plans
        .try_reserve_exact(n + 1)
        .map_err(|_| Error::Allocation)?;
    plans.resize(
        n + 1,
        Plan {
            evaluations: 0,
            batches: 0,
            next: n,
        },
    );
    for start in (0..n).rev() {
        seen.clear();
        // One list always fits after the preflight above.
        let mut best = (usize::MAX, usize::MAX);
        'window: for (offset, row) in keys[start..].iter().take(MAX_LISTS).enumerate() {
            for key in row {
                if let Err(pos) = seen.binary_search(&key) {
                    if seen.len() == limit {
                        break 'window;
                    }
                    seen.insert(pos, key);
                }
            }
            let next = start + offset + 1;
            let rest = plans[next];
            let evaluations = rest
                .evaluations
                .checked_add(1 + seen.len())
                .ok_or(Error::Overflow)?;
            let batches = rest.batches + 1;
            // Windows grow in order, so equality picks the longer one.
            if (evaluations, batches) <= best {
                best = (evaluations, batches);
                plans[start] = Plan {
                    evaluations,
                    batches,
                    next,
                };
            }
        }
    }

    let mut ranges = Vec::new();
    ranges
        .try_reserve_exact(plans[0].batches)
        .map_err(|_| Error::Allocation)?;
    let mut start = 0;
    while start < n {
        let end = plans[start].next;
        ranges.push(start..end);
        start = end;
    }
    Ok(ranges)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{cmp::Reverse, collections::BTreeSet};

    #[test]
    fn preflight_includes_the_last_list_and_all_its_local_ids() {
        assert_eq!(partition::<u8>(&[], 0), Err(Error::ZeroLimit));
        assert!(partition::<u8>(&[], 32).unwrap().is_empty());
        assert_eq!(
            partition(&[vec![1, 2], vec![], vec![7, 7, 7]], 2),
            Err(Error::TooMany { index: 2, len: 3 })
        );
        assert_eq!(
            partition(&[vec!["a".to_owned()], vec![]], usize::MAX),
            Ok(vec![0..2])
        );
    }

    #[test]
    fn cutting_before_the_limit_can_save_more_than_one_baseline() {
        // Greedy makes two full windows costing ten. The middle two
        // lists share both 3 and 4, so three windows cost only nine.
        let rows = [vec![1], vec![2, 3, 4], vec![3, 4, 5], vec![6]];
        assert_eq!(partition(&rows, 4), Ok(vec![0..1, 1..3, 3..4]));
        // One shared key just offsets an extra baseline. Prefer fewer
        // batches, then the longest possible first batch.
        let tie = [vec![1], vec![2, 3], vec![3, 4], vec![5]];
        assert_eq!(partition(&tie, 3), Ok(vec![0..2, 2..4]));
        assert_eq!(
            partition(&[vec![0], vec![1], vec![2, 3]], 3),
            Ok(vec![0..2, 2..3])
        );
    }

    #[test]
    fn fewer_batches_win_even_when_their_first_cut_is_earlier() {
        // Both 6+8+6 and 8+2+8+2 cost twenty. Start with one list
        // despite having room for two, saving the fourth dispatch.
        let rows = [
            vec![1, 3, 5, 7, 9],
            vec![4, 8],
            vec![10],
            vec![0, 4, 5, 7, 9],
            vec![3, 4, 7, 8],
            vec![10],
        ];
        assert_eq!(partition(&rows, 7), Ok(vec![0..1, 1..4, 4..6]));
    }

    #[test]
    fn repeated_and_empty_lists_still_consume_one_of_32_slots() {
        for row in [vec![], vec![11; 5]] {
            let keys = vec![row; 65];
            assert_eq!(partition(&keys, 32), Ok(vec![0..32, 32..64, 64..65]));
        }
        let mut keys = (0..32).map(|i| vec![[i; 7]]).collect::<Vec<_>>();
        keys.push(vec![[31; 7]]);
        assert_eq!(partition(&keys, 32), Ok(vec![0..31, 31..33]));
        let mut one_more = [31; 7];
        one_more[6] += 1;
        keys[32][0] = one_more;
        assert_eq!(partition(&keys, 32), Ok(vec![0..32, 32..33]));
    }

    // Independent exhaustive oracle. Enumerate every cut mask and rebuild
    // each union from scratch. Random lists may contain duplicate keys.
    fn exhaustive(rows: &[Vec<u8>], limit: usize) -> Vec<Range<usize>> {
        (0..1usize << (rows.len() - 1))
            .filter_map(|mask| {
                let mut start = 0;
                let mut cost = 0;
                let mut ranges = Vec::new();
                for end in 1..=rows.len() {
                    if end != rows.len() && mask & (1 << (end - 1)) == 0 {
                        continue;
                    }
                    let keys: BTreeSet<_> = rows[start..end].iter().flatten().collect();
                    if keys.len() > limit {
                        return None;
                    }
                    cost += keys.len() + 1;
                    ranges.push(start..end);
                    start = end;
                }
                let cuts = ranges.iter().map(|r| Reverse(r.end)).collect::<Vec<_>>();
                Some(((cost, ranges.len(), cuts), ranges))
            })
            .min_by_key(|(score, _)| score.clone())
            .unwrap()
            .1
    }

    #[test]
    fn generated_boundaries_match_all_cut_masks_and_permuted_keys() {
        let mut state = 0xa2f9_7ec1_u32;
        let mut draw = |bound| {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            (state >> 8) as usize % bound
        };
        for trial in 0..512 {
            let limit = 1 + draw(7);
            let mut rows = (0..1 + draw(9))
                .map(|_| (0..draw(1 + limit)).map(|_| draw(9) as u8).collect())
                .collect::<Vec<_>>();
            let expected = exhaustive(&rows, limit);
            assert_eq!(partition(&rows, limit).unwrap(), expected, "trial {trial}");
            for row in &mut rows {
                row.reverse();
            }
            assert_eq!(partition(&rows, limit).unwrap(), expected, "trial {trial}");
        }
    }
}
