//! Adaptive sampling of ratings and non-linear stat responses. All estimates
//! use matched seed streams. Confirmation replaces the pilot; never append it.
use crate::calibration::{estimate, paired};
use crate::exchange::{encode, parse, Check};
use serde::{Deserialize, Serialize};

pub type Axis = (usize, f64, f64);
type Probe = (Option<usize>, f64);
type Suggestion = (bool, f64, f64, usize, f64);
type Samples = Vec<(f64, Vec<f64>)>;

#[derive(Deserialize)]
struct Design {
    axes: Vec<Axis>,
    ratings: Vec<usize>,
    max_points: usize,
    confirm_points: usize,
    round: i32,
    used: usize,
}

#[derive(Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Segment {
    Plateau,
    Noise,
    Falling,
    Diminishing,
    Rising,
}
use Segment::*;

#[derive(Clone, Deserialize, Serialize)]
pub struct Curve {
    pub stat: usize,
    pub knots: Vec<(f64, f64)>,
    pub segments: Vec<Segment>,
    pub errors: Vec<f64>,
}

impl Curve {
    fn fit(stat: usize, mut rows: Samples) -> Check<Self> {
        rows.sort_by(|a, b| a.0.total_cmp(&b.0));
        let base = &rows
            .iter()
            .find(|r| r.0 == 0.)
            .ok_or("Missing curve reference")?
            .1;
        let mut curve = Self {
            stat,
            knots: vec![],
            segments: vec![],
            errors: vec![],
        };
        let mut previous = None;
        for (j, (x, y)) in rows.iter().enumerate() {
            let (gain, se) = estimate(&paired(base, y, 1.)?)?;
            curve.knots.push((*x, gain));
            curve.errors.push(se);
            if j == 0 {
                continue;
            }
            let (a, b) = &rows[j - 1];
            let diff = paired(b, y, *x - a)?;
            let (slope, error) = estimate(&diff)?;
            let segment = if diff.iter().all(|&x| x == 0.) {
                Plateau
            } else if slope.abs() <= 2. * error {
                Noise
            } else if slope < 0. {
                Falling
            } else if previous.is_some_and(|p: f64| slope < 0.75 * p) {
                Diminishing
            } else {
                Rising
            };
            previous = Some(slope);
            curve.segments.push(segment)
        }
        Ok(curve)
    }

    pub fn material(&self, rating: bool) -> bool {
        if rating {
            return true;
        }
        if self.segments.contains(&Plateau) {
            return self.segments.iter().any(|&v| v != Plateau);
        }
        let (lo, a) = self.knots[0];
        let last = self.knots.len() - 1;
        let (hi, b) = self.knots[last];
        (1..last).any(|j| {
            let (x, y) = self.knots[j];
            let t = (x - lo) / (hi - lo);
            let residual = (y - (a + (b - a) * t)).abs();
            let uncertainty = self.errors[j] + (1. - t) * self.errors[0] + t * self.errors[last];
            residual > 1e-8f64.max(2. * uncertainty)
        })
    }

    pub fn boundaries(&self) -> Vec<f64> {
        self.segments
            .windows(2)
            .enumerate()
            .filter_map(|(i, pair)| {
                ((pair[0] == Plateau) != (pair[1] == Plateau) || pair[1] == Diminishing)
                    .then_some(self.knots[i + 1].0)
            })
            .collect()
    }
    fn refine(&self, rating: bool, choices: &mut Vec<Suggestion>) {
        if !self.material(rating) {
            return;
        }
        for (i, p) in self.knots.windows(3).enumerate() {
            let ((a, b), (x, y), (c, d)) = (p[0], p[1], p[2]);
            let error = (y - (b + (d - b) * (x - a) / (c - a))).abs();
            let kinds = &self.segments[i..i + 2];
            let edge = kinds.contains(&Plateau) && kinds[0] != kinds[1];
            if !edge && !rating && kinds.contains(&Noise) {
                continue;
            }
            let wide = rating && self.knots.len() <= 5 && (x - a).max(c - x) >= 16.;
            if !(wide || edge) && error <= 1e-8f64.max(0.04 * (d - b).abs()) {
                continue;
            }
            for (left, right, kind) in [(a, x, kinds[0]), (x, c, kinds[1])] {
                if kind != Plateau && right - left > 1. {
                    choices.push((
                        edge,
                        if wide { right - left } else { 0. },
                        error,
                        self.stat,
                        ((left + right) / 2.).floor(),
                    ));
                }
            }
        }
    }
}

