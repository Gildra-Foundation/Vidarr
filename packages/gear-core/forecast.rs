//! Fit the joint DPS surface once and retain the same calibrated response
//! across purchased gear, owned upgrades, and a resumed preview.
use super::*;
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
