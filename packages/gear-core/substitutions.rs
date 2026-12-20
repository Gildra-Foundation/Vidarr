//! Strict dominance certificates for consumables. All prices are copper.
//! The marginal bound includes purchases later pruned or restricted on a
//! different axis. A single position can consume a SKU at most once.
use super::{index, integer, Result};
use std::collections::{HashMap, HashSet};

const RETAINED: usize = 1;
const UNIQUE: usize = 2;
const RESTRICTED: usize = 4;
const GEM: u64 = 2;

// Rows: position, SKU, kind, simulator ID, flags, certified effect (NaN if unknown).
// Return last marginal price, disposition (0 excluded, 1 allowed, 2 dominated),
// and whether any instance of the same kind/ID is unique-equipped.
pub fn marginal(data: &[f64], mut prices: &[f64], out: &mut [f64]) -> Result<usize> {
    if data.len() % 6 != 0 || out.len() < data.len() / 2 {
        return Err(());
    }
    let mut unique = HashSet::new();
    let mut seen = HashSet::new();
    let mut demand = HashMap::<u64, u64>::new();
    for row in data.chunks_exact(6) {
        let flags = index(row[4])?;
        if flags & UNIQUE != 0 {
            unique.insert((integer(row[2])?, integer(row[3])?));
        }
        let sku = integer(row[1])?;
        if sku != 0 && flags & RETAINED == 0 && seen.insert((integer(row[0])?, sku)) {
            *demand.entry(sku).or_default() += 1;
        }
    }
    let mut bounds = HashMap::new();
    while !prices.is_empty() {
        let &[sku, n] = prices.get(..2).ok_or(())? else {
            return Err(());
        };
        let sku = integer(sku)?;
        let mut needed = *demand.get(&sku).ok_or(())?;
        let n = index(n)?;
        prices = &prices[2..];
        if n == 0 || n > prices.len() / 2 {
            return Err(());
        }
        let mut last = f64::INFINITY;
        for tier in prices[..n * 2].chunks_exact(2) {
            needed = needed.saturating_sub(integer(tier[1])?);
            if needed == 0 {
                last = tier[0];
                break;
            }
        }
        bounds.insert(sku, (prices[0], last));
        prices = &prices[n * 2..];
    }
    let mut best = HashMap::<_, f64>::new();
    let mut eligible = Vec::new();
    for (i, row) in data.chunks_exact(6).enumerate() {
        let (sku, kind, sim, flags) = (
            integer(row[1])?,
            integer(row[2])?,
            integer(row[3])?,
            index(row[4])?,
        );
        let id_unique = unique.contains(&(kind, sim));
        let result = &mut out[i * 3..i * 3 + 3];
        result.copy_from_slice(&[0., 0., id_unique as u8 as f64]);
        if sku == 0 || flags & RETAINED != 0 {
            continue;
        }
        let &(lower, upper) = bounds.get(&sku).ok_or(())?;
        result[0] = upper;
        let certified = row[5].is_finite();
        if flags & (UNIQUE | RESTRICTED) != 0
            || (certified && id_unique)
            || (kind == GEM && (!certified || sku != sim))
        {
            continue;
        }
        let key = (
            integer(row[0])?,
            if certified { row[5] } else { row[3] }.to_bits(),
        );
        let price = best.entry(key).or_insert(f64::INFINITY);
        *price = price.min(upper);
        eligible.push((i, key, lower));
    }
    for (i, key, lower) in eligible {
        out[i * 3 + 1] = if best[&key] < lower { 2. } else { 1. };
    }
    Ok(data.len() / 2)
}

// Each row holds the plain effect, first and last price and one conditional
// effect for every enchant. A completion may use a different cheaper witness
// for each enchant. Never mix plain effects or use an unknown conditional ID.
pub fn conditional(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[width] = args else { return Err(()) };
    let width = index(width)?;
    if width == 0 || width > data.len() || data.len() % (3 + width) != 0 {
        return Err(());
    }
    let count = data.len() / (3 + width);
    if out.len() < count * (1 + width) {
        return Err(());
    }
    let mut best = HashMap::<_, f64>::new();
    for row in data.chunks_exact(3 + width) {
        for (e, effect) in row[3..].iter().enumerate().filter(|(_, v)| v.is_finite()) {
            let price = best
                .entry((row[0].to_bits(), e, effect.to_bits()))
                .or_insert(f64::INFINITY);
            *price = price.min(row[2]);
        }
    }
    for (row, proof) in data
        .chunks_exact(3 + width)
        .zip(out.chunks_exact_mut(1 + width))
    {
        proof[0] = 1.;
        for (e, effect) in row[3..].iter().enumerate() {
            let cheaper = best
                .get(&(row[0].to_bits(), e, effect.to_bits()))
                .is_some_and(|&p| p < row[1]);
            proof[e + 1] = cheaper as u8 as f64;
            if !cheaper {
                proof[0] = 0.;
            }
        }
    }
    Ok(count * (1 + width))
}
