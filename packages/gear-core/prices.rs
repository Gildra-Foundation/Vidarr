//! Exact Retail purchases. Negative one-cell replies are domain errors, never prices.
use super::{integer, Result};
fn positive(x: f64) -> Result<u64> {
    integer(x).and_then(|n| if n > 0 { Ok(n) } else { Err(()) })
}
fn error(out: &mut [f64], code: f64) -> Result<usize> {
    *out.first_mut().ok_or(())? = code;
    Ok(1)
}

pub fn quote(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    if args.len() != 1 || rows.len() % 2 != 0 || out.len() < rows.len() + 2 {
        return Err(());
    }
    let Ok(mut left) = positive(args[0]) else {
        return error(out, -2.);
    };
    let (mut last, mut total, mut n) = (0, 0u64, 2);
    // Validate even unused levels. Checked integer arithmetic rejects an oversized
    // price before multiplying, so a rounded JS total can never pass as exact.
    for row in rows.chunks_exact(2) {
        let (Ok(price), Ok(stock)) = (positive(row[0]), positive(row[1])) else {
            return error(out, -3.);
        };
        if price <= last {
            return error(out, -3.);
        }
        last = price;
        let take = left.min(stock);
        if take == 0 {
            continue;
        }
        total = total.saturating_add(price.saturating_mul(take));
        if total >= 1 << 53 {
            return error(out, -4.);
        }
        out[n..n + 2].copy_from_slice(&[price as f64, take as f64]);
        n += 2;
        left -= take;
    }
    out[0] = if left == 0 { total as f64 } else { -1. };
    out[1] = left as f64;
    Ok(n)
}

// Rows contain auction id, whole-lot price, stock, item id, interned variant and slot.
// Small plans use a linear scan (at most 16 slots) without hash-table allocations.
pub fn bill(rows: &[f64], out: &mut [f64]) -> Result<usize> {
    if rows.len() % 6 != 0 || out.is_empty() {
        return Err(());
    }
    let mut total = 0u64;
    for (i, row) in rows.chunks_exact(6).enumerate() {
        let (Ok(_), Ok(price), Ok(stock)) = (positive(row[0]), positive(row[1]), positive(row[2]))
        else {
            return error(out, -1.);
        };
        let mut used = 0;
        for previous in rows[..6 * i].chunks_exact(6) {
            if previous[5] == row[5] {
                return error(out, -1.);
            }
            if previous[0] == row[0] {
                if previous[1..5] != row[1..5] {
                    return error(out, -1.);
                }
                used += 1;
            }
        }
        if used >= stock {
            return error(out, -2.);
        }
        if used == 0 {
            total = total.saturating_add(price)
        }
    }
    if total >= 1 << 53 {
        return error(out, -3.);
    }
    out[0] = total as f64;
    Ok(1)
}

// Resolve ties by the raw UTF-16 id. Repeated aliases and lot IDs pointing
// to different items must always go through joint physical allocation.
pub fn minima(mut data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    use std::collections::HashMap;
    if out.len() < 2 * args.len() {
        return Err(());
    }
    let mut lots = HashMap::<u64, (usize, f64)>::new();
    for (g, &width) in args.iter().enumerate() {
        let n = super::index(width)?;
        if n == 0 {
            return Err(());
        }
        let mut price = f64::INFINITY;
        let mut key = &[][..];
        let mut family = 0.;
        let mut force = false;
        for i in 0..n {
            let row = data.get(..4).ok_or(())?;
            let count = super::index(row[3])?;
            let id = data.get(4..).and_then(|v| v.get(..count)).ok_or(())?;
            data = &data[4 + count..];
            let item = row[0];
            if i == 0 {
                family = item
            }
            if family != item || positive(item).is_err() {
                force = true
            }
            let lot = integer(row[1])?;
            if let Some((old, other)) = lots.insert(lot, (g, item)) {
                if old == g || other != item {
                    force = true;
                    out[2 * old + 1] = -1.;
                    if other != item {
                        lots.insert(lot, (g, f64::NAN));
                    }
                }
            }
            if row[2] < price || (row[2] == price && id < key) {
                price = row[2];
                key = id;
                out[2 * g] = i as f64;
            }
        }
        if positive(price).is_err() {
            return Err(());
        }
        out[2 * g + 1] = if force { -1. } else { family };
    }
    if !data.is_empty() {
        return Err(());
    }
    Ok(2 * args.len())
}

