//! Fit the joint DPS surface once and retain the same calibrated response
//! across purchased gear, owned upgrades, and a resumed preview.
use super::*;
#[path = "swaps.rs"]
pub(super) mod swaps;
use crate::curves::{Axis, Curve as Response};
use crate::fights::mean;

#[derive(Deserialize)]
struct Design {
    axes: Vec<Axis>,
    means: Vec<f64>,
    curves: Vec<Response>,
    weights: Weights,
    errors: Weights,
    hands: Weights,
    limit: usize,
    ratings: Vec<usize>,
    compensated: bool,
}

pub(super) struct Forecast {
    beam: Beam,
    raw: Weights,
    errors: Weights,
    curves: Vec<Response>,
    ratings: Vec<usize>,
}

pub(super) fn install(job: &Prepared, data: &[u8]) -> Check<Vec<u8>> {
    let spec: Design = parse(data)?;
    let axes: Vec<_> = spec.axes.iter().map(|&(_, a, b)| (a, b)).collect();
    if axes.len() > 3
        || spec.means.len() != 1 << axes.len()
        || spec.limit == 0
        || spec.limit > 65536
        || axes.iter().any(|&(a, b)| a > 0. || b < 0. || b <= a)
    {
        return Err("Invalid factorial design");
    }
    let mut fitted = spec.weights.clone();
    let mut local = Weights::new();
    let mut indices = vec![];
    for (j, &(stat, lo, hi)) in spec.axes.iter().enumerate() {
        indices.push(stat);
        let stride = 1 << (axes.len() - 1 - j);
        let diffs: Vec<_> = spec
            .means
            .iter()
            .enumerate()
            .filter(|(k, _)| k & stride == 0)
            .map(|(k, x)| spec.means[k + stride] - x)
            .collect();
        fitted.insert(
            stat,
            mean(&diffs).map_err(|_| "Invalid contrast")? / (hi - lo),
        );
        let axis = |x| {
            let mut point = [0.; 3];
            point[j] = x;
            Model::surface(&axes, &spec.means, &point).unwrap()
        };
        local.insert(stat, (axis(hi) - axis(lo)) / (hi - lo));
    }
    let mut labels = vec![];
    let mut curves = vec![];
    for curve in spec.curves {
        if curve.knots.len() < 2
            || curve.knots.len() != curve.segments.len() + 1
            || curve.knots.len() != curve.errors.len()
            || curve.knots.windows(2).any(|p| p[1].0 <= p[0].0)
        {
            return Err("Malformed cached response");
        }
        let applied = curve.material(spec.ratings.contains(&curve.stat));
        labels.push((applied, curve.boundaries()));
        if applied {
            if !indices.contains(&curve.stat) {
                indices.push(curve.stat)
            }
            curves.push(curve);
        }
    }
    let mut args = vec![
        spec.limit as f64,
        spec.compensated as u8 as f64,
        indices.len() as f64,
        axes.len() as f64,
        curves.len() as f64,
    ];
    args.extend((14..17).map(|h| *spec.hands.get(&h).unwrap_or(&0.)));
    for i in &indices {
        args.push(*fitted.get(i).ok_or("Missing response weight")?)
    }
    for &(a, b) in &axes {
        args.extend([a, b])
    }
    args.extend(&spec.means);
    args.push(Model::surface(&axes, &spec.means, &[0.; 3]).ok_or("Origin outside surface")?);
    for c in &curves {
        args.extend([
            indices.iter().position(|i| *i == c.stat).unwrap() as f64,
            *local.get(&c.stat).unwrap_or(&0.),
            c.knots.len() as f64,
        ]);
        for &(x, y) in &c.knots {
            args.extend([x, y])
        }
    }
    let reply = encode(&(&fitted, labels))?;
    let mut beam = Beam {
        args,
        indices,
        weights: fitted,
        own: false,
    };
    beam.compile(job)?;
    job.forecast
        .set(Forecast {
            beam,
            raw: spec.weights,
            errors: spec.errors,
            curves,
            ratings: spec.ratings,
        })
        .map_err(|_| "Forecast already installed")?;
    Ok(reply)
}

pub(super) fn preview(job: &Prepared, own: bool) -> Check<Vec<u8>> {
    let fit = job.forecast.get().ok_or("Missing forecast")?;
    let model = Model::read(&fit.beam.args, job.stats.len()).map_err(|_| "Invalid forecast")?;
    let mut out = vec![0.; model.limit * SLOTS];
    let n = quick(&job.market(own), &model, &mut out).map_err(|_| "Invalid beam search")?;
    encode(&out[..n].iter().map(|v| *v as usize).collect::<Vec<_>>())
}

