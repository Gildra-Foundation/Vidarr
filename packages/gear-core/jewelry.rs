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

// Precompute each certified enchant/gem pairing once. Rows contain the
// rating coordinate and already rounded amount from the pinned DBC.
pub fn matrix(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[n] = args else { return Err(()) };
    let n = index(n)?;
    if data.len() % 2 != 0 || n > data.len() / 2 {
        return Err(());
    }
    let (enchants, gems) = data.split_at(2 * n);
    let len = enchants.len().checked_mul(gems.len()).ok_or(())?;
    if len > out.len() {
        return Err(());
    }
    out[..len].fill(0.);
    let mut rows = out[..len].chunks_exact_mut(4);
    for e in enchants.chunks_exact(2) {
        for g in gems.chunks_exact(2) {
            let row = rows.next().ok_or(())?;
            for effect in [e, g] {
                *row.get_mut(index(effect[0])?).ok_or(())? += integer(effect[1])? as f64;
            }
        }
    }
    Ok(len)
}

// The score cache needs integer totals and the sorted multiset of
// descriptions. Never replace a color count with a mere presence bit.
pub fn totals(data: &[f64], out: &mut [f64]) -> Result<usize> {
    if data.len() % 5 != 0 || out.len() < 4 + data.len() / 5 {
        return Err(());
    }
    out[..4].fill(0.);
    let mut count = 4;
    for row in data.chunks_exact(5) {
        for j in 0..4 {
            out[j] += integer(row[j])? as f64;
            integer(out[j])?;
        }
        if row[4] != 0. {
            out[count] = integer(row[4])? as f64;
            count += 1;
        }
    }
    out[4..count].sort_unstable_by(f64::total_cmp);
    Ok(count)
}

// A pair of scrolls adds at most 58 in one coordinate. The legacy scroll
// code has the opposite byte order to the joint jewelry index, by design.
pub fn scrolls(data: &[f64], out: &mut [f64]) -> Result<usize> {
    if data.len() % 2 != 0 || out.len() < data.len() / 2 {
        return Err(());
    }
    for (row, dst) in data.chunks_exact(2).zip(out) {
        let rank = index(row[0])?;
        let (axis, amount) = if row[1] < 0. {
            (rank % 4, 1 + rank / 4)
        } else {
            (rank, index(row[1])?)
        };
        if axis >= 4 || amount > 29 {
            return Err(());
        }
        *dst = (amount << (7 * axis)) as f64;
    }
    Ok(data.len() / 2)
}

pub fn powers(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[count] = args else { return Err(()) };
    let n = index(count)?;
    if n > data.len() || out.len() < 2 {
        return Err(());
    }
    let (rings, hands) = data.split_at(n);
    out[0] = rings.iter().sum();
    out[1] = if hands.len() == 2 {
        hands[0] + hands[1]
    } else {
        0.
    };
    integer(out[0])?;
    integer(out[1])?;
    Ok(2)
}

// Compile direct translations between physical sockets. Equal simulator
// effects alone do not prove interchangeable purchases. Every translation
// must match the auction SKU too. Unavailable installations stay at -1.
pub fn exchange_index(rows: &[f64], shape: &[f64], out: &mut [f64]) -> Result<usize> {
    if shape.len() % 2 != 0 || shape.len() > 360 || rows.len() % 4 != 0 || out.len() < 2 {
        return Err(());
    }
    let mut keys = vec![HashMap::new(); shape.len() / 2];
    for row in rows.chunks_exact(4) {
        let axis = index(row[0])?;
        let map = keys.get_mut(axis).ok_or(())?;
        let pos = index(row[1])?;
        if pos >= index(shape[2 * axis + 1])? {
            return Err(());
        }
        map.insert((integer(row[2])?, integer(row[3])?), pos);
    }
    let mut size = 2;
    let mut pairs = 0;
    let mut scroll = None;
    let mut gems = false;
    for (a, left) in keys.iter().enumerate() {
        if left.len() < 2 {
            continue;
        }
        for (b, right) in keys.iter().enumerate().skip(a + 1) {
            if shape[2 * a] != shape[2 * b] || right.len() < 2 {
                continue;
            }
            let matches = left
                .iter()
                .filter_map(|(k, &i)| right.get(k).map(|&j| (i, j)));
            if matches.clone().take(2).count() < 2 {
                continue;
            }
            let (x, y) = (index(shape[2 * a + 1])?, index(shape[2 * b + 1])?);
            let block = out
                .get_mut(size..)
                .and_then(|v| v.get_mut(..4usize.checked_add(x)?.checked_add(y)?))
                .ok_or(())?;
            block[..4].copy_from_slice(&[a as f64, b as f64, x as f64, y as f64]);
            block[4..].fill(-1.);
            for (i, j) in matches {
                block[4 + i] = j as f64;
                block[4 + x + j] = i as f64;
            }
            if shape[2 * a] < 0. {
                scroll.get_or_insert(pairs);
            } else {
                gems = true
            }
            size += block.len();
            pairs += 1;
        }
    }
    out[0] = pairs as f64;
    out[1] = if gems {
        scroll.map_or(-1., |i| i as f64)
    } else {
        -1.
    };
    Ok(size)
}

pub fn exchanges(table: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[pairs, scroll, ref blocks @ ..] = table else {
        return Err(());
    };
    let &[joint, ref digits @ ..] = args else {
        return Err(());
    };
    if digits.is_empty() || digits.len() > 180 {
        return Err(());
    }
    let mut written = 0;
    let mut combined = None;
    // Keep the original order of all singles, then scroll + gem exchanges.
    for pass in 0..2 {
        if pass == 1 && combined.is_none() {
            break;
        }
        let mut next = blocks;
        for i in 0..index(pairs)? {
            let &[a, b, x, y, ref rest @ ..] = next else {
                return Err(());
            };
            let (a, b, x, y) = (index(a)?, index(b)?, index(x)?, index(y)?);
            let (to_right, tail) = rest.split_at_checked(x).ok_or(())?;
            let (to_left, tail) = tail.split_at_checked(y).ok_or(())?;
            next = tail;
            if pass == 1 && scroll == i as f64 {
                continue;
            }
            let mut source = digits;
            if pass == 1 {
                let pos = combined.ok_or(())?;
                source = &out[pos..pos + digits.len()];
            }
            let left = *source.get(a).ok_or(())?;
            let right = *source.get(b).ok_or(())?;
            let new_left = *to_left.get(index(right)?).ok_or(())?;
            let new_right = *to_right.get(index(left)?).ok_or(())?;
            if new_left < 0. || new_right < 0. || new_left == left {
                continue;
            }
            if written + digits.len() > out.len() {
                return Err(());
            }
            if pass == 0 {
                out[written..written + digits.len()].copy_from_slice(digits);
                if joint != 0. && scroll == i as f64 {
                    combined = Some(written)
                }
            } else {
                let pos = combined.ok_or(())?;
                out.copy_within(pos..pos + digits.len(), written);
            }
            out[written + a] = new_left;
            out[written + b] = new_right;
            written += digits.len();
        }
    }
    Ok(written)
}
