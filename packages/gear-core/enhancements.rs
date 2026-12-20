//! An enhancement is one fixed-width row per alternative, shared by every
//! visit to this page. Purchase prices are prefixes in the same immutable table.
use super::{index, integer, Result};

struct Bill {
    id: u64,
    kind: f64,
    quantity: usize,
    cost: u64,
}

pub fn prepare(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    prepare_rows::<false>(data, args, out)
}

pub fn guarded(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    prepare_rows::<true>(data, args, out)
}

// Row offsets identify physical alternatives even if two products carry
// the same enchantment. Check only proofs attached to this higher digit.
// Return the first matching proof in its original precedence order.
fn replacement(
    data: &[f64],
    offsets: &[f64],
    high: usize,
    start: f64,
) -> Result<Option<(usize, f64)>> {
    if start == 0. {
        return Ok(None);
    }
    let (count, mut rules) = data
        .get(index(start)?..)
        .and_then(|s| s.split_first())
        .ok_or(())?;
    for _ in 0..index(*count)? {
        let &[cut, kind, width, ref rest @ ..] = rules else {
            return Err(());
        };
        let low = index(cut)?;
        if low >= high || index(kind)? > 2 {
            return Err(());
        }
        let (choices, tail) = rest.split_at_checked(index(width)?).ok_or(())?;
        if choices
            .binary_search_by(|v| v.total_cmp(&offsets[low]))
            .is_ok()
        {
            return Ok(Some((low, kind)));
        }
        rules = tail;
    }
    Ok(None)
}
fn prepare_rows<const GUARDED: bool>(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[items, budget, complete, ref offsets @ ..] = args else {
        return Err(());
    };
    if offsets.len() > 180 || out.len() < 3 + offsets.len() * 3 {
        return Err(());
    }
    let mut total = integer(items)?;
    let limit = integer(budget)?;
    let mut filled = complete == 1.;
    let mut purchases = Vec::<Bill>::with_capacity(offsets.len());
    let mut mixed = false;
    // A fixed higher suffix is shared by every lower digit. Stop at the first
    // impossible suffix, preserving all rejection reasons for that digit.
    for (axis, &p) in offsets.iter().enumerate().rev() {
        let pos = index(p)?;
        let &[effect, kind, sku, unique, category, max, required, actual, retained, optional, tier] =
            data.get(pos..).and_then(|row| row.get(..11)).ok_or(())?
        else {
            return Err(());
        };
        if GUARDED {
            let rule = *data.get(pos + 11).ok_or(())?;
            if let Some((low, kind)) = replacement(data, offsets, axis, rule)? {
                out[..4].copy_from_slice(&[-6., low as f64, kind, axis as f64]);
                return Ok(4);
            }
        }
        let mut flags = 0;
        if effect == 0. {
            filled &= optional == 1.;
        } else {
            if actual < required {
                flags |= 1
            }
            let (mut count, mut cap) = (1, max);
            for &q in &offsets[axis + 1..] {
                // Rows in this suffix have already been bounds checked.
                let other = &data[index(q)?..];
                if other[0] == effect && other[1] == kind && (unique == 1. || other[3] == 1.) {
                    flags |= 8
                }
                if category != 0. && other[4] == category {
                    count += 1;
                    cap = cap.min(other[5]);
                }
            }
            if category != 0. && count as f64 > cap {
                flags |= 8
            }
            if retained == 0. {
                let id = integer(sku)?;
                let bill = if let Some(row) = purchases.iter_mut().find(|r| r.id == id) {
                    mixed |= row.kind != kind;
                    row
                } else {
                    purchases.push(Bill {
                        id,
                        kind,
                        quantity: 0,
                        cost: 0,
                    });
                    purchases.last_mut().ok_or(())?
                };
                let price = *data
                    .get(index(tier)?.checked_add(bill.quantity).ok_or(())?)
                    .ok_or(())?;
                if price == -1. {
                    flags |= 2
                } else {
                    if price == -4. {
                        out[..3].copy_from_slice(&[-4., axis as f64, 0.]);
                        return Ok(3);
                    }
                    total = total - bill.cost + integer(price)?;
                    if total >= 1 << 53 {
                        out[..3].copy_from_slice(&[-4., axis as f64, 0.]);
                        return Ok(3);
                    }
                    bill.quantity += 1;
                    bill.cost = price as u64;
                }
            }
        }
        if total > limit {
            flags |= 4
        }
        if flags != 0 {
            out[..3].copy_from_slice(&[-1., axis as f64, flags as f64]);
            return Ok(3);
        }
    }
    if mixed {
        out[..3].copy_from_slice(&[-5., 0., 0.]);
        return Ok(3);
    }
    purchases.sort_unstable_by_key(|r| r.id);
    out[..3].copy_from_slice(&[0., total as f64, u8::from(filled) as f64]);
    for (row, bill) in out[3..].chunks_exact_mut(3).zip(&purchases) {
        row.copy_from_slice(&[bill.id as f64, bill.kind, bill.quantity as f64])
    }
    Ok(3 + purchases.len() * 3)
}

