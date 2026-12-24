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
    if matches!(op, 1 | 6 | 7 | 8) {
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
        if op == 8 {
            return market_position(&widths, at, out);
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

// Alternate one-slot changes and combinations until one stream ends.
// Within each stream, visit the lowest maximum rank first. Direct unranking
// makes a checkpoint independent of the number of skipped assignments.
fn market_position(widths: &[usize], at: BigUint, out: &mut [f64]) -> Result<usize> {
    let n = widths.len();
    let mut high = widths.iter().max().copied().unwrap_or(1) - 1;
    let count = |rank: usize, single: bool| {
        let mut singles = BigUint::zero();
        let mut volume = BigUint::one();
        for &width in widths {
            let last = (width - 1).min(rank);
            singles += last;
            volume *= last + 1;
        }
        if single {
            singles
        } else {
            volume - 1u32 - singles
        }
    };
    out[..n].fill(0.);
    if at.is_zero() {
        return Ok(n);
    }
    let singles = count(high, true);
    let multiple = count(high, false);
    if at > &singles + &multiple {
        return Err(());
    }
    let offset = at - 1u32;
    let paired = singles.min(multiple.clone());
    let (single, mut local) = if offset < &paired * 2u32 {
        (!offset.bit(0), offset >> 1usize)
    } else {
        (paired == multiple, offset - paired)
    };
    let mut low = 1;
    while low < high {
        let mid = low + (high - low) / 2;
        if count(mid, single) <= local {
            low = mid + 1;
        } else {
            high = mid;
        }
    }
    let rank = low;
    local -= count(rank - 1, single);
    // The first slot attaining this rank determines a disjoint block.
    // The all-zero assignment of its other digits is the single change.
    for (pivot, &width) in widths.iter().enumerate() {
        if width <= rank {
            continue;
        }
        let radix = |i: usize| {
            if i == pivot {
                1
            } else {
                widths[i].min(rank + usize::from(i > pivot))
            }
        };
        let block = if single {
            BigUint::one()
        } else {
            (0..n).fold(BigUint::one(), |p, i| p * radix(i)) - 1u32
        };
        if local >= block {
            local -= block;
            continue;
        }
        if !single {
            local += 1u32;
            for i in (0..n).rev() {
                let w = radix(i);
                out[i] = (&local % w).to_usize().ok_or(())? as f64;
                local /= w;
            }
        }
        out[pivot] = rank as f64;
        return Ok(n);
    }
    Err(())
}

#[test]
fn market_order_is_a_permutation() {
    for a in 1..=6 {
        for b in 1..=6 {
            for c in 1..=6 {
                let widths = [a, b, 1, c];
                let end = a * b * c;
                let mut seen = std::collections::HashSet::new();
                let mut out = [0.; 4];
                for at in 0..end {
                    market_position(&widths, BigUint::from(at), &mut out).unwrap();
                    let picks = out.map(|d| d as usize);
                    assert!(picks.iter().zip(widths).all(|(&d, w)| d < w));
                    assert!(seen.insert(picks));
                }
                assert!(market_position(&widths, BigUint::from(end), &mut out).is_err());
            }
        }
    }
}

#[test]
fn market_ranks_rotate_slots_and_resume_above_u64() {
    let mut out = [0.; 16];
    for (i, pivot) in [0, 1, 2, 0].into_iter().enumerate() {
        run(&[4., 4., 4.], &[8., (2 * i + 1) as f64], &mut out).unwrap();
        assert_eq!(out[pivot], if i == 3 { 2. } else { 1. });
        assert_eq!(out[..3].iter().filter(|&&d| d > 0.).count(), 1);
    }
    let end = BigUint::from(1001u32).pow(16);
    market_position(&[1001; 16], &end - 1u32, &mut out).unwrap();
    assert!(out.contains(&1000.));
    assert!(market_position(&[1001; 16], end, &mut out).is_err());
}
