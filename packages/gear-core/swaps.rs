//! Preserve the first-seen order of recurring changes. A swap group is
//! identified by the original loadout with just those slots replaced.
use super::*;

fn parts(job: &Prepared, g: &Gear) -> Vec<Gear> {
    let mut groups = Vec::<(usize, Gear, bool)>::new();
    for (s, (&old, &new)) in job.original.iter().zip(g).enumerate() {
        if old == new {
            continue;
        }
        let key = match s {
            11 | 13 | 15 => s - 1,
            _ => s,
        };
        if groups.last().is_none_or(|v| v.0 != key) {
            groups.push((key, job.original, false));
        }
        let (_, part, bonus) = groups.last_mut().unwrap();
        part[s] = new;
        *bonus |= job.stats[old].set || job.stats[new].set;
    }
    if groups.iter().filter(|v| v.2).count() > 1 {
        let mut merged = job.original;
        groups.retain(|(_, gear, set)| {
            if *set {
                for (s, &v) in gear.iter().enumerate() {
                    if v != job.original[s] {
                        merged[s] = v
                    }
                }
            }
            !*set
        });
        groups.push((SLOTS, merged, true));
    }
    groups.into_iter().map(|(_, gear, _)| gear).collect()
}

fn probes(job: &Prepared, market: &Market, pool: &[Gear], cap: usize) -> Vec<Gear> {
    let mut frequencies = HashMap::new();
    let mut order = vec![];
    for g in pool {
        let changes = parts(job, g);
        if changes.len() <= 1 {
            continue;
        }
        for part in changes {
            let count = frequencies.entry(part).or_insert(0usize);
            if *count == 0 {
                order.push(part)
            }
            *count += 1;
        }
    }
    order.sort_by_key(|g| std::cmp::Reverse(frequencies[g]));
    order
        .into_iter()
        .take_while(|g| frequencies[g] >= 2)
        .filter(|g| market.valid(g) && market.price(g).is_some())
        .take(cap)
        .collect()
}

fn beam(m: &Market, model: &Model) -> Check<Vec<Gear>> {
    let mut ids = vec![0.; SLOTS * model.limit];
    let n = quick(m, model, &mut ids).map_err(|_| "Invalid preview")?;
    Ok(ids[..n]
        .chunks_exact(SLOTS)
        .map(|row| std::array::from_fn(|i| row[i] as usize))
        .collect())
}

pub(in super::super) fn preview(job: &Prepared, data: &[u8]) -> Check<Vec<u8>> {
    let (own, refine): (bool, bool) = parse(data)?;
    let market = job.market(own);
    let fit = job.forecast.get().ok_or("Missing forecast")?;
    let model = Model::read(&fit.beam.args, job.stats.len()).map_err(|_| "Invalid forecast")?;
    let adjusted = beam(&market, &model)?;
    let mut linear = Beam {
        args: vec![
            model.limit as f64,
            model.compensated as u8 as f64,
            0.,
            0.,
            0.,
        ],
        indices: vec![],
        weights: fit.raw.clone(),
        own,
    };
    linear.args.extend(model.hand);
    linear.args.extend([0., 0.]);
    linear.compile(job)?;
    let raw = beam(
        &market,
        &Model::read(&linear.args, job.stats.len()).map_err(|_| "Invalid linear preview")?,
    )?;
    let mut seen = HashSet::new();
    let mut pool = vec![];
    for i in 0..adjusted.len().max(raw.len()) {
        for &g in [adjusted.get(i), raw.get(i)].into_iter().flatten() {
            if seen.insert(g) {
                pool.push(g)
            }
        }
    }
    let trials = if refine && pool.len() > model.limit {
        probes(job, &market, &pool, 24.min(model.limit / 3))
    } else {
        vec![]
    };
    encode(&(pool, trials))
}

#[derive(Deserialize)]
struct Measured {
    pool: Vec<Gear>,
    probes: Vec<Gear>,
    baseline: Vec<f64>,
    scores: Vec<Vec<f64>>,
}

pub(in super::super) fn refine(job: &Prepared, data: &[u8]) -> Check<Vec<u8>> {
    let rows: Measured = parse(data)?;
    if rows.probes.len() != rows.scores.len()
        || rows.baseline.len() != 32
        || rows
            .pool
            .iter()
            .chain(&rows.probes)
            .flatten()
            .any(|&v| v >= job.stats.len())
    {
        return Err("Invalid swap calibration");
    }
    let market = job.market(false);
    let fit = job.forecast.get().ok_or("Missing forecast")?;
    let model = Model::read(&fit.beam.args, job.stats.len()).map_err(|_| "Invalid forecast")?;
    let mut offsets = HashMap::new();
    for (gear, scores) in rows.probes.iter().zip(&rows.scores) {
        let diff = crate::calibration::paired(&rows.baseline, scores, 1.)?;
        let (gain, sd) = crate::fights::moments(&diff, true).map_err(|_| "Invalid swap samples")?;
        let residual = gain - model.estimate(&market, gear);
        if residual.abs() > 2. * sd / (scores.len() as f64).sqrt() {
            offsets.insert(*gear, residual);
        }
    }
    if offsets.is_empty() {
        return encode(&rows.pool);
    }
    let mut single = vec![];
    let mut damage = vec![];
    let mut efficient = vec![];
    for &g in &rows.pool {
        if g == job.original {
            continue;
        }
        let changes = parts(job, &g);
        let adjustment = model.sum(
            changes
                .iter()
                .map(|key| offsets.get(key).copied().unwrap_or_default()),
        );
        let gain = model.estimate(&market, &g) + adjustment;
        let price = market.price(&g).ok_or("Invalid swap receipt")?;
        if changes.len() == 1 {
            single.push(g)
        }
        let row = Candidate {
            key: g,
            gain,
            price,
        };
        damage.push(row);
        if price > 0 && gain > 0. {
            efficient.push(row)
        }
    }
    damage.sort_unstable_by(rank);
    efficient.sort_unstable_by(paid);
    let mut result = vec![job.original];
    result.extend(single.into_iter().take(model.limit / 3));
    for (i, candidate) in damage.iter().enumerate() {
        result.push(candidate.key);
        if let Some(other) = efficient.get(i) {
            result.push(other.key)
        }
    }
    let mut seen = HashSet::new();
    result.retain(|g| seen.insert(*g));
    encode(&result)
}

pub(in super::super) fn canonical(job: &Prepared, data: &[u8]) -> Check<Vec<u8>> {
    let mut rows: Vec<Gear> = parse(data)?;
    for g in &mut rows {
        if g[10] > g[11]
            && job.stats.get(g[10]).ok_or("Missing ring")?.ring
            && job.stats[g[11]].ring
        {
            g.swap(10, 11);
        }
    }
    encode(&rows)
}
