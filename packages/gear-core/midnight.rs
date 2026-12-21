//! Original finalist keys distinguish the physical Midnight gems, including
//! their positions. A legacy effect has only one admissible witness per host.
use super::{index, integer, Result};
use std::collections::{HashMap, HashSet};

const INPUT: usize = 11;
const OFFER: usize = 8;
const ORDERS: [[usize; 3]; 5] = [[0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]];

// At most 3 * 85 in each byte. The final byte holds four base-4 counts.
fn signature(row: &[f64]) -> Result<u64> {
    let digit = match integer(row[2])? {
        0 => 0,
        14262 => 1,
        14278 => 4,
        14276 => 16,
        14277 => 64,
        _ => return Err(()),
    };
    let mut key = 0;
    for &amount in &row[3..7] {
        let x = integer(amount)?;
        if x > 85 {
            return Err(());
        }
        key = 256 * key + x;
    }
    Ok(256 * key + digit)
}

pub fn offers(mut data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[a, b, c, mixed] = args else {
        return Err(());
    };
    if out.len() < 3 {
        return Err(());
    }
    let mut cursor = 3;
    for (i, len) in [a, b, c].into_iter().enumerate() {
        let n = index(len)?;
        if n > data.len() / INPUT {
            return Err(());
        }
        let mut ids = HashSet::new();
        let mut legacy = HashMap::<u64, (usize, f64)>::new();
        let start = cursor;
        for row in data[..n * INPUT].chunks_exact(INPUT) {
            let modern = row[2] != 0.;
            if (modern && row[10] != 0.) || (!modern && mixed == 0.) || integer(row[7]).is_err() {
                continue;
            }
            let Ok(key) = signature(row) else { continue };
            if !ids.insert(integer(row[1])?) {
                return Ok(0);
            }
            let r = out.get_mut(cursor..cursor + OFFER).ok_or(())?;
            let active = modern as u8 as f64;
            r.copy_from_slice(&[
                row[0], row[1], key as f64, active, row[7], row[8], row[9], active,
            ]);
            if !modern && row[10] == 0. {
                let best = legacy.entry(key).or_insert((cursor, row[7]));
                if row[7] < best.1 {
                    *best = (cursor, row[7]);
                }
            }
            cursor += OFFER;
        }
        let count = (cursor - start) / OFFER;
        if count == 0 || count > if mixed != 0. { 104 } else { 64 } {
            return Ok(0);
        }
        for (pos, _) in legacy.into_values() {
            out[pos + 7] = 1.;
        }
        out[i] = count as f64;
        data = &data[n * INPUT..];
    }
    if !data.is_empty() {
        return Err(());
    }
    Ok(cursor)
}

struct Table<'a> {
    hosts: [&'a [f64]; 3],
    pairs: &'a [f64],
}
impl<'a> Table<'a> {
    fn parse(data: &'a [f64]) -> Result<Self> {
        let mut rows = data.get(3..).ok_or(())?;
        let mut hosts = [&[][..]; 3];
        for i in 0..3 {
            let n = index(data[i])?;
            if n == 0 || n > 104 || n > rows.len() / OFFER {
                return Err(());
            }
            (hosts[i], rows) = rows.split_at(n * OFFER);
        }
        if rows.len() % 3 != 0 {
            return Err(());
        }
        Ok(Self { hosts, pairs: rows })
    }
    fn get(&self, host: usize, which: f64) -> Result<&'a [f64]> {
        let i = index(which)?;
        if i >= self.hosts[host].len() / OFFER {
            return Err(());
        }
        Ok(&self.hosts[host][i * OFFER..][..OFFER])
    }
    fn selected(&self, args: &[f64]) -> Result<[&'a [f64]; 3]> {
        if args.len() != 9 {
            return Err(());
        }
        Ok([
            self.get(0, args[0])?,
            self.get(1, args[1])?,
            self.get(2, args[2])?,
        ])
    }
    fn third(&self, target: f64) -> Result<f64> {
        let mut ranks = [f64::INFINITY; 3];
        for c in self.hosts[2].chunks_exact(OFFER).filter(|r| r[7] != 0.) {
            let key = target - c[2];
            let mut low = 0;
            let mut high = self.pairs.len() / 3;
            while low < high {
                let mid = (low + high) / 2;
                if self.pairs[3 * mid] < key {
                    low = mid + 1
                } else {
                    high = mid
                }
            }
            for pair in self.pairs[low * 3..]
                .chunks_exact(3)
                .take_while(|r| r[0] == key)
            {
                let p = price(self.get(0, pair[1])?, self.get(1, pair[2])?, c);
                if p >= ranks[2] || integer(p).is_err() {
                    continue;
                }
                ranks[2] = p;
                if ranks[2] < ranks[1] {
                    ranks.swap(1, 2);
                }
                if ranks[1] < ranks[0] {
                    ranks.swap(0, 1);
                }
            }
        }
        Ok(ranks[2])
    }
}