#[test]
fn suffix_limit_and_cost_are_joint() {
    let mut table = [2., 9., -1., 10., 1., 1., 1., 1., 2., 0., 0., 0., 0., 0.];
    let mut out = [0.; 12];
    let mut run = |data: &[f64], budget: f64| {
        let n = prepare(data, &[1., budget, 1., 3., 3., 3.], &mut out).unwrap();
        out[..n].to_vec()
    };
    assert_eq!(run(&table, 10.), [-1., 1., 8.]);
    table[6] = 0.;
    assert_eq!(run(&table, 9.), [-1., 1., 4.]);
    assert_eq!(run(&table, 10.), [-1., 0., 10.]);
    table[11] = 1.;
    assert_eq!(run(&table, 1.), [-1., 0., 8.]);
    table[8] = 3.;
    assert_eq!(run(&table, 1.), [0., 1., 1.]);
}

// Bounded mode explores four cheap purchases, then three strata of changes
// across up to eleven evenly spaced axes. Every returned seed must still pass
// the same suffix and receipt checks as a normal configuration.
pub fn seeds(mut data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let Some((&preview, args)) = args.split_first() else {
        return Err(());
    };
    let width = args.len();
    if width > 180 {
        return Err(());
    }
    if width == 0 {
        return Ok(0);
    }
    let start = args
        .iter()
        .copied()
        .map(index)
        .collect::<Result<Vec<_>>>()?;
    let mut alternatives = Vec::new();
    let mut singles = Vec::new();
    let mut original = Vec::new();
    let mut variable = Vec::new();
    for (axis, &current) in start.iter().enumerate() {
        let n = index(*data.first().ok_or(())?)?;
        let rows = data[1..].get(..n).ok_or(())?;
        data = &data[n + 1..];
        if current >= n {
            return Err(());
        }
        // Empty -2, retained -1, unpriced 0, otherwise actual unit price.
        let other: Vec<_> = (0..n).filter(|&i| i != current && rows[i] != -2.).collect();
        if !other.is_empty() {
            variable.push(axis);
        }
        alternatives.push(other);
        if preview != 0. {
            original.push(rows.iter().position(|&x| x < 0.).ok_or(())?);
            let first = rows.iter().position(|&x| x >= 0.);
            for i in std::iter::once(current).chain(first.filter(|&i| i != current)) {
                if rows[i] > 0. {
                    singles.push((integer(rows[i])?, axis, i))
                }
            }
        }
    }
    if !data.is_empty() {
        return Err(());
    }
    let mut written = 0;
    let mut add = |value: &[usize]| -> Result<()> {
        if value == start
            || out[..written]
                .chunks_exact(width)
                .any(|s| s.iter().zip(value).all(|(&x, &y)| x == y as f64))
        {
            return Ok(());
        }
        let row = out.get_mut(written..written + width).ok_or(())?;
        for (c, &v) in row.iter_mut().zip(value) {
            *c = v as f64
        }
        written += width;
        Ok(())
    };
    singles.sort_by_key(|row| row.0);
    for (_, axis, i) in singles.into_iter().take(4) {
        let mut row = original.clone();
        row[axis] = i;
        add(&row)?;
    }
    let spread = 11.min(variable.len());
    for stratum in 0..3 {
        let mut all = start.clone();
        for &axis in &variable {
            let options = &alternatives[axis];
            all[axis] = options[(options.len() - 1) * stratum / 2];
        }
        add(&all)?;
        for i in 0..spread {
            let axis = variable[i * (variable.len() - 1) / (spread - 1).max(1)];
            let mut row = start.clone();
            row[axis] = all[axis];
            add(&row)?;
        }
    }
    Ok(written)
}

// Input is sorted with the host's locale for stable checkpoint indices.
// Same effect, different SKU stays eligible (stock and price may differ).
pub fn eligible(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[installed] = args else { return Err(()) };
    if rows.len() % 4 != 0 || out.len() < rows.len() / 4 {
        return Err(());
    }
    let mut seen = std::collections::HashSet::with_capacity(rows.len() / 4);
    let mut count = 0;
    for (i, row) in rows.chunks_exact(4).enumerate() {
        if row[0] == installed
            || row[3] < row[2]
            || !seen.insert((integer(row[0])?, integer(row[1])?))
        {
            continue;
        }
        out[count] = i as f64;
        count += 1;
    }
    Ok(count)
}

