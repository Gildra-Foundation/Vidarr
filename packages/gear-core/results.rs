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

// One precise receipt, then peak, distinct second, confirmed DPS, preferred
// tied receipt, distinct tied alternative and best gain outside the interval.
// A changed peak invalidates only the classification of the observed prefix.
pub fn precision(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[base, discover, same] = args else {
        return Err(());
    };
    if data.len() != 35 || out.len() < 7 {
        return Err(());
    }
    let candidate = &data[..5];
    let row = |i: usize| &data[5 * i..5 * i + 5];
    let better = |i: usize, mode: f64| -> Result<bool> {
        if out_of_rank(i, data) {
            return Ok(true);
        }
        let previous = row(i);
        let mut rank = [0.];
        rank_receipts(
            &[
                mode,
                candidate[0],
                candidate[2],
                previous[0],
                previous[2],
                base,
                0.,
                candidate[3],
                previous[3],
            ],
            &mut rank,
        )?;
        Ok(rank[0] < 0. || (rank[0] == 0. && previous[4] < 0.))
    };
    let mut ids = [1, 2, 3, 4, 5, 6];
    let mut reset = false;
    if discover != 0. {
        if better(1, 0.)? {
            if !out_of_rank(1, data) {
                if same == 0. {
                    ids[1] = 1;
                }
                reset = same == 0. || candidate[..2] != row(1)[..2];
            }
            ids[0] = 0;
        } else if same == 0. && better(2, 0.)? {
            ids[1] = 0;
        }
    }
    let peak = row(ids[0]);
    if peak[0] <= 0. || candidate[0] <= 0. {
        return Err(());
    }
    let confirmed = candidate[3] != 0.;
    if confirmed && better(3, 0.)? {
        ids[2] = 0;
    }
    if reset {
        ids[3..].fill(7);
    }
    if (candidate[0] - peak[0]).abs() <= margin(candidate[1], peak[1]) {
        if reset || better(4, 4.)? {
            ids[3] = 0;
        }
        if ids[0] != 0 && same == 0. && (reset || better(5, 4.)?) {
            ids[4] = 0;
        }
    } else if confirmed && (reset || better(6, 2.)?) {
        ids[5] = 0;
    }
    for (r, i) in out[..6].iter_mut().zip(ids) {
        *r = if i == 7 || out_of_rank(i, data) {
            -1.
        } else {
            i as f64
        };
    }
    out[6] = reset as u8 as f64;
    Ok(7)
}
fn out_of_rank(index: usize, data: &[f64]) -> bool {
    data[5 * index + 2] < 0.
}

// Auction-wide screening. Ask the adapter for an alias only when a new
// receipt could actually enter the three distinct finalists. Empty output
// requests the identity comparison for this candidate.
pub fn market(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[retain, duplicate, confirmed, base, error] = args else {
        return Err(());
    };
    if data.len() != 40 || out.len() < 7 {
        return Err(());
    }
    let row = |i: usize| &data[5 * i..5 * i + 5];
    let exists = |i| row(i)[1] >= 0.;
    let wins = |i: usize, mode: f64| -> Result<bool> {
        let old = row(i);
        if !exists(i) && mode < 6. {
            return Ok(true);
        }
        let mut v = [0.];
        rank_receipts(
            &[
                mode, data[0], data[1], old[0], old[1], base, error, data[2], old[2],
            ],
            &mut v,
        )?;
        Ok(v[0] < 0.
            || (v[0] == 0.
                && if mode >= 6. {
                    old[4] < 0.
                } else {
                    data[3] < old[3]
                }))
    };
    for i in 1..=7 {
        out[i - 1] = if exists(i) { i as f64 } else { -1. };
    }
    if retain != 0. && wins(3, 0.)? {
        if duplicate == -2. && exists(1) {
            return Ok(0);
        }
        if duplicate < 0. || (matches!(duplicate, 1. | 2. | 3.) && wins(duplicate as usize, 0.)?) {
            let mut j = 0;
            let mut inserted = false;
            out[..3].fill(-1.);
            for i in 1..=3 {
                if !exists(i) || i as f64 == duplicate {
                    continue;
                }
                if !inserted && wins(i, 0.)? {
                    out[j] = 0.;
                    inserted = true;
                    j += 1;
                }
                if j == 3 {
                    break;
                }
                out[j] = i as f64;
                j += 1;
            }
            if !inserted && j < 3 {
                out[j] = 0.;
            }
        }
    } else if retain == 0. && wins(1, 0.)? {
        out[0] = 0.;
    }
    if confirmed != 0. {
        if wins(4, 0.)? {
            out[3] = 0.;
        }
        if wins(5, 5.)? {
            out[4] = 0.;
        }
        if error >= 0. {
            for i in [6, 7] {
                if wins(i, i as f64)? {
                    out[i - 1] = 0.;
                }
            }
        }
    }
    Ok(7)
}