fn price(a: &[f64], b: &[f64], c: &[f64]) -> f64 {
    if a[1] == b[1] {
        if a[1] == c[1] {
            a[6]
        } else {
            a[5] + c[4]
        }
    } else if a[1] == c[1] {
        a[5] + b[4]
    } else if b[1] == c[1] {
        b[5] + a[4]
    } else {
        a[4] + b[4] + c[4]
    }
}

pub fn prepare(data: &[f64], out: &mut [f64]) -> Result<usize> {
    let table = Table::parse(data)?;
    if !table.pairs.is_empty() {
        return Err(());
    }
    let mut pairs = Vec::new();
    for (i, a) in table.hosts[0]
        .chunks_exact(OFFER)
        .enumerate()
        .filter(|(_, r)| r[7] != 0.)
    {
        for (j, b) in table.hosts[1]
            .chunks_exact(OFFER)
            .enumerate()
            .filter(|(_, r)| r[7] != 0.)
        {
            pairs.push((integer(a[2] + b[2])?, i, j));
        }
    }
    pairs.sort_unstable();
    let n = data.len() + pairs.len() * 3;
    if n > out.len() {
        return Err(());
    }
    out[..data.len()].copy_from_slice(data);
    for (row, (key, i, j)) in out[data.len()..].chunks_exact_mut(3).zip(pairs) {
        row.copy_from_slice(&[key as f64, i as f64, j as f64]);
    }
    Ok(n)
}

pub fn source(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let [a, b, c] = Table::parse(data)?.selected(args)?;
    let count = a[3] + b[3] + c[3];
    if count < 2. || (count == 2. && args[3] == 0.) {
        return Ok(0);
    }
    let total = price(a, b, c);
    if integer(total).is_err() {
        return Ok(0);
    }
    let axis = if count == 2. { args[5] } else { args[4] };
    out.get_mut(..3)
        .ok_or(())?
        .copy_from_slice(&[a[2] + b[2] + c[2], total, axis]);
    Ok(3)
}

pub fn cut(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[target, total, axis, weapon, savings, known] = args else {
        return Err(());
    };
    let third = if known.is_nan() {
        Table::parse(data)?.third(target)?
    } else {
        known
    };
    let skip = if third < total {
        axis
    } else if weapon >= 0. && third - total < savings {
        axis.min(weapon)
    } else {
        -1.
    };
    out.get_mut(..2).ok_or(())?.copy_from_slice(&[skip, third]);
    Ok(2)
}

pub fn orders(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let table = Table::parse(data)?;
    let rows = table.selected(args)?;
    if rows.iter().any(|r| r[3] == 0.) {
        return Ok(0);
    }
    let ids = rows.map(|r| r[1]);
    let needed = index(args[3])?;
    if !(2..=3).contains(&needed) {
        return Err(());
    }
    if needed == 3 && (ids[0] == ids[1] || ids[0] == ids[2] || ids[1] == ids[2]) {
        return Ok(0);
    }
    let mut seen = [[0.; 3]; 6];
    seen[0] = ids;
    let mut count = 0;
    'orders: for order in ORDERS {
        let key = order.map(|i| ids[i]);
        if seen[..=count].contains(&key) {
            continue;
        }
        let mut placement = [0.; 3];
        for host in 0..3 {
            let Some(row) = table.hosts[host]
                .chunks_exact(OFFER)
                .find(|r| r[1] == key[host] && r[3] != 0.)
            else {
                continue 'orders;
            };
            placement[host] = row[0];
        }
        out.get_mut(count * 3..count * 3 + 3)
            .ok_or(())?
            .copy_from_slice(&placement);
        count += 1;
        seen[count] = key;
    }
    Ok(if count >= needed { count * 3 } else { 0 })
}