impl Design {
    fn initial(&self) -> Check<Vec<Probe>> {
        let mut probes = vec![(None, 0.)];
        for &(stat, lo, hi) in &self.axes {
            let mut offsets = vec![lo, hi, (lo / 2.).floor(), (hi / 2.).floor()];
            offsets.sort_by(|a, b| a.partial_cmp(b).unwrap());
            offsets.dedup();
            probes.extend(
                offsets
                    .into_iter()
                    .filter(|&x| x != 0.)
                    .map(|x| (Some(stat), x)),
            );
        }
        if probes.len() > self.max_points {
            return Err("Too many curve probes");
        }
        Ok(probes)
    }
    fn next(&self, curves: &[Curve]) -> (Vec<Probe>, Option<usize>) {
        let mut jobs = vec![];
        if self.round < 2 {
            let mut suggested = vec![];
            for c in curves {
                c.refine(self.ratings.contains(&c.stat), &mut suggested)
            }
            suggested.sort_by(|a, b| b.partial_cmp(a).unwrap());
            for (_, _, _, stat, x) in suggested {
                if jobs.len() >= 6.min(self.max_points.saturating_sub(self.used)) {
                    break;
                }
                let existing = curves.iter().find(|c| c.stat == stat).unwrap().knots.len();
                let selected = jobs.iter().filter(|&&(s, _)| s == Some(stat)).count();
                if selected < 2.min(self.confirm_points.saturating_sub(existing))
                    && !jobs.contains(&(Some(stat), x))
                {
                    jobs.push((Some(stat), x));
                }
            }
            if !jobs.is_empty() {
                return (jobs, None);
            }
        }
        if self.round < 3 {
            let mut highest = 0.;
            let mut best = None;
            for c in curves {
                if !self.ratings.contains(&c.stat)
                    || c.knots.len() > self.confirm_points
                    || !c.segments.contains(&Plateau)
                {
                    continue;
                }
                let error = c.errors.iter().copied().fold(0., f64::max);
                let peak = c.knots.iter().map(|(_, y)| y.abs()).fold(0., f64::max);
                if error > highest && error * 16. > peak {
                    highest = error;
                    best = Some(c);
                }
            }
            if let Some(c) = best {
                jobs.push((None, 0.));
                jobs.extend(
                    c.knots
                        .iter()
                        .filter(|p| p.0 != 0.)
                        .map(|p| (Some(c.stat), p.0)),
                );
                return (jobs, Some(c.stat));
            }
        }
        (jobs, None)
    }
}

pub fn calibrate(config: &[u8], data: &[u8]) -> Check<Vec<u8>> {
    let design: Design = parse(config)?;
    if design.round < 0 {
        return encode(&(design.initial()?, None::<usize>, ()));
    }
    let points: Vec<(usize, Samples)> = parse(data)?;
    let curves: Vec<_> = points
        .into_iter()
        .map(|(i, rows)| Curve::fit(i, rows))
        .collect::<Check<_>>()?;
    let (jobs, confirm) = design.next(&curves);
    if jobs.is_empty() {
        encode(&(jobs, confirm, curves))
    } else {
        encode(&(jobs, confirm, ()))
    }
}

/// The strongest three axes use factorial corners. Ratings get priority
/// for curves even where the current loadout's local slope is zero.
pub fn designs(config: &[u8], data: &[u8]) -> Check<Vec<u8>> {
    let (ratings, cap, weights): (Vec<usize>, usize, std::collections::BTreeMap<usize, f64>) =
        parse(config)?;
    let spans: Vec<Axis> = parse(data)?;
    let mut active = vec![];
    for (j, &(stat, _, _)) in spans.iter().enumerate() {
        if *weights.get(&stat).ok_or("Missing slope")? != 0. || ratings.contains(&stat) {
            active.push(j)
        }
    }
    let mut corners = vec![];
    let mut curves = vec![];
    if !active.is_empty() {
        corners.extend(0..spans.len().min(3));
        for stat in ratings {
            if let Some(i) = spans.iter().position(|v| v.0 == stat) {
                curves.push(i)
            }
        }
        for j in active {
            if !curves.contains(&j) {
                curves.push(j)
            }
        }
        curves.truncate(cap);
    }
    encode(&(corners, curves))
}

impl Curve {
    /// None protects a possible threshold crossing for simulation.
    pub fn uncertainty(&self, x: f64, rating: bool) -> Option<f64> {
        if x == 0. {
            return Some(0.);
        }
        let risky = self.segments.iter().enumerate().any(|(i, &kind)| {
            self.knots[i + 1].0 >= x.min(0.) && self.knots[i].0 <= x.max(0.) && kind != Rising
        });
        if risky && (rating || self.segments.contains(&Falling) || !self.boundaries().is_empty()) {
            return None;
        }
        let i = self
            .knots
            .windows(2)
            .position(|p| x >= p[0].0 && x <= p[1].0)?;
        let t = (x - self.knots[i].0) / (self.knots[i + 1].0 - self.knots[i].0);
        Some(3. * ((1. - t) * self.errors[i] + t * self.errors[i + 1]))
    }
}
