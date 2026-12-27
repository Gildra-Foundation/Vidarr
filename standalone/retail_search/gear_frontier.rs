//! Preserve the best projected pair at every affordable price, separately for
//! effect coverage and for each amount of a shared category used. This is a
//! search proposal, never a proof of DPS dominance.
use std::collections::BTreeMap;

use super::Offer;

#[derive(Clone, Copy, Default)]
pub struct Signal {
    pub value: i64,
    pub class: usize,
    pub catalog: u8,
}

#[derive(Clone, Copy)]
struct Point {
    score: i64,
    indices: (usize, usize),
}

#[derive(Default)]
struct Frontier(BTreeMap<u64, Point>);

impl Frontier {
    fn insert(&mut self, cost: u64, next: Point) {
        if let Some((&p, old)) = self.0.range(..=cost).next_back() {
            if old.score > next.score
                || (old.score == next.score && (p < cost || old.indices <= next.indices))
            {
                return;
            }
        }
        // Below cost, strictly lower scores. Above, remove exactly the
        // prefix that cannot improve on this price or this score.
        while let Some((&p, item)) = self.0.range(cost..).next() {
            if item.score > next.score {
                break;
            }
            self.0.remove(&p);
        }
        self.0.insert(cost, next);
    }
}

pub struct Search {
    // At most two copies of a category, direct / native.
    // A replacement may unlock different sockets or enchants. Never prune
    // across different pairs of catalogs before pricing enhancements.
    frontiers: Vec<Frontier>,
    catalogs: usize,
    shared: u64,
    seen: Vec<u64>,
    width: usize,
    counts: [u64; 2],
}

impl Search {
    pub fn new(left: &[Offer], right: &[Offer], shared: u64) -> Self {
        let width = |rows: &[Offer]| rows.iter().map(|o| o.signal.class + 1).max().unwrap_or(0);
        let cells = width(left) * width(right);
        let catalogs = |rows: &[Offer]| {
            rows.iter()
                .map(|o| usize::from(o.signal.catalog) + 1)
                .max()
                .unwrap_or(1)
        };
        let count = catalogs(left) * catalogs(right) * 6;
        Search {
            frontiers: (0..count).map(|_| Frontier::default()).collect(),
            catalogs: catalogs(right),
            shared,
            seen: vec![0; cells.div_ceil(64)],
            width: width(right),
            counts: [0; 2],
        }
    }

    pub fn consider(&mut self, a: Offer, b: Offer, i: usize, j: usize, cost: u64) {
        let kind = usize::from(!a.direct || !b.direct);
        let bit = a.signal.class * self.width + b.signal.class;
        let mask = 1u64 << (bit % 64);
        let word = &mut self.seen[bit / 64];
        // Unsupported interactions always retain the original native commands.
        if kind == 1 || *word & mask == 0 {
            self.counts[kind] += 1;
            *word |= mask;
        }
        let count = if self.shared == 0 {
            0
        } else {
            usize::from(a.rule.category == self.shared)
                + usize::from(b.rule.category == self.shared)
        };
        let score = a
            .signal
            .value
            .checked_add(b.signal.value)
            .expect("pair score overflow");
        let tag = usize::from(a.signal.catalog) * self.catalogs + usize::from(b.signal.catalog);
        self.frontiers[tag * 6 + count * 2 + kind].insert(
            cost,
            Point {
                score,
                indices: (i, j),
            },
        );
    }

    pub fn emit(&self) {
        let n: usize = self.frontiers.iter().map(|f| f.0.len()).sum();
        println!("states {} {} {n}", self.counts[0], self.counts[1]);
        for (k, frontier) in self.frontiers.iter().enumerate() {
            for (p, point) in &frontier.0 {
                let (i, j) = point.indices;
                println!("{k} {p} {} {i} {j}", point.score);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn dominance_is_price_sensitive_and_stable() {
        let mut f = Frontier::default();
        for (i, (price, score)) in [
            (4, 0),
            (8, 3),
            (7, 2),
            (10, 4),
            (1, -1),
            (6, 3),
            (5, 0),
            (6, 4),
            (6, 4),
            (2, -2),
        ]
        .into_iter()
        .enumerate()
        {
            f.insert(
                price,
                Point {
                    score,
                    indices: (i, 0),
                },
            );
        }
        let rows: Vec<_> =
            f.0.iter()
                .map(|(&p, v)| (p, v.score, v.indices.0))
                .collect();
        assert_eq!(rows, [(1, -1, 4), (4, 0, 0), (6, 4, 7)]);
    }
}
