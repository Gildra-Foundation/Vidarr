//! Numeric effect symbols originate in the snapshot adapter. Equality is
//! exact within this call, and no interned ID survives snapshot replacement.
use super::{index, Result};
use std::collections::HashMap;

pub fn group(rows: &[f64], slots: &[f64], out: &mut [f64]) -> Result<usize> {
    if rows.len() % 2 != 0 || out.len() < rows.len() {
        return Err(());
    }
    let mut groups = HashMap::<(usize, usize), usize>::with_capacity(rows.len() / 2);
    let mut counts = vec![0; slots.len()];
    let axes = slots
        .iter()
        .enumerate()
        .map(|(i, &s)| Ok((index(s)?, i)))
        .collect::<Result<HashMap<_, _>>>()?;
    for (row, dst) in rows.chunks_exact(2).zip(out.chunks_exact_mut(2)) {
        let slot = index(row[0])?;
        if let Some(&axis) = axes.get(&slot) {
            let next = groups.entry((axis, index(row[1])?)).or_insert_with(|| {
                let next = counts[axis];
                counts[axis] += 1;
                next
            });
            dst.copy_from_slice(&[axis as f64, *next as f64]);
        } else {
            dst.copy_from_slice(&[-1., -1.]);
        }
    }
    Ok(rows.len())
}

// The receipt compares pipe-separated IDs by raw UTF-16. Any delimiter or
// prefix collision invalidates an equal-price replacement in a larger set.
pub fn receipt_order(mut data: &[f64], out: &mut [f64]) -> Result<usize> {
    let mut ids = Vec::new();
    let mut stable = true;
    while let Some((&length, rest)) = data.split_first() {
        let n = index(length)?;
        let id = rest.get(..n).ok_or(())?;
        stable &= !id.contains(&124.);
        ids.push((id, ids.len()));
        data = &rest[n..];
    }
    if out.len() <= ids.len() {
        return Err(());
    }
    ids.sort_unstable_by(|a, b| a.0.partial_cmp(b.0).unwrap_or(std::cmp::Ordering::Equal));
    let mut rank = 0;
    for (i, &(id, origin)) in ids.iter().enumerate() {
        if i > 0 {
            let prev = ids[i - 1].0;
            stable &= !id.starts_with(prev);
            rank += usize::from(prev != id);
        }
        out[origin + 1] = rank as f64;
    }
    out[0] = u8::from(stable) as f64;
    Ok(ids.len() + 1)
}

// A replacement must remain purchasable for EVERY legal completion. Do not
// substitute an item or lot that can also occupy a different slot.
pub fn independent(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let Some((&spec, worn)) = args.split_first() else {
        return Err(());
    };
    if worn.len() % 2 != 0 || rows.len() % 5 != 0 || out.len() < rows.len() / 5 {
        return Err(());
    }
    let mut items = HashMap::new();
    let mut lots = HashMap::new();
    let note = |map: &mut HashMap<usize, Option<usize>>, id: f64, slot: f64| -> Result<()> {
        let here = Some(index(slot)?);
        let entry = map.entry(index(id)?).or_insert(here);
        if *entry != here {
            *entry = None
        }
        Ok(())
    };
    for row in worn.chunks_exact(2) {
        note(&mut items, row[1], row[0])?
    }
    for row in rows.chunks_exact(5) {
        note(&mut items, row[1], row[0])?;
        note(&mut lots, row[2], row[0])?;
    }
    let mut n = 0;
    for (i, row) in rows.chunks_exact(5).enumerate() {
        if row[3] == spec
            && row[4] == 1.
            && items[&index(row[1])?].is_some()
            && lots[&index(row[2])?].is_some()
        {
            out[n] = i as f64;
            n += 1;
        }
    }
    Ok(n)
}

pub fn dominated(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[stable] = args else { return Err(()) };
    if rows.len() % 4 != 0 || out.len() < rows.len() / 2 {
        return Err(());
    }
    let mut best = HashMap::<usize, &[f64]>::new();
    for row in rows.chunks_exact(4) {
        let cheapest = best.entry(index(row[1])?).or_insert(row);
        if row[2] < cheapest[2] || (row[2] == cheapest[2] && row[3] < cheapest[3]) {
            *cheapest = row
        }
    }
    let mut n = 0;
    for row in rows.chunks_exact(4) {
        let witness = best[&index(row[1])?];
        if row[2] > witness[2] || (stable == 1. && row[3] != witness[3]) {
            out[n..n + 2].copy_from_slice(&[row[0], witness[0]]);
            n += 2;
        }
    }
    Ok(n)
}