// Classify every refined receipt directly against the highest measured
// mean. A chain of overlapping intervals cannot extend the tie group.
// Row: DPS, standard error, copper, locale key ordinal, confirmed gain.
pub fn publish(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    use std::cmp::Ordering;
    let &[base, value, verify, full, ref refined @ ..] = args else {
        return Err(());
    };
    let n = data.len() / 5;
    if n == 0 || data.len() % 5 != 0 || refined.is_empty() || out.len() < 7 + refined.len() + n {
        return Err(());
    }
    let mut ranked = refined
        .iter()
        .copied()
        .map(super::index)
        .collect::<Result<Vec<_>>>()?;
    if ranked.iter().any(|&i| i >= n) || data.iter().any(|x| !x.is_finite()) {
        return Err(());
    }
    let dps = |i: usize| data[5 * i];
    let se = |i: usize| data[5 * i + 1];
    let cost = |i: usize| data[5 * i + 2];
    let key = |i: usize| data[5 * i + 3];
    let confirmed = |i: usize| data[5 * i + 4] != 0.;
    let score = |a: usize, b: usize| {
        dps(b)
            .total_cmp(&dps(a))
            .then_with(|| cost(a).total_cmp(&cost(b)))
    };
    let measured = |a: usize, b: usize| score(a, b).then_with(|| key(a).total_cmp(&key(b)));
    let efficient = |a: usize, b: usize| {
        let price = |i| cost(i) / (dps(i) - base);
        price(a)
            .partial_cmp(&price(b))
            .unwrap_or(Ordering::Equal)
            .then_with(|| measured(a, b))
    };
    ranked.sort_by(|&a, &b| measured(a, b));
    let peak = ranked[0];
    let ties: Vec<_> = ranked
        .iter()
        .copied()
        .filter(|&i| dps(peak) - dps(i) <= margin(se(peak), se(i)))
        .collect();
    let preferred = *ties
        .iter()
        .min_by(|&&a, &&b| {
            confirmed(b)
                .cmp(&confirmed(a))
                .then_with(|| cost(a).total_cmp(&cost(b)))
                .then_with(|| measured(a, b))
        })
        .ok_or(())?;
    let mut premium = vec![false; n];
    for &i in &ties {
        premium[i] = cost(i) > cost(preferred)
    }
    let mut order: Vec<_> = (0..n).collect();
    order.sort_by(|&a, &b| {
        confirmed(b)
            .cmp(&confirmed(a))
            .then_with(|| premium[a].cmp(&premium[b]))
            .then_with(|| {
                if value != 0. && confirmed(a) && confirmed(b) {
                    efficient(a, b)
                } else {
                    (b == preferred)
                        .cmp(&(a == preferred))
                        .then_with(|| score(a, b))
                }
            })
    });
    let gold = if verify != 0. {
        ranked
            .iter()
            .copied()
            .filter(|&i| confirmed(i) && !premium[i])
            .min_by(|&a, &b| efficient(a, b))
    } else {
        None
    };
    let best = if confirmed(preferred) {
        preferred
    } else {
        ranked
            .iter()
            .copied()
            .find(|&i| confirmed(i))
            .unwrap_or(preferred)
    };
    let radius = ranked
        .get(1)
        .map_or(0., |&i| margin(se(peak), se(i)).ceil());
    out[..7].copy_from_slice(&[
        peak as f64,
        preferred as f64,
        best as f64,
        gold.map_or(-1., |i| i as f64),
        (ties.len() == 1) as u8 as f64,
        radius,
        ties.len() as f64,
    ]);
    if full != 0. {
        let visible = [
            Some(best),
            Some(order[0]),
            Some(peak),
            Some(preferred),
            ranked.get(1).copied(),
            ties.get(1).copied(),
            gold,
        ];
        order.retain(|i| visible.contains(&Some(*i)));
    }
    let size = 7 + ties.len() + order.len();
    for (cell, i) in out[7..].iter_mut().zip(ties.into_iter().chain(order)) {
        *cell = i as f64
    }
    Ok(size)
}

