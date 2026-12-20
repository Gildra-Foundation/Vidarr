//! Candidate ordering only. An unknown stat or unverified effect suppresses
//! the prediction. Never substitute this estimate for a native fight.
use super::{index, integer, Result};

const KEYS: usize = 16;
const ROW: usize = 3 + 2 * KEYS;
// strength, agility, intellect, stragi, strint, agiint, stragiint, four ratings,
// armor, stamina, speed, leech, avoidance.
fn vector(stats: &[f64], primary: usize) -> Option<[f64; 5]> {
    if stats.iter().any(|&v| integer(v).is_err()) {
        return None;
    }
    let mut v = [0.; 5];
    for key in [[0, 3, 4, 6], [1, 3, 5, 6], [2, 4, 5, 6]][primary] {
        if stats[key] > 0. {
            if v[0] > 0. {
                return None;
            }
            v[0] = stats[key];
        }
    }
    v[1..].copy_from_slice(&stats[7..11]);
    v.iter().any(|&x| x > 0.).then_some(v)
}
// SimC 18428cd, level 90. Convert raw secondary rating through DBC
// curve 21024 before scaling either side of the measured 150-point probe.
fn effective(raw: f64, scale: f64) -> Option<f64> {
    let mut previous = (0., 0.);
    let value = raw.max(0.) / scale;
    for (x, y) in [
        (30., 30.),
        (40., 39.),
        (50., 47.),
        (60., 54.),
        (80., 66.),
        (100., 76.),
        (200., 126.),
    ] {
        let (a, b) = previous;
        if value <= x {
            return Some(scale * (b + (value - a) * (y - b) / (x - a)));
        }
        previous = (x, y);
    }
    None
}

fn signed_gain(net: [f64; 5], args: &[f64]) -> Option<f64> {
    let step = args[1];
    if step != 150. || net[0].abs() > step {
        return None;
    }
    let mut gain = net[0] * args[8 + usize::from(net[0] >= 0.)];
    let mut coords = [0.; 4];
    for (i, scale) in [46., 44., 46., 54.].into_iter().enumerate() {
        let x = net[1 + i];
        if x == 0. {
            continue;
        }
        let origin = args[24 + i];
        if !origin.is_finite() || origin < 0. || x.abs() > 320. {
            return None;
        }
        let signed_step = step.copysign(x);
        let start = effective(origin, scale)?;
        let span = effective(origin + signed_step, scale)? - start;
        if span == 0. {
            return None;
        }
        let fraction = (effective(origin + x, scale)? - start) / span;
        gain += args[10 + 2 * i + usize::from(x > 0.)] * signed_step * fraction;
        // Never extrapolate interactions beyond the measured joint gain.
        coords[i] = fraction.min(1.).copysign(x);
    }
    let mut k = 18;
    for i in 0..4 {
        for j in i + 1..4 {
            gain += args[k] * coords[i] * coords[j];
            k += 1;
        }
    }
    Some(gain)
}

pub fn estimate(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    if out.is_empty() || rows.len() % ROW != 0 || !matches!(args.len(), 18 | 24 | 28) {
        return Err(());
    }
    let (base, step, primary) = (args[0], args[1], index(args[2])?);
    if primary > 2 || step <= 0. {
        return Err(());
    }
    let mut seen = 0u32;
    let mut net = [0.; 5];
    for row in rows.chunks_exact(ROW) {
        let Ok(slot) = index(row[0]) else {
            return Ok(0);
        };
        if slot >= 12 || seen & (1 << slot) != 0 || row[1] != 0. || (row[2] != 0. && args[3] == 0.)
        {
            return Ok(0);
        }
        seen |= 1 << slot;
        let (Some(a), Some(b)) = (
            vector(&row[3..3 + KEYS], primary),
            vector(&row[3 + KEYS..], primary),
        ) else {
            return Ok(0);
        };
        for j in 0..5 {
            net[j] += b[j] - a[j]
        }
    }
    for j in 0..4 {
        if integer(args[4 + j].abs()).is_err() {
            return Ok(0);
        }
        net[1 + j] += args[4 + j];
    }
    let delta = if args.len() == 28 {
        let Some(gain) = signed_gain(net, args) else {
            return Ok(0);
        };
        gain
    } else {
        legacy_gain(net, args)
    };
    let score = base + delta;
    if !score.is_finite() || score <= 0. {
        return Ok(0);
    }
    out[0] = score;
    Ok(1)
}
fn legacy_gain(net: [f64; 5], args: &[f64]) -> f64 {
    let step = args[1];
    // Cancel losses against gains before clamping. Pair corrections use only
    // simultaneous gains and divide the same rating between competing pairs.
    let mut delta = 0.;
    for (j, &x) in net.iter().enumerate() {
        let change = x.clamp(-step, step);
        delta += change * args[8 + 2 * j + usize::from(change >= 0.)];
    }
    if args.len() == 24 {
        let gains = net.map(|x| (x / step).clamp(0., 1.));
        let total: f64 = gains[1..].iter().sum();
        let mut k = 18;
        for i in 1..5 {
            for j in i + 1..5 {
                let common = gains[i].min(gains[j]);
                if common > 0. {
                    let others = total - gains[i].max(gains[j]);
                    delta += args[k] * common * common / common.max(others);
                }
                k += 1;
            }
        }
    }
    delta
}
// Preserve holes for items with unpredictable effects. Output indices refer
// only to the compact list of valid estimates in discovery order.
pub fn order(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[base, value] = args else { return Err(()) };
    if rows.len() % 2 != 0 {
        return Err(());
    }
    let mut ranks = Vec::with_capacity(rows.len() / 2 * 3);
    for row in rows.chunks_exact(2) {
        let gain = row[0] - base;
        ranks.extend([
            0.,
            0.,
            if value != 0. && gain > 0. {
                gain / row[1]
            } else {
                gain
            },
        ]);
    }
    crate::retail::rank(&ranks, out)
}

// Quick suggestions only. Preserve both sides of any price/stat tradeoff,
// all unknown effects and any observation beating the proposed substitute.
// Rows: constraint group, copper, measured DPS or missing, 13 independent axes.
pub fn pareto(rows: &[f64], out: &mut [f64]) -> Result<usize> {
    const WIDTH: usize = 16;
    if rows.len() % WIDTH != 0 || out.len() < rows.len() / WIDTH {
        return Err(());
    }
    let mut groups = std::collections::BTreeMap::<usize, Vec<(usize, &[f64])>>::new();
    for (i, row) in rows.chunks_exact(WIDTH).enumerate() {
        if row[3..].iter().any(|&v| integer(v).is_err()) || row[3..10].iter().all(|&v| v == 0.) {
            continue;
        }
        groups.entry(index(row[0])?).or_default().push((i, row));
    }
    let mut n = 0;
    for group in groups.values() {
        for &(i, a) in group {
            if group.iter().any(|&(_, b)| {
                b[1] <= a[1]
                    && (a[2].is_nan() || b[2] >= a[2])
                    && b[3..].iter().zip(&a[3..]).all(|(x, y)| x >= y)
                    && b[3..14].iter().zip(&a[3..14]).any(|(x, y)| x > y)
            }) {
                out[n] = i as f64;
                n += 1;
            }
        }
    }
    Ok(n)
}
