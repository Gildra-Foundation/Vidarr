//! Index a complete Retail snapshot in original provider order.
//! Physical offers remain separate even when they request the same
//! catalog entry. Unsupported affordable rows still count for coverage.
use super::{index, integer, modifiers, Result};
use std::collections::HashMap;

#[derive(Eq, PartialEq, Hash)]
struct Variant {
    item: u64,
    context: u64,
    bonuses: Vec<u64>,
    modifiers: Vec<(u64, u64)>,
}

pub fn market(mut data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[budget, count] = args else {
        return Err(());
    };
    let n = index(count)?;
    if n > data.len() / 5 || out.len() <= n {
        return Err(());
    }
    let mut ids = Vec::with_capacity(n);
    let mut groups = HashMap::<Variant, usize>::with_capacity(n);
    for dest in &mut out[1..=n] {
        let &[cost, item, context, bonuses, mods] = data.get(..5).ok_or(())? else {
            return Err(());
        };
        let extras = index(bonuses)?;
        let pairs = index(mods)?;
        data = &data[5..];
        if extras > data.len() || pairs > (data.len() - extras) / 2 {
            return Err(());
        }
        let (raw, tail) = data.split_at(extras);
        let (attributes, tail) = tail.split_at(2 * pairs);
        data = tail;
        if !(cost <= budget) {
            *dest = 0.;
            continue;
        }
        let item = integer(item)?;
        ids.push(item);
        if !modifiers::known(attributes) {
            *dest = -1.;
            continue;
        }
        let mut bonuses = raw
            .iter()
            .copied()
            .map(integer)
            .collect::<Result<Vec<_>>>()?;
        bonuses.sort_unstable();
        let mut modifiers: Vec<_> = attributes
            .chunks_exact(2)
            .map(|p| (p[0] as u64, p[1] as u64))
            .collect();
        modifiers.sort_unstable();
        let variant = Variant {
            item,
            context: context.to_bits(),
            bonuses,
            modifiers,
        };
        let next = groups.len() + 1;
        *dest = *groups.entry(variant).or_insert(next) as f64;
    }
    if !data.is_empty() {
        return Err(());
    }
    out[0] = ids.len() as f64;
    ids.sort_unstable();
    ids.dedup();
    let end = 1 + n + ids.len();
    if end > out.len() {
        return Err(());
    }
    for (cell, id) in out[1 + n..].iter_mut().zip(ids) {
        *cell = id as f64;
    }
    Ok(end)
}

// Unknown summaries follow wearable requirements, before over-level hints.
// Only the simulator's resolved facts may disqualify an item. Ties retain
// provider arrival order, even after adding variants to an existing cursor.
pub fn priority(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[level] = args else { return Err(()) };
    if data.len() % 2 != 0 || out.len() < data.len() / 2 {
        return Err(());
    }
    let mut order: Vec<_> = data
        .chunks_exact(2)
        .enumerate()
        .map(|(i, row)| {
            let requirement = row[0];
            let fit = if requirement > 0. && requirement <= level {
                level - requirement
            } else {
                f64::INFINITY
            };
            (i, fit, requirement > level, row[1])
        })
        .collect();
    order.sort_unstable_by(|a, b| {
        a.1.total_cmp(&b.1)
            .then_with(|| a.2.cmp(&b.2))
            .then_with(|| b.3.total_cmp(&a.3))
            .then_with(|| a.0.cmp(&b.0))
    });
    for (dest, row) in out.iter_mut().zip(order) {
        *dest = row.0 as f64
    }
    Ok(data.len() / 2)
}