// Scenario simulation budget is three. Each row is gain, price, locale
// key and significance. Keep the requested leader even when unconfirmed.
pub fn scenarios(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[value] = args else { return Err(()) };
    if rows.len() % 4 != 0 || out.len() < 3 || rows.iter().any(|x| !x.is_finite()) {
        return Err(());
    }
    let mut picks = [None; 3];
    for (i, row) in rows.chunks_exact(4).enumerate() {
        let confirmed = row[0] > 0. && row[3] != 0.;
        for (slot, &mode) in [if value != 0. { 3. } else { 0. }, 3., 0.]
            .iter()
            .enumerate()
        {
            if slot != 0 && !confirmed {
                continue;
            }
            if let Some(j) = picks[slot] {
                let b = &rows[4 * j..4 * j + 4];
                let mut score = [0.];
                rank_receipts(
                    &[mode, row[0], row[1], b[0], b[1], 0., 0., 0., 0.],
                    &mut score,
                )?;
                if score[0] > 0. || (score[0] == 0. && row[2] >= b[2]) {
                    continue;
                }
            }
            picks[slot] = Some(i);
        }
    }
    let mut count = 0;
    for i in picks.into_iter().flatten() {
        if let Some(old) = out[..count]
            .iter()
            .position(|&j| rows[j as usize * 4 + 2] == rows[i * 4 + 2])
        {
            out[old] = i as f64;
        } else {
            out[count] = i as f64;
            count += 1;
        }
    }
    Ok(count)
}

// No receipt archive is required for the streaming precision pass. Six
// optional records: cheapest tie, outside value, confirmed DPS, peak,
// runner-up and tied alternative. Rows are DPS, SE, price, verified, key.
pub fn stream_report(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[base, complete, by_value] = args else {
        return Err(());
    };
    if rows.len() != 30 || out.len() < 16 || rows.iter().any(|x| !x.is_finite()) {
        return Err(());
    }
    let dps = |i: usize| rows[5 * i];
    let se = |i: usize| rows[5 * i + 1];
    let cost = |i: usize| rows[5 * i + 2];
    let key = |i: usize| rows[5 * i + 4];
    let present = |i| (dps(i) > 0.).then_some(i);
    let preferred = present(0);
    let verified = preferred.filter(|_| rows[3] != 0.);
    let best = verified.or(present(2)).or(preferred);
    let value = match (present(1), verified) {
        (Some(a), Some(b)) => {
            let mut score = [0.];
            rank_receipts(
                &[2., dps(a), cost(a), dps(b), cost(b), base, 0., 0., 0.],
                &mut score,
            )?;
            Some(if score[0] > 0. || (score[0] == 0. && key(a) > key(b)) {
                b
            } else {
                a
            })
        }
        (a, b) => a.or(b),
    };
    let requested = if by_value != 0. { value.or(best) } else { best };
    out[..4].copy_from_slice(&[
        best.map_or(-1., |i| i as f64),
        value.map_or(-1., |i| i as f64),
        u8::from(present(5).is_none()) as f64,
        if present(3).is_some() && present(4).is_some() {
            margin(se(3), se(4)).ceil()
        } else {
            0.
        },
    ]);
    let picks = [
        requested,
        preferred,
        value,
        present(3),
        present(2),
        present(4),
        present(5),
    ];
    let mut size = 4;
    for &i in picks[..if complete != 0. { 7 } else { 4 }].iter().flatten() {
        let pos = match (4..size)
            .step_by(2)
            .find(|&j| key(out[j] as usize) == key(i))
        {
            Some(j) => j,
            None => {
                size += 2;
                size - 2
            }
        };
        out[pos] = i as f64;
        out[pos + 1] =
            u8::from(present(3).is_some() && (dps(3) - dps(i)).abs() <= margin(se(3), se(i)))
                as f64;
    }
    Ok(size)
}

