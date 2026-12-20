//! Strict substitutions across one or two rings and an optional neck gem.
//! At most 34 points per coordinate per ring plus five from a neck gem.
//! Base 128 leaves all four coordinates independent even after addition.
use super::{index, integer, Result};
use std::collections::HashMap;

fn rating(row: &[f64], max: u64) -> Result<u64> {
    let mut key = 0;
    for &value in &row[..4] {
        let v = integer(value)?;
        if v > max {
            return Err(());
        }
        key = 128 * key + v;
    }
    Ok(key)
}

// Input rows: four ratings, first price, marginal price, paid flag.
// For each gem/scroll pair return the key, guaranteed saving, dominated bit,
// and emit each distinct upper bound only once, including a paid-only one.
pub fn hosts(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[n] = args else { return Err(()) };
    let n = index(n)?;
    if data.len() % 7 != 0 || n > data.len() / 7 {
        return Err(());
    }
    let (gems, scrolls) = data.split_at(n * 7);
    let len = n
        .checked_mul(scrolls.len() / 7)
        .and_then(|v| v.checked_mul(5))
        .ok_or(())?;
    if len > out.len() {
        return Err(());
    }
    let mut best = HashMap::<u64, (f64, f64, usize)>::new();
    let mut output = out[..len].chunks_exact_mut(5).enumerate();
    for gem in gems.chunks_exact(7) {
        let key = rating(gem, 5)?;
        for scroll in scrolls.chunks_exact(7) {
            let k = key + rating(scroll, 29)?;
            let (i, row) = output.next().ok_or(())?;
            let lower = gem[4] + scroll[4];
            let upper = gem[5] + scroll[5];
            row.copy_from_slice(&[
                k as f64,
                if integer(lower).is_ok() { lower } else { -1. },
                0.,
                f64::INFINITY,
                f64::INFINITY,
            ]);
            let entry = best.entry(k).or_insert((f64::INFINITY, f64::INFINITY, i));
            if integer(upper).is_ok() {
                entry.0 = entry.0.min(upper);
                if scroll[6] != 0. {
                    entry.1 = entry.1.min(upper)
                }
            }
        }
    }
    for row in out[..len].chunks_exact_mut(5) {
        row[2] = (best[&(row[0] as u64)].0 < row[1]) as u8 as f64;
    }
    for (all, paid, i) in best.into_values() {
        out[5 * i + 3] = all;
        out[5 * i + 4] = paid
    }
    Ok(len)
}

// Sorted price table for two ring hosts, followed by neck alternatives.
// Build lazily, once per page. A single host uses the identity (0,0).
pub fn combine(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[n, m] = args else { return Err(()) };
    let (n, m) = (index(n)?, index(m)?);
    if data.len() % 2 != 0 || n > data.len() / 2 || m > data.len() / 2 - n {
        return Err(());
    }
    let (a, rest) = data.split_at(n * 2);
    let (b, neck) = rest.split_at(m * 2);
    let mut best = HashMap::<u64, f64>::new();
    for x in a.chunks_exact(2) {
        for y in b.chunks_exact(2) {
            let price = x[1] + y[1];
            if integer(price).is_err() {
                continue;
            }
            let entry = best.entry(integer(x[0] + y[0])?).or_insert(price);
            *entry = entry.min(price);
        }
    }
    let mut rows: Vec<_> = best.into_iter().collect();
    rows.sort_unstable_by_key(|r| r.0);
    let end = 1 + 2 * rows.len();
    let total = end + neck.len();
    if total > out.len() {
        return Err(());
    }
    out[0] = rows.len() as f64;
    for (row, (key, price)) in out[1..end].chunks_exact_mut(2).zip(rows) {
        row.copy_from_slice(&[key as f64, price]);
    }
    out[end..total].copy_from_slice(neck);
    Ok(total)
}

pub fn cheaper(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[paired, a, x, b, y, c, z] = args else {
        return Err(());
    };
    let (&n, rest) = data.split_first().ok_or(())?;
    let n = index(n)?;
    if n > rest.len() / 2 || rest.len() % 2 != 0 {
        return Err(());
    }
    let (table, neck) = rest.split_at(2 * n);
    let price = |key: f64| {
        let mut lo = 0;
        let mut hi = n;
        while lo < hi {
            let mid = (lo + hi) / 2;
            let k = table[2 * mid];
            if k == key {
                return table[2 * mid + 1];
            }
            if k < key {
                lo = mid + 1
            } else {
                hi = mid
            }
        }
        f64::INFINITY
    };
    let lower = x + y;
    let skip = integer(lower).is_ok()
        && ((paired != 0. && price(a + b) < lower)
            || (c.is_finite()
                && integer(lower + z).is_ok()
                && neck
                    .chunks_exact(2)
                    .any(|gem| price(a + b + c - gem[0]) + gem[1] < lower + z)));
    *out.first_mut().ok_or(())? = skip as u8 as f64;
    Ok(1)
}
