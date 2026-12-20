//! Strictly cheaper alternatives with the same resolved native scaling cap.
//! Price ties keep both receipt identities, including the two-hand stack case.
use super::{index, integer, Result};
use std::collections::{HashMap, HashSet};

// Symbols include the slot, item, level and bonus list. Only collisions
// require the host to serialize the complete native evidence.
pub fn collisions(keys: &[f64], out: &mut [f64]) -> Result<usize> {
    let mut counts = HashMap::<usize, usize>::new();
    if out.len() < keys.len() {
        return Err(());
    }
    for &k in keys {
        if k != 0. {
            *counts.entry(index(k)?).or_default() += 1
        }
    }
    let mut n = 0;
    for (i, &k) in keys.iter().enumerate() {
        if k != 0. && counts[&index(k)?] > 1 {
            out[n] = i as f64;
            n += 1;
        }
    }
    Ok(n)
}

struct Group<'a> {
    number: usize,
    price: u64,
    item: u64,
    lots: &'a [f64],
}

pub fn family(mut input: &[f64], out: &mut [f64]) -> Result<usize> {
    let mut seen = HashSet::new();
    let mut lots = HashMap::new();
    let mut slots = HashMap::<u64, HashSet<usize>>::new();
    let mut families = HashMap::<(usize, usize), Vec<Group>>::new();
    let mut order = Vec::new();
    let mut number = 0;
    while !input.is_empty() {
        let header = input.get(..3).ok_or(())?;
        let (axis, key, width) = (index(header[0])?, index(header[1])?, index(header[2])?);
        let count = width.checked_mul(6).ok_or(())?;
        let rows = input[3..].get(..count).ok_or(())?;
        if width == 0 {
            return Err(());
        }
        input = &input[3 + count..];
        let mut price = u64::MAX;
        for row in rows.chunks_exact(6) {
            let (Ok(lot), Ok(item), Ok(quantity), Ok(cost)) = (
                integer(row[0]),
                integer(row[1]),
                integer(row[4]),
                integer(row[5]),
            ) else {
                return Ok(0);
            };
            let facts = (item, index(row[3])?, quantity, cost);
            if quantity == 0
                || cost == 0
                || !seen.insert((axis, lot))
                || lots.insert(lot, facts).is_some_and(|prior| prior != facts)
            {
                // Inconsistent market metadata disables this proof for the domain.
                return Ok(0);
            }
            slots.entry(item).or_default().insert(index(row[2])?);
            price = price.min(cost);
        }
        if key != 0 {
            let family = families.entry((axis, key)).or_insert_with(|| {
                order.push((axis, key));
                Vec::new()
            });
            family.push(Group {
                number,
                price,
                item: integer(rows[1])?,
                lots: rows,
            });
        }
        number += 1;
    }
    if out.len() < 2 * number {
        return Err(());
    }
    let mut n = 0;
    for (pool, key) in order.into_iter().enumerate() {
        let entries = families.get_mut(&key).ok_or(())?;
        if entries.len() < 2 {
            continue;
        }
        entries.sort_by_key(|row| row.price);
        let mut kept = Vec::<&Group>::new();
        for row in entries {
            let needed = slots[&row.item].len() as u64;
            // Another hand could already be buying this stack for free.
            if needed > 1 && row.lots.chunks_exact(6).any(|l| l[4] != 1.) {
                kept.push(row);
                continue;
            }
            let better = kept.iter().find(|other| {
                if other.price >= row.price {
                    return false;
                }
                other
                    .lots
                    .chunks_exact(6)
                    .filter(|l| l[5] < row.price as f64)
                    .fold(0u64, |sum, l| sum.saturating_add(l[4] as u64))
                    >= needed
            });
            if let Some(substitute) = better {
                out[n..n + 2].copy_from_slice(&[row.number as f64, substitute.number as f64]);
                n += 2;
            } else {
                kept.push(row)
            }
        }
        if kept.len() > 1 && slots[&kept[0].item].eq(&HashSet::from([0, 1])) {
            for group in kept {
                out[n..n + 2].copy_from_slice(&[group.number as f64, -1. - pool as f64]);
                n += 2;
            }
        }
    }
    Ok(n)
}