// Legacy saved checkpoints can lack a full receipt archive. Only nominate
// the third measured set after resolving both members of a close pair.
// Include value and both baseline endpoints independently of that pair.
pub fn rechecks(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[a, ae, b, be] = args else {
        return Err(());
    };
    if rows.len() != 21 || out.len() < 7 || rows.iter().chain(args).any(|x| !x.is_finite()) {
        return Err(());
    }
    let close = rows[3] > 0. && (rows[0] - rows[3]).abs() <= margin(rows[1], rows[4]);
    let (peak, se) = if a >= b { (a, ae) } else { (b, be) };
    let third = close
        && a > 0.
        && b > 0.
        && rows[6] > 0.
        && (rows[6] >= peak || peak - rows[6] <= margin(se, rows[7]));
    let mut size = 0;
    for (i, row) in rows.chunks_exact(3).enumerate() {
        let include = match i {
            0 => close || row[2] == 100.,
            1 => close,
            2 => third,
            _ => row[2] == 100.,
        };
        if include {
            out[size] = i as f64;
            size += 1
        }
    }
    Ok(size)
}

// Input is in canonical option-id order. Stable price/gain ties preserve
// this order without passing strings through the WebAssembly boundary.
// Source: requires combination / pending / unmeasured / measured.
// Result: requires combination / pending / inconclusive / upgrade / loss.
pub fn singles(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[base, error, confidence] = args else {
        return Err(());
    };
    let n = rows.len() / 5;
    if rows.len() % 5 != 0 || out.len() < 8 * n {
        return Err(());
    }
    let mut order: Vec<_> = (0..n).collect();
    let gain = |i: usize| {
        if rows[i * 5 + 1] == 3. {
            rows[i * 5 + 2] - base
        } else {
            f64::NEG_INFINITY
        }
    };
    order.sort_by(|&a, &b| {
        rows[a * 5]
            .total_cmp(&rows[b * 5])
            .then_with(|| gain(b).total_cmp(&gain(a)))
    });
    for (dst, i) in out.chunks_exact_mut(8).zip(order) {
        let row = &rows[i * 5..];
        dst.fill(0.);
        dst[0] = i as f64;
        dst[1] = row[1];
        if row[1] == 3. {
            if compare(
                &[base, error, confidence, row[2], row[3], row[4]],
                &mut dst[2..],
            )? == 0
            {
                return Ok(0);
            }
            dst[1] = if dst[7] == 0. {
                2.
            } else if dst[2] > 0. {
                3.
            } else {
                4.
            };
        }
    }
    Ok(8 * n)
}

// Rows are in locale option-id order. A bare loss can still be a useful
// base for a socket or enchant, so there is no positive-gain threshold.
pub fn proposals(data: &[f64], out: &mut [f64]) -> Result<usize> {
    if out.len() < 2 || data.iter().any(|d| !d.is_finite()) {
        return Err(());
    }
    let mut best = None;
    let mut next = None;
    for (i, &dps) in data.iter().enumerate() {
        if best.is_none_or(|j| dps > data[j]) {
            next = best;
            best = Some(i);
        } else if next.is_none_or(|j| dps > data[j]) {
            next = Some(i);
        }
    }
    for (cell, i) in out.iter_mut().zip([best, next].into_iter().flatten()) {
        *cell = i as f64;
    }
    Ok(data.len().min(2))
}

