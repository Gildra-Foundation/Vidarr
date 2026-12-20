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
        ([phase @ (2. | 3. | 4.), n, budget, size, costs @ ..], out) => rank(
            *phase,
            crate::index(*n)?,
            *budget == 0. && *size > 72.,
            costs,
            data,
            out,
        ),
        ([5., args @ ..], out) => decide(args, data, out),
        ([6.], out) => contribution(data, out),
        ([7., base], [dps, gain]) => {
            *dps = mean(data)?;
            *gain = *dps - base;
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

fn difference(a: &[f64], b: &[f64]) -> Result<(f64, f64)> {
    if a.len() != b.len() {
        return Err(());
    }
    moments(
        &a.iter().zip(b).map(|(x, y)| x - y).collect::<Vec<_>>(),
        true,
    )
}

// Short rounds use matched seeds. Only a wide zero-budget domain has
// a single objective; positive paid efficiency stays in contention otherwise.
fn rank(
    phase: f64,
    n: usize,
    free: bool,
    costs: &[f64],
    data: &[f64],
    out: &mut [f64],
) -> Result<usize> {
    let screening = phase == 2.;
    if !(2..=1 << 20).contains(&n)
        || data.len() != n * (costs.len() + usize::from(screening))
        || out.len() < costs.len()
    {
        return Err(());
    }
    let (base, rows) = data.split_at(if screening { n } else { 0 });
    let mut best = 0f64;
    let mut value = 0f64;
    let mut scores = Vec::with_capacity(costs.len());
    for (i, (x, &price)) in rows.chunks_exact(n).zip(costs).enumerate() {
        let dps = mean(x)?;
        let mut upper = 0.;
        if screening {
            let (gain, sd) = difference(x, base)?;
            let radius = 3. * sd.max(dps.abs() * 0.1) / (n as f64).sqrt();
            let lower = gain - radius;
            upper = gain + radius;
            best = best.max(lower);
            if price > 0. {
                value = value.max(lower / price)
            }
        }
        scores.push((i, dps, price, upper));
    }
    if screening {
        scores.retain(|&(_, _, cost, high)| high >= best || (cost > 0. && high >= value * cost))
    }
    let cap = if free && screening && n == 32 {
        24
    } else if free && !screening {
        8
    } else {
        usize::MAX
    };
    if phase == 3. || scores.len() > cap {
        scores.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap());
        scores.truncate(cap);
    }
    for (cell, row) in out.iter_mut().zip(&scores) {
        *cell = row.0 as f64;
    }
    Ok(scores.len())
}

fn decide(args: &[f64], data: &[f64], out: &mut [f64]) -> Result<usize> {
    if !matches!(args.len(), 38 | 58)
        || out.len() != 6
        || data.len() % 2 != 0
        || !args.iter().all(|v| v.is_finite())
    {
        return Err(());
    }
    let (baseline, samples) = data.split_at(data.len() / 2);
    let (base, cost, g) = (args[0], args[1], &args[2..19]);
    let dps = mean(samples)?;
    let gain = dps - base;
    if gain <= 0. || !gain.is_finite() {
        return Ok(0);
    }
    let value = if cost > 0. { gain * 10000. / cost } else { 0. };
    let wins = (-dps, cost, g) < (-args[19], args[20], &args[21..38]);
    let saves = cost > 0.
        && (args.len() == 38
            || (-value, -dps, cost, g) < (-args[38], -args[39], args[40], &args[41..58]));
    if !wins && !saves {
        return Ok(0);
    }
    let error = difference(samples, baseline)?.1 / (samples.len() as f64).sqrt();
    if gain <= 1.96 * error {
        return Ok(0);
    }
    out.copy_from_slice(&[
        wins as u8 as f64,
        saves as u8 as f64,
        dps,
        gain,
        value,
        error,
    ]);
    Ok(6)
}

fn contribution(data: &[f64], out: &mut [f64]) -> Result<usize> {
    if data.len() < 8 || data.len() % 4 != 0 || out.len() != 3 {
        return Err(());
    }
    let n = data.len() / 4;
    let (active, control) = data.split_at(2 * n);
    let mut without = Vec::with_capacity(n);
    let mut effects = Vec::with_capacity(n);
    for j in 0..n {
        let off = control[n + j] - control[j];
        without.push(off);
        effects.push((active[n + j] - active[j]) - off);
    }
    let (gain, sd) = moments(&effects, true)?;
    out.copy_from_slice(&[gain, sd / (n as f64).sqrt(), mean(&without)?]);
    Ok(3)
}

pub fn sets(op: u32, config: &[u8], data: &[u8]) -> crate::exchange::Check<Vec<u8>> {
    use crate::exchange::{encode, parse};
    use serde_json::Value;
    if op == 21 {
        let items: Vec<Value> = parse(data)?;
        let mut counts = Vec::<(Value, u64)>::new();
        for item in items {
            let key = if item["setId"].as_u64().unwrap_or(0) > 0 {
                &item["setId"]
            } else {
                &item["setName"]
            };
            if key.is_null() || key == "" {
                continue;
            }
            if let Some((_, n)) = counts.iter_mut().find(|(k, _)| k == key) {
                *n += 1
            } else {
                counts.push((key.clone(), 1))
            }
        }
        return encode(&counts);
    }
    let rules: Value = parse(config)?;
    let (before, after): (Vec<(Value, u64)>, Vec<(Value, u64)>) = parse(data)?;
    let pieces = |rows: &[(Value, u64)], key: &Value| {
        rows.iter().find(|(k, _)| k == key).map_or(0, |(_, n)| *n)
    };
    for (key, _) in before.iter().chain(&after) {
        let (a, b) = (pieces(&before, key), pieces(&after, key));
        let crosses = |n| a.min(b) < n && n <= a.max(b);
        let id = key
            .as_str()
            .map(str::to_string)
            .unwrap_or_else(|| key.to_string());
        if (key == 261 && crosses(4))
            || rules[&id]["unsupportedCounts"]
                .as_array()
                .is_some_and(|thresholds| {
                    thresholds.iter().any(|n| n.as_u64().is_some_and(crosses))
                })
        {
            return encode(&true);
        }
    }
    encode(&false)
}
