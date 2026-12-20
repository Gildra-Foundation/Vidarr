//! Decisions on measured Retail DPS. A 32-fight probe can only nominate
//! candidates. The comparison and both leaderboards use standard runs.
use super::Result;

fn margin(a: f64, b: f64) -> f64 {
    let (a, b) = (a.max(0.), b.max(0.));
    let scale = a.max(b);
    if scale == 0. {
        return 0.;
    }
    // Normalize before squaring, like Math.hypot on the original Node worker.
    let x = a / scale;
    let y = b / scale;
    1.96 * ((x * x + y * y).sqrt() * scale)
}

pub fn compare(data: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[base, error, confidence, dps, se, level] = data else {
        return Err(());
    };
    if out.len() < 6 {
        return Err(());
    }
    if base <= 0. || dps <= 0. || ![base, error, dps, se].iter().all(|v| v.is_finite()) {
        return Ok(0);
    }
    let delta = dps - base;
    let m = margin(error, se);
    out[..5].copy_from_slice(&[
        delta,
        delta / base * 100.,
        confidence.min(level),
        m.ceil(),
        m / base * 100.,
    ]);
    out[5] = u8::from(delta.abs() > m) as f64;
    Ok(6)
}

// Prior records contain DPS, exact cost and a UTF-16 tiebreak from Node.
// Missing prior records have DPS 0. Avoid recomputing the receipt unless
// its value or a price tiebreak can actually affect the result.
pub fn observe(prior: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[base, error, dps, se, cost] = args else {
        return Err(());
    };
    if prior.len() != 9 || out.len() < 4 {
        return Err(());
    }
    let wins = |old: &[f64]| {
        dps > old[0] || (dps == old[0] && (cost < old[1] || (cost == old[1] && old[2] != 0.)))
    };
    let gain = dps - base;
    let significant = gain > margin(error, se);
    let value = &prior[6..];
    let price = cost / gain;
    let old_price = if value[0] > 0. {
        value[1] / (value[0] - base)
    } else {
        f64::INFINITY
    };
    let flags = [
        wins(prior),
        significant,
        significant && wins(&prior[3..]),
        significant && (price < old_price || (price == old_price && wins(value))),
    ];
    for (v, b) in out.iter_mut().zip(flags) {
        *v = u8::from(b) as f64
    }
    Ok(4)
}
fn interval(row: &[f64]) -> (f64, f64) {
    let radius = 3. * row[1].max(0.1 * row[0] / row[2].sqrt());
    (row[0] - radius, row[0] + radius)
}
pub fn screen(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    if rows.len() % 4 != 0 || out.len() < rows.len() / 4 || !matches!(args.len(), 6 | 10) {
        return Err(());
    }
    let (low, high) = interval(args);
    let mut peak = low.max(interval(&args[3..]).0);
    let mut value = if args.len() == 10 {
        (interval(&args[6..]).0 - high).max(0.) / args[9]
    } else {
        0.
    };
    for row in rows.chunks_exact(4) {
        let lower = interval(row).0;
        peak = peak.max(lower);
        value = value.max((lower - high) / row[3]);
    }
    let mut n = 0;
    for (i, row) in rows.chunks_exact(4).enumerate() {
        let upper = interval(row).1;
        if upper >= peak || (upper - low) / row[3] >= value {
            out[n] = i as f64;
            n += 1
        }
    }
    Ok(n)
}

// Preserve the direction of each ratio: the cheap screening pass compares
// gain/cost, while precise measurements use cost/gain. Their rounding can
// differ at the last bit. Keys use the caller's existing collation on ties.
pub fn rank_receipts(data: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[mode, a, x, b, y, base, error, flag_a, flag_b] = data else {
        return Err(());
    };
    let answer = out.first_mut().ok_or(())?;
    let nonzero = |v: f64| v != 0. && !v.is_nan();
    let fallback = |diff: f64| {
        if nonzero(diff) {
            diff
        } else if a != b {
            b - a
        } else {
            x - y
        }
    };
    let value = |gain: f64, cost: f64| {
        if cost != 0. {
            gain / cost
        } else if gain > 0. {
            f64::INFINITY
        } else if gain < 0. {
            f64::NEG_INFINITY
        } else {
            0.
        }
    };
    *answer = match super::index(mode)? {
        0 => fallback(0.),
        1 => fallback(value(b - base, y) - value(a - base, x)),
        2 => fallback(x / (a - base) - y / (b - base)),
        3 => fallback(if a > 0. && b > 0. { x / a - y / b } else { 0. }),
        4 => {
            if flag_a != flag_b {
                flag_b - flag_a
            } else {
                fallback(x - y)
            }
        }
        5 => fallback(x / flag_a - y / flag_b),
        6 | 7 => {
            let reference = base + if mode == 6. { -1.96 } else { 1.96 } * error;
            if a <= reference || x < 0. {
                1.
            } else if y < 0. {
                -1.
            } else {
                fallback(x / (a - reference) - y / (b - reference))
            }
        }
        _ => return Err(()),
    };
    Ok(1)
}