impl Forecast {
    fn reserve(&self, job: &Prepared, market: &Market, limit: usize) -> Vec<Gear> {
        let mut reserved = vec![];
        if limit < 4 {
            return reserved;
        }
        for c in &self.curves {
            for knee in c.boundaries() {
                let mut nearest: [Option<(f64, u64, Gear)>; 2] = [None, None];
                for &(s, items) in &market.domains {
                    if s >= 14 {
                        continue;
                    }
                    let old = market.original[s];
                    let start = job.stats[old].get(c.stat);
                    for &value in items {
                        let id = value as usize;
                        if id == old || id == 0 || !job.stats[id].calibrate {
                            continue;
                        }
                        let delta = job.stats[id].get(c.stat) - start;
                        if delta == 0. {
                            continue;
                        }
                        let side = &mut nearest[(delta >= knee) as usize];
                        let distance = (delta - knee).abs();
                        if side.is_some_and(|prior| prior.0 < distance) {
                            continue;
                        }
                        let mut g = market.original;
                        g[s] = id;
                        if market.valid(&g) {
                            if let Some(cost) = market.price(&g) {
                                let choice = (distance, cost, g);
                                if side.is_none_or(|prior| choice < prior) {
                                    *side = Some(choice)
                                }
                            }
                        }
                    }
                }
                for (_, _, g) in nearest.into_iter().flatten() {
                    if !reserved.contains(&g) {
                        reserved.push(g)
                    }
                    if reserved.len() >= (limit / 6).max(1) {
                        return reserved;
                    }
                }
            }
        }
        reserved
    }

    fn interval(&self, job: &Prepared, model: &Model, g: &Gear, margin: f64) -> Option<(f64, f64)> {
        let mut delta = Stats::default();
        for (slot, (&old, &new)) in job.original.iter().zip(g).enumerate() {
            if old == new {
                continue;
            }
            if slot >= 14 || !job.stats[old].plain || !job.stats[new].plain {
                return None;
            }
            for &(i, v) in &job.stats[old].values {
                delta.add(i, -v)
            }
            for &(i, v) in &job.stats[new].values {
                delta.add(i, v)
            }
        }
        let mut selected = [0.; MAX_AXES];
        for (k, &i) in self.beam.indices.iter().enumerate() {
            selected[k] = delta.get(i)
        }
        let joint = model.interpolate(&selected)?;
        let mut error = 0.;
        for c in &self.curves {
            error += c.uncertainty(delta.get(c.stat), self.ratings.contains(&c.stat))?;
        }
        for &(i, x) in &delta.values {
            if x != 0. && (*self.raw.get(&i)? < 0. || *self.beam.weights.get(&i)? < 0.) {
                return None;
            }
        }
        error += 3.
            * model.sum(
                delta
                    .values
                    .iter()
                    .map(|(i, v)| v.abs() * self.errors.get(i).copied().unwrap_or_default()),
            );
        let changes = delta.values.iter().filter(|(_, v)| *v != 0.);
        let raw = model.sum(changes.clone().map(|(i, v)| self.raw[i] * v));
        let fitted = model.sum(changes.clone().map(|(i, v)| self.beam.weights[i] * v));
        let mixed = joint - model.origin
            + model.sum(
                changes
                    .filter(|(i, _)| !self.beam.indices.contains(i))
                    .map(|(i, v)| self.raw[i] * v),
            );
        Some((
            raw.min(fitted).min(mixed) - margin - error,
            raw.max(fitted).max(mixed) + margin + error,
        ))
    }
}

pub(super) fn screen(job: &Prepared, data: &[u8]) -> Check<Vec<u8>> {
    let (own, reserve, baseline, pool): (bool, bool, f64, Vec<Gear>) = parse(data)?;
    let fit = job.forecast.get().ok_or("Missing forecast")?;
    let model = Model::read(&fit.beam.args, job.stats.len()).map_err(|_| "Invalid forecast")?;
    let market = job.market(own);
    let reserved = if reserve {
        fit.reserve(job, &market, model.limit)
    } else {
        vec![]
    };
    let mut bounds = HashMap::new();
    let (mut best, mut value) = (0f64, 0f64);
    for &g in &pool {
        if g == job.original || reserved.contains(&g) {
            continue;
        }
        if g.iter().any(|&i| i >= job.stats.len()) {
            return Err("Unknown candidate");
        }
        if let Some((lo, hi)) = fit.interval(job, &model, &g, baseline.abs() * 0.001) {
            let cost = market.price(&g).ok_or("Invalid pool receipt")?;
            best = best.max(lo);
            if cost > 0 {
                value = value.max(lo / cost as f64)
            }
            bounds.insert(g, (hi, cost));
        }
    }
    let mut damage = vec![];
    let mut paid = vec![];
    let mut rejected = HashSet::new();
    for (&g, &(high, price)) in &bounds {
        if high >= best || (price > 0 && high > 0. && high >= value * price as f64) {
            damage.push((-high, price, g));
            if price > 0 && high > 0. {
                paid.push((-high / price as f64, price, g))
            }
        } else {
            rejected.insert(g);
        }
    }
    let mut rows = vec![job.original];
    for objective in [damage, paid] {
        if let Some((_, _, g)) = objective
            .into_iter()
            .min_by(|a, b| a.partial_cmp(b).unwrap())
        {
            rows.push(g)
        }
    }
    rows.extend(reserved);
    rows.extend(pool.into_iter().filter(|g| !rejected.contains(g)));
    let mut seen = HashSet::new();
    rows.retain(|g| seen.insert(*g));
    rows.truncate(model.limit);
    encode(&(rows, rejected.len()))
}
