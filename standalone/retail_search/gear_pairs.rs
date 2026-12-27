//! Stream every affordable two-slot replacement. Each variant is represented
//! by its cheapest physical copy and the second price for a repeated purchase.
//! The caller verifies the base, slot eligibility, distinct auction IDs and
//! consistency of shared variants before sending a market.
use std::io::{self, Read};
mod gear_frontier;
use gear_frontier::{Search, Signal};

#[derive(Clone, Copy, Default)]
struct Rule {
    id: u64,
    unique: bool,
    category: u64,
    limit: u64,
}

#[derive(Clone, Copy, Default)]
struct Offer {
    rule: Rule,
    auction: u64,
    cost: u64,
    second: u64,
    level: u64,
    direct: bool,
    signal: Signal,
}

impl Rule {
    fn conflicts(self, other: Self) -> bool {
        self.id == other.id && (self.unique || other.unique)
    }

    // Remaining room in this category after both old hosts have left.
    fn capacity(self, retained: &[Self]) -> u64 {
        let mut limit = self.limit;
        let mut count = 0;
        for &r in retained {
            if self.conflicts(r) {
                return 0;
            }
            if self.category != 0 && self.category == r.category {
                count += 1;
                limit = limit.min(r.limit);
            }
        }
        if self.category == 0 {
            2
        } else {
            limit.saturating_sub(count)
        }
    }
}

#[derive(Default, Debug)]
struct Coverage {
    incompatible: u64,
    out_of_stock: u64,
    over_budget: u64,
    direct: u64,
    native: u64,
    repeat: u64,
}

// No allocation per pair. The callback may keep a small frontier or emit
// exact receipts. A zero-based index belongs to the original slot slice.
fn visit(
    retained: &[Rule],
    left: &[Offer],
    right: &[Offer],
    budget: u64,
    mut accept: impl FnMut(usize, usize, u64),
) -> Coverage {
    let mut coverage = Coverage::default();
    let capacities: Vec<_> = right.iter().map(|b| b.rule.capacity(retained)).collect();
    for (i, &a) in left.iter().enumerate() {
        let room = a.rule.capacity(retained);
        for (j, (&b, &free)) in right.iter().zip(&capacities).enumerate() {
            if room == 0
                || free == 0
                || a.rule.conflicts(b.rule)
                || (a.rule.category != 0
                    && a.rule.category == b.rule.category
                    && room.min(free) < 2)
            {
                coverage.incompatible += 1;
                continue;
            }
            let repeated = a.auction == b.auction;
            let price = if repeated { b.second } else { b.cost };
            if price == 0 {
                coverage.out_of_stock += 1;
            } else if a.cost > budget || price > budget - a.cost {
                coverage.over_budget += 1;
            } else {
                if a.direct && b.direct {
                    coverage.direct += 1;
                } else {
                    coverage.native += 1;
                }
                coverage.repeat += u64::from(repeated);
                accept(i, j, a.cost + price);
            }
        }
    }
    coverage
}

fn read_rule(next: &mut impl FnMut() -> u64) -> Rule {
    let rule = Rule {
        id: next(),
        unique: next() != 0,
        category: next(),
        limit: next(),
    };
    assert!(rule.id > 0 && (rule.category == 0 || rule.limit > 0));
    rule
}

fn main() {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text).unwrap();
    let mut fields = text.split_whitespace();
    let mut next = || fields.next().unwrap().parse::<u64>().unwrap();
    let budget = next();
    let count = next() as usize;
    let base: Vec<_> = (0..count).map(|_| read_rule(&mut next)).collect();
    let mut slots: Vec<Vec<_>> = (0..count)
        .map(|_| {
            (0..next())
                .map(|_| {
                    let offer = Offer {
                        rule: read_rule(&mut next),
                        auction: next(),
                        cost: next(),
                        second: next(),
                        level: next(),
                        direct: next() != 0,
                        signal: Signal::default(),
                    };
                    assert!(
                        offer.cost > 0
                            && offer.auction > 0
                            && (offer.second == 0 || offer.cost <= offer.second)
                    );
                    offer
                })
                .collect()
        })
        .collect();
    let rank = match std::env::args().nth(1).as_deref() {
        None => None,
        Some(mode @ ("--project" | "--catalogs")) => {
            let shared = next();
            for group in &mut slots {
                let size = group.len();
                for offer in group {
                    // The signed logarithmic score is transferred as two's complement.
                    let value = next() as i64;
                    let class = usize::try_from(next()).unwrap();
                    assert!(class < size);
                    let catalog = if mode == "--catalogs" {
                        u8::try_from(next()).unwrap()
                    } else {
                        0
                    };
                    offer.signal = Signal {
                        value,
                        class,
                        catalog,
                    };
                }
            }
            Some(shared)
        }
        _ => panic!("expected --project, --catalogs or no arguments"),
    };
    assert!(fields.next().is_none());

    for x in 0..count {
        for y in x + 1..count {
            let retained: Vec<_> = base
                .iter()
                .enumerate()
                .filter(|(i, _)| *i != x && *i != y)
                .map(|(_, r)| *r)
                .collect();
            let (left, right) = (&slots[x], &slots[y]);
            let mut search = rank.map(|category| Search::new(left, right, category));
            let mut best = None;
            let c = visit(&retained, left, right, budget, |i, j, cost| {
                if let Some(search) = &mut search {
                    search.consider(left[i], right[j], i, j, cost);
                }
                let key = (
                    std::cmp::Reverse(left[i].level + right[j].level),
                    cost,
                    i,
                    j,
                );
                if best.is_none_or(|old| key < old) {
                    best = Some(key);
                }
            });
            let (i, j, cost) = best.map_or((0, 0, 0), |(_, cost, i, j)| (i + 1, j + 1, cost));
            println!(
                "{x} {y} {} {} {} {} {} {} {i} {j} {cost}",
                c.incompatible, c.out_of_stock, c.over_budget, c.direct, c.native, c.repeat
            );
            if let Some(search) = search {
                search.emit()
            }
        }
    }
}