// A purchase card and the paid comparison use different admissible pools.
// Resolve both on the server so that refreshing a tab cannot re-rank a
// measured or verified winner. Columns are gain, item cost, total (-1 if
// unknown), equipment, confirmed, fully enhanced, verified bits, preferred
// DPS, preferred value and index of a cheaper unresolved tie.
pub fn display(data: &[f64], out: &mut [f64]) -> Result<usize> {
    const WIDTH: usize = 10;
    if data.len() % WIDTH != 0 || out.len() < 4 {
        return Err(());
    }
    let rows: Vec<_> = data.chunks_exact(WIDTH).collect();
    let all: Vec<_> = (0..rows.len()).collect();
    let paid: Vec<_> = all
        .iter()
        .copied()
        .filter(|&i| {
            let r = rows[i];
            r[4] != 0. && super::integer(r[2]).is_ok() && r[0].is_finite() && r[0] > 0.
        })
        .collect();
    let pool = if rows.iter().any(|r| r[6] != 0.) {
        &all
    } else {
        &paid
    };
    let select = |pool: &[usize], value: bool| -> Option<usize> {
        let bit = if value { 2 } else { 1 };
        if let Some(&i) = pool.iter().find(|&&i| rows[i][6] as u8 & bit != 0) {
            return Some(i);
        }
        let significant = |i: usize| rows[i][4] != 0.;
        let any = pool.iter().copied().any(significant);
        if value {
            if let Some(&i) = pool
                .iter()
                .find(|&&i| rows[i][8] != 0. && significant(i) && rows[i][2] >= 0.)
            {
                return Some(i);
            }
        } else if let Some(&i) = pool.iter().find(|&&i| rows[i][7] != 0. && rows[i][2] >= 0.) {
            if significant(i) || !any {
                return Some(i);
            }
        }
        let mut candidates: Vec<_> = pool
            .iter()
            .copied()
            .filter(|&i| {
                significant(i)
                    && rows[i][2] >= 0.
                    && !super::index(rows[i][9]).is_ok_and(|j| pool.contains(&j) && significant(j))
            })
            .collect();
        if candidates.is_empty() {
            let gear = value && pool.iter().any(|&i| significant(i) && rows[i][3] != 0.);
            candidates.extend(
                pool.iter()
                    .copied()
                    .filter(|&i| (!any || significant(i)) && (!gear || rows[i][3] != 0.)),
            );
        }
        let cost = |r: &[f64]| if r[3] != 0. { r[1] } else { r[2] };
        candidates.sort_by(|&i, &j| {
            let (a, b) = (rows[i], rows[j]);
            if value && cost(a) >= 0. && cost(b) >= 0. && a[0] > 0. && b[0] > 0. {
                let p = cost(a) / a[0];
                let q = cost(b) / b[0];
                if p != q {
                    return p.total_cmp(&q);
                }
            }
            b[0].total_cmp(&a[0])
                .then_with(|| b[5].total_cmp(&a[5]))
                .then_with(|| a[1].total_cmp(&b[1]))
        });
        candidates.first().copied()
    };
    let one = |list: &[usize], value| select(list, value).map_or(-1., |i| i as f64);
    out[0] = one(&all, false);
    out[1] = one(&all, true);
    out[2..4].fill(-1.);
    if let (Some(d), Some(v)) = (select(pool, false), select(pool, true)) {
        if rows[d][4] != 0. && rows[v][4] != 0. && rows[d][0] > rows[v][0] {
            out[2] = d as f64;
            out[3] = v as f64;
        }
    }
    Ok(4)
}
