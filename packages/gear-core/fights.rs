//! Exact first and second moments for paired combat. A one-ulp change can
//! change a confidence gate or a tie. Avoid cancellation and round only once.
use crate::Result;
use num_bigint::{BigInt, BigUint, Sign};
use num_traits::{ToPrimitive, Zero};

// Round (num/den)*2^scale to nearest even, including the subnormal range.
fn scaled_div(mut num: BigUint, mut den: BigUint, scale: i32) -> Result<f64> {
    if num.is_zero() {
        return Ok(0.);
    }
    let mut order = num.bits() as i32 - den.bits() as i32;
    let below = if order >= 0 {
        num < (&den << order)
    } else {
        (&num << -order) < den
    };
    if below {
        order -= 1
    }
    let unit = (order + scale - 52).max(-1074);
    if unit > 971 {
        return Err(());
    }
    if scale >= unit {
        num <<= scale - unit
    } else {
        den <<= unit - scale
    }
    let mut q = (&num / &den).to_u64().ok_or(())?;
    let twice = (num - &den * q) << 1usize;
    if twice > den || (twice == den && q & 1 == 1) {
        q += 1
    }
    let factor = if unit >= -1022 {
        f64::from_bits(((unit + 1023) as u64) << 52)
    } else {
        f64::from_bits(1 << (unit + 1074))
    };
    let answer = (q as f64) * factor;
    answer.is_finite().then_some(answer).ok_or(())
}

fn sqrt_fraction(mut num: BigUint, mut den: BigUint, scale: i32) -> Result<f64> {
    if num.is_zero() {
        return Ok(0.);
    }
    // Keep at least two guard bits. An inexact root gets an odd low bit
    // so the last conversion cannot introduce a spurious halfway tie.
    let q = (num.bits() as i32 - den.bits() as i32 - 109).div_euclid(2);
    if q < 0 {
        num <<= -2 * q
    } else {
        den <<= 2 * q
    }
    let mut root = (&num / &den).sqrt();
    if &root * &root * &den != num {
        root.set_bit(0, true)
    }
    scaled_div(root, BigUint::from(1u8), scale + q)
}

#[derive(Default)]
struct Bin {
    sum: i128,
    squares: u128,
}

pub fn moments(samples: &[f64], deviation: bool) -> Result<(f64, f64)> {
    // At most 2^20 samples of 53 bits per bin. Even the squared terms fit
    // u128. Typical 750-fight batches touch only a handful of exponents.
    let count = samples.len();
    if count <= usize::from(deviation) || count > 1 << 20 {
        return Err(());
    }
    let mut bins = std::collections::BTreeMap::<i32, Bin>::new();
    for &v in samples {
        if !v.is_finite() {
            return Err(());
        }
        if v == 0. {
            continue;
        }
        let bits = v.to_bits();
        let exp = ((bits >> 52) & 2047) as i32;
        let sig = (bits & ((1 << 52) - 1)) | ((exp != 0) as u64) << 52;
        let bin = bins.entry(exp.max(1) - 1075).or_default();
        bin.sum += if v < 0. { -(sig as i128) } else { sig as i128 };
        if deviation {
            bin.squares += sig as u128 * sig as u128
        }
    }
    let Some((&scale, _)) = bins.first_key_value() else {
        return Ok((0., 0.));
    };
    let mut sum = BigInt::zero();
    let mut squares = BigUint::zero();
    for (power, bin) in bins {
        sum += BigInt::from(bin.sum) << (power - scale);
        if deviation {
            squares += BigUint::from(bin.squares) << (2 * (power - scale))
        }
    }
    let total = sum.magnitude();
    let n = BigUint::from(count);
    let avg = scaled_div(total.clone(), n.clone(), scale)?;
    let std = if deviation {
        sqrt_fraction(squares * &n - total * total, n * (count - 1), scale)?
    } else {
        0.
    };
    Ok((if sum.sign() == Sign::Minus { -avg } else { avg }, std))
}

pub fn mean(samples: &[f64]) -> Result<f64> {
    Ok(moments(samples, false)?.0)
}

pub fn run(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    match (args, out) {
        ([0.], [avg]) => {
            *avg = mean(data)?;
            Ok(1)
        }
        ([1.], [avg, sd]) => {
            (*avg, *sd) = moments(data, true)?;
            Ok(2)
        }
        _ => Err(()),
    }
}

#[test]
fn scale_and_ties() {
    assert_eq!(moments(&[1., 2., 3.], true), Ok((2., 1.)));
    assert_eq!(mean(&[1., f64::from_bits(1f64.to_bits() + 1)]), Ok(1.));
    assert_eq!(mean(&[1e200, 1., -1e200]), Ok(1. / 3.));
    assert!(moments(&[f64::NAN], false).is_err());
}
