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
pub fn walk(mut data: &[f64], args: &[f64], out: &mut [f64], include_price: bool) -> Result<usize> {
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
    for i in 0..n {
        let width = index(*data.first().ok_or(())?)?;
        cursor[i] = index(args[i])?;
        if cursor[i] >= width || width > data.len().div_ceil(2) {
            return Err(());
        }
        widths[i] = width;
        let end = 2 * width - 1;
        axes[i] = &data[1..end];
        data = &data[end..];
    }
    if !data.is_empty() {
        return Err(());
    }
    let mut count = 0;
    for row in out.chunks_exact_mut(width) {
        let (mut remaining, mut decision) = (budget, -1.);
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
            if decision >= 0. {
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