pub fn axis(prices: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[mode, remaining, installed] = args else {
        return Err(());
    };
    if out.len() < prices.len() + 2 {
        return Err(());
    }
    let mut flags = 0;
    let mut accepted = Vec::with_capacity(prices.len() + 1);
    // Installed choices lead, empty choices follow even unpriced alternatives.
    if installed != 0. {
        accepted.push((0, 0));
    }
    for (i, &price) in prices.iter().enumerate() {
        let cost = if price == -1. {
            flags |= 1;
            if mode != 0. {
                continue;
            }
            u64::MAX
        } else {
            if mode == 2. && price > remaining {
                flags |= 2;
                continue;
            }
            integer(price)?
        };
        accepted.push((cost, i + 1));
    }
    accepted.sort_unstable();
    if installed == 0. {
        accepted.push((0, 0));
    }
    out[0] = flags as f64;
    for (dst, (_, i)) in out[1..].iter_mut().zip(&accepted) {
        *dst = *i as f64
    }
    Ok(accepted.len() + 1)
}

#[test]
fn exclude_before_pricing_and_keep_distinct_skus() {
    let mut out = [0.; 10];
    let entries = [
        7., 1., 0., 0., 8., 1., 5., 4., 8., 1., 5., 5., 8., 1., 0., 5., 8., 2., 0., 5.,
    ];
    assert_eq!(eligible(&entries, &[7.], &mut out), Ok(2));
    assert_eq!(&out[..2], &[2., 4.]);
    let costs = [-1., 6., 5., 1., 5.];
    for (mode, installed, result) in [
        (0., 0., &[1., 4., 3., 5., 2., 1., 0.][..]),
        (1., 1., &[1., 0., 4., 3., 5., 2.]),
        (2., 0., &[3., 4., 3., 5., 0.]),
    ] {
        let n = axis(&costs, &[mode, 5., installed], &mut out).unwrap();
        assert_eq!(&out[..n], result);
    }
}

// An axis changes the aggregate of the previously selected (slower) digits.
// Compute all net vectors as one batch before invoking the calibrated model.
pub fn deltas(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    if args.len() != 9 || rows.len() % 7 != 0 || out.len() < rows.len() {
        return Err(());
    }
    let mut n = 0;
    for row in rows.chunks_exact(7) {
        let price = row[1] - row[2];
        if price <= 0. || price > args[0] {
            continue;
        }
        out[n..n + 3].copy_from_slice(&[row[0], price, args[0] - price]);
        for j in 0..4 {
            out[n + 3 + j] = args[1 + j] + row[3 + j] - args[5 + j];
        }
        n += 7;
    }
    Ok(n)
}

// Full search is a permutation: append all unknown and non-improving
// effects in the order in which the catalog presented them.
pub fn order(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[base, value, width, ref estimates @ ..] = args else {
        return Err(());
    };
    let width = index(width)?;
    if rows.len() != 7 * estimates.len() || width > out.len().saturating_sub(5) || width == 0 {
        return Err(());
    }
    let mut ranked = Vec::new();
    let mut chosen = vec![false; width];
    for (&dps, row) in estimates.iter().zip(rows.chunks_exact(7)) {
        if !dps.is_finite() || dps <= base {
            continue;
        }
        let i = index(row[0])?;
        if i >= width || chosen[i] {
            return Err(());
        }
        chosen[i] = true;
        let gain = dps - base;
        let score = if value == 0. { gain } else { gain / row[1] };
        ranked.push((score, row[1], i, row));
    }
    if ranked.is_empty() {
        return Ok(0);
    }
    ranked.sort_unstable_by(|a, b| {
        b.0.total_cmp(&a.0)
            .then(a.1.total_cmp(&b.1))
            .then(a.2.cmp(&b.2))
    });
    out[..5].copy_from_slice(&ranked[0].3[2..]);
    let remaining = (0..width).filter(|&i| !chosen[i]);
    for (dst, i) in out[5..]
        .iter_mut()
        .zip(ranked.iter().map(|r| r.2).chain(remaining))
    {
        *dst = i as f64;
    }
    Ok(5 + width)
}

pub fn shortlist(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    if out.len() < rows.len() || args.len() > 6 {
        return Err(());
    }
    let mut n = 0;
    let mut unknown = false;
    for (i, &kind) in rows.iter().enumerate() {
        let special = kind == 2. && !unknown;
        unknown |= special;
        if i < 2 || kind == 0. || special || args.contains(&(i as f64)) {
            out[n] = i as f64;
            n += 1;
        }
    }
    Ok(n)
}
