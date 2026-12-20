use super::{advance, index, integer, Result};

// Flattened triples: partition, priority, score. Input order resolves all ties.
pub fn rank(data: &[f64], out: &mut [f64]) -> Result<usize> {
    let n = data.len() / 3;
    if n * 3 != data.len() || n > out.len() || data.iter().any(|v| !v.is_finite()) {
        return Err(());
    }
    let mut order: Vec<usize> = (0..n).collect();
    order.sort_unstable_by(|&a, &b| {
        let (i, j) = (a * 3, b * 3);
        data[i]
            .partial_cmp(&data[j])
            .unwrap()
            .then_with(|| data[j + 1].partial_cmp(&data[i + 1]).unwrap())
            .then_with(|| data[j + 2].partial_cmp(&data[i + 2]).unwrap())
            .then(a.cmp(&b))
    });
    for (dst, id) in out.iter_mut().zip(order) {
        *dst = id as f64
    }
    Ok(n)
}

// data = budget, then for each slot: radix including "keep", price and lot family of each
// alternative. Equal nonzero families may share a physical lot.
// args = the current mixed-radix position. No product of radices is needed.
// Output rows are [decision, ...cursor]. -1 is an exact independent purchase,
// -2 requests joint lot allocation. A nonnegative axis rejects that prefix.
pub fn walk(data: &[f64], args: &[f64], out: &mut [f64], include_price: bool) -> Result<usize> {
    walk_rows::<false>(data, args, out, include_price)
}

pub fn filtered(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    walk_rows::<true>(data, args, out, true)
}

// A bounded set of warmup selections (including repair pairs) has
// already been evaluated. Index exact group vectors, without hashing.
pub fn seed_index(mut input: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[axes] = args else { return Err(()) };
    let n = index(axes)?;
    if !(1..=16).contains(&n) {
        return Err(());
    }
    let mut keys = Vec::new();
    while let Some((&len, rest)) = input.split_first() {
        let len = index(len)?;
        if len > n {
            return Err(());
        }
        let (row, tail) = rest.split_at_checked(len).ok_or(())?;
        let mut key = [0usize; 17];
        key[0] = len;
        for (dst, &v) in key[1..].iter_mut().zip(row) {
            *dst = index(v)?
        }
        keys.push(key);
        input = tail;
    }
    keys.sort_unstable();
    keys.dedup();
    let size = keys.len().checked_mul(n + 1).ok_or(())?;
    if size > out.len() {
        return Err(());
    }
    for (row, key) in out[..size].chunks_exact_mut(n + 1).zip(keys) {
        for (cell, id) in row.iter_mut().zip(key) {
            *cell = id as f64
        }
    }
    Ok(size)
}

struct Proofs<'a> {
    rings: Option<(usize, usize, &'a [f64], &'a [f64])>,
    seeds: &'a [f64],
}
impl<'a> Proofs<'a> {
    fn parse(data: &'a [f64], widths: &[usize]) -> Result<Self> {
        let &[a, b, ref data @ ..] = data else {
            return Err(());
        };
        let (rings, seeds) = if a < 0. {
            (None, data)
        } else {
            let (a, b) = (index(a)?, index(b)?);
            if a >= b {
                return Err(());
            }
            let (left, rest) = data.split_at_checked(*widths.get(a).ok_or(())?).ok_or(())?;
            let (right, rest) = rest.split_at_checked(*widths.get(b).ok_or(())?).ok_or(())?;
            (Some((a, b, left, right)), rest)
        };
        if seeds.len() % (widths.len() + 1) != 0 {
            return Err(());
        }
        Ok(Self { rings, seeds })
    }
    fn skip(&self, axes: &[&[f64]], starts: &[usize], cursor: &[usize]) -> Option<f64> {
        let mut key = [0.; 17];
        let mut selected = 0;
        for (i, &digit) in cursor.iter().enumerate() {
            if digit == 0 {
                continue;
            }
            if axes[i][2 * digit - 1] == -3. {
                return Some(-4. - i as f64);
            }
            selected += 1;
            key[selected] = (starts[i] + digit - 1) as f64;
        }
        if let Some((a, b, left, right)) = self.rings {
            let (x, y) = (left[cursor[a]], right[cursor[b]]);
            if x > y && y > 0. {
                return Some(-4. - b as f64);
            }
        }
        key[0] = selected as f64;
        let width = cursor.len() + 1;
        let (mut lo, mut hi) = (0, self.seeds.len() / width);
        while lo < hi {
            let mid = (lo + hi) / 2;
            match self.seeds[mid * width..(mid + 1) * width].partial_cmp(&key[..width])? {
                std::cmp::Ordering::Equal => return Some(-3.),
                std::cmp::Ordering::Less => lo = mid + 1,
                std::cmp::Ordering::Greater => hi = mid,
            }
        }
        None
    }
}