// One transition per measurement. Row 0 is the candidate, then the three
// observed DPS receipts, value, DPS, preferred, lower/upper endpoint and
// the visible shortlist. The caller supplies stable locale key ordinals.
pub fn leaders(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[base, error, objective, exact, endpoints, limit, se] = args else {
        return Err(());
    };
    let limit = super::index(limit)?;
    if !(1..=3).contains(&limit) || data.len() < 27 || data.len() % 3 != 0 || out.len() < 8 + limit
    {
        return Err(());
    }
    let score = |i: usize| data[i * 3];
    let price = |i: usize| data[i * 3 + 1];
    let key = |i: usize| data[i * 3 + 2];
    let active = |i: usize| price(i) >= 0.;
    let cmp = |a: usize, b: usize, mode: f64| {
        let mut v = [0.];
        // All internal callers have a fixed mode and an exact-sized output.
        let _ = rank_receipts(
            &[
                mode,
                score(a),
                price(a),
                score(b),
                price(b),
                base,
                error,
                0.,
                0.,
            ],
            &mut v,
        );
        if v[0] == 0. {
            key(a) - key(b)
        } else {
            v[0]
        }
    };
    let order = |a: &usize, b: &usize, mode: f64| {
        cmp(*a, *b, mode)
            .partial_cmp(&0.)
            .unwrap_or(std::cmp::Ordering::Equal)
    };
    let insert = |rows: &mut Vec<usize>, top: bool| {
        if let Some(old) = rows.iter_mut().find(|&&mut i| key(i) == key(0)) {
            if if top {
                cmp(0, *old, 0.) < 0.
            } else {
                price(0) < price(*old)
            } {
                *old = 0
            }
        } else {
            rows.push(0)
        }
    };
    let idx = |i: usize| if active(i) { i as f64 } else { -1. };
    for i in 1..=8 {
        out[i - 1] = idx(i)
    }
    if exact != 0. && (!active(3) || cmp(0, 3, 0.) <= 0.) {
        let mut top: Vec<_> = (1..=3).filter(|&i| active(i)).collect();
        insert(&mut top, true);
        top.sort_by(|a, b| order(a, b, 0.));
        out[..3].fill(-1.);
        for (r, i) in out[..3].iter_mut().zip(top) {
            *r = i as f64
        }
    }
    if error >= 0. && score(0) - base > margin(error, se) {
        for (i, mode) in [(4, 1.), (5, 0.)] {
            if !active(i) || cmp(0, i, mode) < 0. {
                out[i - 1] = 0.;
            }
        }
        out[5] = if objective == 1. { out[3] } else { out[4] };
        if endpoints != 0. {
            for i in [7, 8] {
                if cmp(0, i, (i - 1) as f64) < 0. {
                    out[i - 1] = 0.;
                }
            }
        }
    }
    let mut list: Vec<_> = (9..data.len() / 3).collect();
    insert(&mut list, false);
    list.sort_by(|a, b| order(a, b, objective));
    list.truncate(limit);
    if out[5] >= 0. {
        let confirmed = out[5] as usize;
        if !list.iter().any(|&i| key(i) == key(confirmed)) {
            list.truncate(limit - 1);
            list.push(confirmed);
            list.sort_by(|a, b| order(a, b, objective));
        }
    }
    let n = 8 + list.len();
    for (r, i) in out[8..].iter_mut().zip(list) {
        *r = i as f64
    }
    Ok(n)
}