// One prefix per possible purchase count. The first quote has already checked
// the whole ladder. Overflow in a higher, unused tier must not reject q=1.
pub fn tiers(rows: &[f64], out: &mut [f64]) -> Result<usize> {
    if rows.len() % 2 != 0 {
        return Err(());
    }
    let mut last = 0;
    let mut total = 0u64;
    let mut n = 0;
    out.fill(-1.);
    for pair in rows.chunks_exact(2) {
        let price = positive(pair[0])?;
        let stock = positive(pair[1])?;
        if price <= last {
            return Err(());
        }
        last = price;
        for _ in 0..stock.min((out.len() - n) as u64) {
            total = total.saturating_add(price);
            if total >= 1 << 53 {
                out[n..].fill(-4.);
                return Ok(out.len());
            }
            out[n] = total as f64;
            n += 1;
        }
    }
    Ok(out.len())
}

#[test]
fn progressive_costs() {
    let mut tiers_out = [0.; 5];
    assert_eq!(tiers(&[1., 2., 4., 2.], &mut tiers_out), Ok(5));
    assert_eq!(tiers_out, [1., 2., 6., 10., -1.]);
    tiers(&[9007199254740991., 2.], &mut tiers_out).unwrap();
    assert_eq!(tiers_out, [9007199254740991., -4., -4., -4., -4.]);
}

// Validate independent offers in one pass. Equipment-only discovery checks
// the affordable selected subset. Enhanced cursors include the entire catalog
// in their identity, even when some offers can be pruned later on price.
pub fn offers(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[budget, spec, enhanced] = args else {
        return Err(());
    };
    if rows.len() % 10 != 0 || out.len() < rows.len() / 10 {
        return Err(());
    }
    let mut ids = std::collections::HashSet::with_capacity(rows.len() / 10);
    let mut n = 0;
    for (i, row) in rows.chunks_exact(10).enumerate() {
        let &[id, lot, cost, quantity, selected, allowed, variant, usable, price, valid_id] = row
        else {
            return Err(());
        };
        let candidate = selected >= 0. && allowed == 1. && variant == 1.;
        if enhanced == 0. && !(candidate && price <= budget) {
            continue;
        }
        if (enhanced == 1. && valid_id != 1.)
            || !ids.insert(super::index(id)?)
            || positive(lot).is_err()
            || positive(cost).is_err()
            || positive(quantity).is_err()
        {
            return error(out, -1.);
        }
        if candidate && (enhanced == 0. || spec == usable) {
            out[n] = i as f64;
            n += 1;
        }
    }
    Ok(n)
}

// Renew a saved recommendation only if every line still has an exact
// receipt and the whole shopping basket fits into the current budget.
pub fn renewed(amounts: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[items, budget] = args else {
        return Err(());
    };
    let (Ok(mut total), Ok(cap)) = (integer(items), integer(budget)) else {
        return error(out, -1.);
    };
    for &amount in amounts {
        let Ok(line) = integer(amount) else {
            return error(out, -1.);
        };
        total = total.saturating_add(line);
    }
    *out.first_mut().ok_or(())? = if total <= cap { total as f64 } else { -1. };
    Ok(1)
}

// This legacy quote-only route groups requests in first-seen order.
// Sharing a SKU also shares the available stock.
pub fn requested(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[items, budget] = args else {
        return Err(());
    };
    if rows.len() % 3 != 0 || out.len() < 1 + 2 * (rows.len() / 3) {
        return Err(());
    }
    let mut positions = std::collections::HashMap::new();
    let mut size = 1;
    out[0] = u8::from(rows.is_empty() && items <= budget) as f64;
    for row in rows.chunks_exact(3) {
        let (Ok(sku), Ok(count), true) = (positive(row[0]), positive(row[1]), row[2] == 1.) else {
            return error(out, -1.);
        };
        let j = *positions.entry(sku).or_insert_with(|| {
            let i = size;
            out[i] = row[0];
            out[i + 1] = 0.;
            size += 2;
            i + 1
        });
        let total = out[j] as u64 + count;
        if total >= 1 << 53 {
            return error(out, -2.);
        }
        out[j] = total as f64;
    }
    Ok(size)
}
