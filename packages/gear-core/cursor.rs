//! Exact mixed-radix accounting. Only the decimal text crosses the JSON
//! checkpoint boundary. No floating-point products or truncated ordinals.
use super::{advance, index, Result};
use num_bigint::BigUint;
use num_traits::{One, ToPrimitive, Zero};
fn decimal(value: BigUint, out: &mut [f64]) -> Result<usize> {
    let digits = value.to_radix_be(10);
    if digits.len() > out.len() {
        return Err(());
    }
    for (x, d) in out.iter_mut().zip(&digits) {
        *x = *d as f64
    }
    Ok(digits.len())
}
pub fn run(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let Some((&op, args)) = args.split_first() else {
        return Err(());
    };
    let op = index(op)?;
    let widths = data.iter().map(|&x| index(x)).collect::<Result<Vec<_>>>()?;
    let n = widths.len();
    if widths.contains(&0) {
        return Err(());
    }
    if op == 0 {
        return decimal(widths.iter().fold(BigUint::one(), |p, &w| p * w), out);
    }
    if matches!(op, 1 | 6 | 7) {
        let (axis, args) = if op == 6 {
            let (&axis, digits) = args.split_first().ok_or(())?;
            (index(axis)?, digits)
        } else {
            (0, args)
        };
        if (op != 6 && out.len() < n) || args.is_empty() || args.len() > 10 * n + 1 {
            return Err(());
        }
        let mut at = BigUint::zero();
        for &x in args {
            let d = index(x)?;
            if d > 9 {
                return Err(());
            }
            at = at * 10u32 + d;
        }
        if op == 6 {
            // Enhancement checkpoints store the fastest changing digit first.
            if axis >= n {
                return Err(());
            }
            let stride = widths[..axis].iter().fold(BigUint::one(), |s, &w| s * w);
            return decimal((at / &stride + 1u32) * stride, out);
        }
        for digit in 0..n {
            let i = if op == 7 { digit } else { n - 1 - digit };
            out[i] = (&at % widths[i]).to_usize().ok_or(())? as f64;
            at /= widths[i];
        }
        if !at.is_zero() {
            return Err(());
        }
        return Ok(n);
    }
    let Some((&axis, args)) = args.split_first() else {
        return Err(());
    };
    let axis = index(axis)?;
    if args.len() != n || (op != 2 && axis >= n) {
        return Err(());
    }
    let mut cursor = args.iter().map(|&x| index(x)).collect::<Result<Vec<_>>>()?;
    if cursor.iter().zip(&widths).any(|(x, w)| x >= w) {
        return Err(());
    }
    if op == 4 || op == 5 {
        if out.len() <= n {
            return Err(());
        }
        out[0] = u8::from(advance(&mut cursor, &widths, axis)) as f64;
        // The equipment checkpoint preserves the old suffix on terminal
        // carry. The enhanced iterator serializes an all-zero exhausted cursor.
        if op == 5 && out[0] == 0. {
            for i in axis + 1..n {
                cursor[i] = index(args[i])?
            }
        }
        for (x, d) in out[1..].iter_mut().zip(cursor) {
            *x = d as f64
        }
        return Ok(n + 1);
    }
    if !matches!(op, 2 | 3) {
        return Err(());
    }
    let start = if op == 3 { axis + 1 } else { 0 };
    let mut at = BigUint::zero();
    for i in start..n {
        // For a suffix, complement each digit and add one at the end.
        at = at * widths[i]
            + if op == 3 {
                widths[i] - 1 - cursor[i]
            } else {
                cursor[i]
            };
    }
    if op == 3 {
        at += 1u32
    }
    decimal(at, out)
}

#[test]
fn suffix_at_nonzero_resume() {
    let mut out = [0.; 128];
    let axes = [3., 4., 5.];
    assert_eq!(run(&axes, &[3., 0., 1., 1., 2.], &mut out), Ok(2));
    assert_eq!(&out[..2], &[1., 3.]);
    assert_eq!(run(&axes, &[1., 6., 0.], &mut out), Err(()));
    assert_eq!(run(&axes, &[1., 5., 9.], &mut out), Ok(3));
    assert_eq!(&out[..3], &[2., 3., 4.]);
    assert_eq!(run(&axes, &[4., 1., 2., 3., 4.], &mut out), Ok(4));
    assert_eq!(&out[..4], &[0.; 4]);
}