// -3 skips a warmup, -4-axis skips a substitution branch. Their
// precedence over procurement is observable in persisted proof counts.
fn walk_rows<const FILTERED: bool>(
    mut data: &[f64],
    args: &[f64],
    out: &mut [f64],
    include_price: bool,
) -> Result<usize> {
    let n = args.len();
    let width = n + 1 + usize::from(include_price);
    if !(1..=16).contains(&n) || out.len() < width {
        return Err(());
    }
    let budget = integer(*data.first().ok_or(())?)?;
    data = &data[1..];
    let mut axes = [&[][..]; 16];
    let mut widths = [0; 16];
    let mut cursor = [0; 16];
    let mut starts = [0; 16];
    for i in 0..n {
        let width = index(*data.first().ok_or(())?)?;
        cursor[i] = index(args[i])?;
        if cursor[i] >= width || width > data.len().div_ceil(2) {
            return Err(());
        }
        if FILTERED && i > 0 {
            starts[i] = starts[i - 1] + widths[i - 1] - 1;
        }
        widths[i] = width;
        let end = 2 * width - 1;
        axes[i] = &data[1..end];
        data = &data[end..];
    }
    let proofs = if FILTERED {
        Some(Proofs::parse(data, &widths[..n])?)
    } else {
        if !data.is_empty() {
            return Err(());
        }
        None
    };
    let mut count = 0;
    for row in out.chunks_exact_mut(width) {
        let (mut remaining, mut decision) = (budget, -1.);
        if let Some(cut) = proofs
            .as_ref()
            .and_then(|p| p.skip(&axes, &starts, &cursor[..n]))
        {
            decision = cut;
        } else {
            let mut selected = [0; 16];
            for i in 0..n {
                if cursor[i] == 0 {
                    continue;
                }
                let offset = (cursor[i] - 1) * 2;
                if axes[i][offset + 1] == -1. {
                    decision = -2.;
                    break;
                }
                let family = integer(axes[i][offset + 1])?;
                if family != 0 && selected[..i].contains(&family) {
                    decision = -2.;
                    break;
                }
                selected[i] = family;
                let price = integer(axes[i][offset])?;
                if price > remaining {
                    decision = i as f64;
                    break;
                }
                remaining -= price;
            }
        }
        row[0] = decision;
        for i in 0..n {
            row[i + 1] = cursor[i] as f64;
        }
        if include_price {
            row[n + 1] = (budget - remaining) as f64
        }
        count += row.len();
        if !advance(
            &mut cursor[..n],
            &widths[..n],
            if decision <= -4. {
                (-4. - decision) as usize
            } else if decision >= 0. {
                decision as usize
            } else {
                n - 1
            },
        ) {
            break;
        }
    }
    Ok(count)
}

#[cfg(test)]
fn legacy(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    walk(data, args, out, false)
}
#[test]
fn shared_and_budget() {
    let mut out = [0.; 64];
    let n = legacy(
        &[10., 3., 8., 7., 12., 0., 3., 8., 7., 3., 0.],
        &[1., 0.],
        &mut out,
    )
    .unwrap();
    assert_eq!(
        &out[..n],
        &[-1., 1., 0., -2., 1., 1., 1., 1., 2., 0., 2., 0.]
    );
    assert!(legacy(&[10., 2., 12.], &[2.], &mut out).is_err());
    assert!(legacy(&[10., 3., 12.], &[0.], &mut out).is_err());
}
#[test]
fn stable_order() {
    let mut out = [0.; 4];
    rank(&[1., 1., 0., 0., 0., 2., 0., 0., 2., 0., 1., 1.], &mut out).unwrap();
    assert_eq!(out, [3., 1., 2., 0.]);
    assert!(rank(&[0., 0., f64::NAN], &mut out).is_err());
}
#[test]
fn cursor_beyond_u64() {
    let mut data = vec![100.];
    for _ in 0..16 {
        data.push(33.);
        for _ in 0..32 {
            data.extend([1., 0.]);
        }
    }
    let mut out = [0.; 34];
    let mut cursor = [32.; 16];
    cursor[15] = 31.;
    assert_eq!(legacy(&data, &cursor, &mut out), Ok(34));
    assert_eq!(out[33], 32.);
}
