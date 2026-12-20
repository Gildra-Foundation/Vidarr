//! Paired finite-difference probes of the actual fight profile. Keep the
//! unrounded samples until after combining both seeds, including on weapons.
use crate::exchange::{encode, parse, Check};
use crate::fights::{mean, moments};
use serde::{Deserialize, Serialize};

pub fn paired(baseline: &[f64], trial: &[f64], step: f64) -> Check<Vec<f64>> {
    if baseline.len() != trial.len() || step == 0. {
        return Err("Incomplete paired probe");
    }
    Ok(baseline
        .iter()
        .zip(trial)
        .map(|(a, b)| (b - a) / step)
        .collect())
}
pub fn estimate(values: &[f64]) -> Check<(f64, f64)> {
    let (avg, sigma) = moments(values, true).map_err(|_| "Invalid calibration sample")?;
    Ok((avg, sigma / (values.len() as f64).sqrt()))
}

#[derive(Deserialize)]
struct Design {
    fields: Vec<(String, usize)>,
    steps: Vec<u32>,
    seeds: Vec<u64>,
    n: usize,
    weapon: bool,
}

#[derive(Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Range {
    seed: u64,
    dps_per_unit: f64,
    standard_error: f64,
}

#[derive(Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Measurement {
    stat: String,
    step: u32,
    dps_per_unit: f64,
    paired_fights: usize,
    standard_error: f64,
    ranges: Vec<Range>,
}

impl Design {
    fn measurements(&self, data: &[u8]) -> Check<Vec<Measurement>> {
        let width = self.fields.len() * self.steps.len() + 1;
        if !(2..=1 << 20).contains(&self.n)
            || self.seeds.is_empty()
            || self.seeds.len() > 128
            || data.len() != width * self.n * 8 * self.seeds.len()
        {
            return Err("Incomplete slope measurement");
        }
        let scores: Vec<_> = data
            .chunks_exact(8)
            .map(|b| f64::from_ne_bytes(b.try_into().unwrap()))
            .collect();
        let mut rows = Vec::new();
        for (name, _) in &self.fields {
            for &step in &self.steps {
                let mut values = Vec::with_capacity(self.n * self.seeds.len());
                let mut ranges = Vec::new();
                let offset = (1 + rows.len()) * self.n;
                for (&seed, row) in self.seeds.iter().zip(scores.chunks_exact(width * self.n)) {
                    let probe = paired(&row[..self.n], &row[offset..offset + self.n], step as f64)?;
                    let (dps_per_unit, standard_error) = estimate(&probe)?;
                    ranges.push(Range {
                        seed,
                        dps_per_unit,
                        standard_error,
                    });
                    values.extend(probe);
                }
                let (dps_per_unit, standard_error) = estimate(&values)?;
                rows.push(Measurement {
                    stat: name.clone(),
                    step,
                    dps_per_unit,
                    standard_error,
                    paired_fights: values.len(),
                    ranges,
                });
            }
        }
        Ok(rows)
    }

    fn combine(&self, rows: &[Measurement]) -> Check<Vec<(usize, f64, f64)>> {
        let mut result = Vec::with_capacity(self.fields.len());
        for (stat, id) in &self.fields {
            let mut slopes = vec![];
            let mut errors = vec![];
            for row in rows.iter().filter(|r| &r.stat == stat) {
                slopes.push(row.dps_per_unit);
                errors.push(row.standard_error);
            }
            if slopes.len() != self.steps.len() {
                return Err("Incomplete cached calibration");
            }
            let weight = if self.weapon {
                mean(&slopes).map_err(|_| "Missing weapon calibration")?
            } else {
                slopes
                    .iter()
                    .fold(0., |sum, x| sum + x / self.steps.len() as f64)
            };
            let error = mean(&errors).map_err(|_| "Missing slope errors")?;
            result.push((*id, weight, error));
        }
        Ok(result)
    }
}

pub fn slopes(config: &[u8], data: &[u8]) -> Check<Vec<u8>> {
    let design: Design = parse(config)?;
    if design.fields.len() > 128 || design.steps.is_empty() || design.steps.len() > 64 {
        return Err("Invalid weight contract");
    }
    if design.n == 0 {
        let rows: Vec<Measurement> = parse(data)?;
        return encode(&design.combine(&rows)?);
    }
    let rows = design.measurements(data)?;
    encode(&(design.combine(&rows)?, rows))
}
