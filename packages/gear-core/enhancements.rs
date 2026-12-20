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
