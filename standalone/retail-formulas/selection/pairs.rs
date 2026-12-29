//! Combine two disjoint slots of validated, stat-only offers. A caller must
//! have resolved eligibility and stock. Equal sums must be interchangeable
//! for every subsequent decision, including slot and uniqueness constraints.
use std::{
    cmp::Reverse,
    collections::{binary_heap::PeekMut, BinaryHeap},
    iter,
};

#[derive(Clone, Copy, Debug)]
pub struct Offer<const N: usize> {
    pub lot: u64,
    pub price: u64,
    pub stats: [u32; N],
}

/// Ties on total price always prefer the smaller lot IDs in input slot order.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Cart {
    pub price: u64,
    pub lots: [u64; 2],
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Group<const N: usize> {
    /// Widen before addition. Two u32 values need up to 33 bits.
    pub stats: [u64; N],
    pub cheapest: Cart,
    /// Number of affordable pairs including all equivalent alternatives.
    pub count: u128,
}

type Cursor<const N: usize> = Reverse<([u64; N], Cart, usize, usize)>;

/// The heap starts with one cursor per affordable row of the shorter
/// input. During the merge each cursor is only replaced or removed.
fn streams<'a, const N: usize>(
    left: &'a [Offer<N>],
    right: &'a [Offer<N>],
    budget: u64,
) -> (
    BinaryHeap<Cursor<N>>,
    impl Fn(usize, usize) -> Option<Cursor<N>> + 'a,
) {
    let flipped = left.len() > right.len();
    let (rows, cols) = if flipped {
        (right, left)
    } else {
        (left, right)
    };
    let mut columns: Vec<_> = cols.iter().filter(|o| o.price <= budget).collect();
    columns.sort_unstable_by_key(|o| o.stats);
    let cursor = move |i: usize, from: usize| {
        let row = rows[i];
        let available = budget.checked_sub(row.price)?;
        let j = (from..columns.len()).find(|&j| columns[j].price <= available)?;
        let col = columns[j];
        let stats = std::array::from_fn(|k| u64::from(row.stats[k]) + u64::from(col.stats[k]));
        let lots = if flipped {
            [col.lot, row.lot]
        } else {
            [row.lot, col.lot]
        };
        let cart = Cart {
            price: row.price + col.price,
            lots,
        };
        Some(Reverse((stats, cart, i, j)))
    };
    let heap = (0..rows.len()).filter_map(|i| cursor(i, 0)).collect();
    (heap, cursor)
}

/// Stream affordable groups in lexicographic stat order. Adding a fixed
/// row to sorted columns preserves their order, even after skipping costly
/// columns. Merge with one cursor per row and retain only the current group.
/// No storage grows with the number of unique pairs or their multiplicity.
pub fn disjoint<'a, const N: usize>(
    left: &'a [Offer<N>],
    right: &'a [Offer<N>],
    budget: u64,
) -> impl Iterator<Item = Group<N>> + 'a {
    let (mut heap, cursor) = streams(left, right, budget);
    iter::from_fn(move || {
        let &Reverse((stats, mut cheapest, ..)) = heap.peek()?;
        let mut count = 0;
        while let Some(mut slot) = heap.peek_mut() {
            let Reverse((current, cart, i, j)) = *slot;
            if current != stats {
                break;
            }
            cheapest = cheapest.min(cart);
            count += 1;
            if let Some(next) = cursor(i, j + 1) {
                *slot = next;
            } else {
                PeekMut::pop(slot);
            }
        }
        Some(Group {
            stats,
            cheapest,
            count,
        })
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;

    #[test]
    fn heap_holds_only_affordable_rows_of_the_shorter_slot() {
        let lot = |id, price| Offer {
            lot: id,
            price,
            stats: [id as u32],
        };
        let short = [lot(1, 1), lot(2, 2), lot(3, 3)];
        let long: Vec<_> = (4..4100).map(|id| lot(id, 1)).collect();
        for (budget, expected) in [(0, 0), (1, 0), (2, 1), (3, 2), (4, 3)] {
            assert_eq!(streams(&short, &long, budget).0.len(), expected);
            assert_eq!(streams(&long, &short, budget).0.len(), expected);
        }
    }

    #[test]
    fn generated_pairs_agree_with_exhaustive_search_under_reordering() {
        let mut seed = 0xa127_e92e_u32;
        let mut draw = |n| {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            (seed >> 8) % n
        };
        for trial in 0..512 {
            let mut slot = |base| {
                (0..draw(23))
                    .map(|k| Offer {
                        lot: base + u64::from(k),
                        price: u64::from(draw(9)),
                        stats: [draw(3), draw(3), draw(3)],
                    })
                    .collect::<Vec<_>>()
            };
            let mut a = slot(100u64);
            let mut b = slot(200u64);
            let budget = u64::from(draw(17));
            let mut oracle = BTreeMap::new();
            for x in &a {
                for y in &b {
                    let cost = x.price + y.price;
                    if cost <= budget {
                        let stats = std::array::from_fn(|i| u64::from(x.stats[i] + y.stats[i]));
                        let choices = oracle.entry(stats).or_insert_with(Vec::new);
                        choices.push((cost, x.lot, y.lot));
                    }
                }
            }
            let expected: Vec<_> = oracle
                .into_iter()
                .map(|(stats, choices)| {
                    let (price, l, r) = *choices.iter().min().unwrap();
                    Group {
                        stats,
                        cheapest: Cart {
                            price,
                            lots: [l, r],
                        },
                        count: choices.len() as u128,
                    }
                })
                .collect();
            for _ in 0..2 {
                let actual = disjoint(&a, &b, budget).collect::<Vec<_>>();
                assert_eq!(actual, expected, "trial {trial}");
                a.reverse();
                b.reverse();
            }
        }
    }

    #[test]
    fn exact_budget_boundary_never_wraps_prices_or_stats() {
        let lot = |id, price| Offer {
            lot: id,
            price,
            stats: [u32::MAX],
        };
        let left = [lot(10, u64::MAX - 1), lot(11, u64::MAX)];
        let right = [lot(12, 1)];
        assert_eq!(disjoint(&left, &right, u64::MAX - 1).next(), None);
        let all: Vec<_> = disjoint(&left, &right, u64::MAX).collect();
        assert_eq!(
            all,
            [Group {
                stats: [u64::from(u32::MAX) * 2],
                cheapest: Cart {
                    price: u64::MAX,
                    lots: [10, 12]
                },
                count: 1,
            }]
        );
    }
}
