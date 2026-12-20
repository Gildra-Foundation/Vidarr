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
