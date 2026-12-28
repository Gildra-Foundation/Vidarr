use super::{
    super::{paired, reuse, Gain, Stream},
    markov, Cursor, Error, Failure, Health, Horizon, Reward,
};
use std::{collections::BTreeMap, num::NonZeroUsize};

/// Expected counts over the window and total damage divided by time.
/// Exact mode has no sampling error. Discretization and model bias remain.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Forecast {
    pub dps: f64,
    pub standard_error: f64,
    pub lightning_dps: f64,
    pub odyn_dps: f64,
    pub wounds_dps: f64,
    pub bloodbath_dot_dps: f64,
    pub reck_seconds: f64,
    pub reck_casts: f64,
    pub execute_casts: f64,
    pub rampage_casts: f64,
    pub odyn_casts: f64,
    /// Earned during the final interval, already included in DPS.
    pub final_interval_damage: f64,
    pub decisions: f64,
    /// Number of conditional rows, including any shared with other recipients.
    pub work: u64,
}

impl Reward {
    fn add(&mut self, r: Self, p: f64) {
        self.damage += p * r.damage;
        self.lightning += p * r.lightning;
        self.odyn += p * r.odyn;
        self.wounds += p * r.wounds;
        self.bath += p * r.bath;
        self.reck_time += p * r.reck_time;
        self.casts += p * r.casts;
        self.executes += p * r.executes;
        self.rampages += p * r.rampages;
        self.odyn_casts += p * r.odyn_casts;
        self.final_damage += p * r.final_damage;
        self.final_lightning += p * r.final_lightning;
        self.decisions += p * r.decisions;
    }

    fn finish(self, seconds: f64, n: f64, se: f64, work: u64) -> Result<Forecast, Failure> {
        if ![
            self.damage,
            self.lightning,
            self.odyn,
            self.wounds,
            self.bath,
            self.reck_time,
            self.final_damage,
            se,
        ]
        .iter()
        .all(|v| v.is_finite() && *v >= 0.)
            || self.reck_time > seconds * n * (1. + 1e-10)
            || self.lightning + self.odyn + self.wounds + self.bath > self.damage * (1. + 1e-10)
            || self.final_damage > self.damage * (1. + 1e-10)
        {
            return Err(markov::Error::InvalidLaw.into());
        }
        let time = n * seconds;
        Ok(Forecast {
            dps: self.damage / time,
            standard_error: se / seconds,
            lightning_dps: self.lightning / time,
            odyn_dps: self.odyn / time,
            wounds_dps: self.wounds / time,
            bloodbath_dot_dps: self.bath / time,
            reck_seconds: self.reck_time / n,
            reck_casts: self.casts / n,
            execute_casts: self.executes / n,
            rampage_casts: self.rampages / n,
            odyn_casts: self.odyn_casts / n,
            final_interval_damage: self.final_damage / n,
            decisions: self.decisions / n,
            work,
        })
    }
}

impl Cursor {
    fn key(&self) -> impl Ord + use<> {
        // Time first makes each extracted row final: every predecessor
        // advances by a strictly positive holding interval.
        (
            self.elapsed,
            self.reck,
            self.cooldown,
            self.mark,
            self.pending.key(),
            self.s,
        )
    }
}

struct Law<'a> {
    model: &'a Horizon,
    outputs: Vec<(usize, f64)>,
}

impl Horizon {
    /// Solve the forward Kolmogorov recurrence for the given discrete
    /// model. Never discard small branches or return partial estimates.
    pub fn exact(&self, duration_us: u64, limit: usize) -> Result<Forecast, Failure> {
        let clock = self.clock(duration_us)?;
        let mut frontier = BTreeMap::new();
        for (rage, p) in self.swings {
            if p == 0. {
                continue;
            }
            let start = self.initial(rage);
            frontier.entry(start.key()).or_insert((start, 0.)).1 += p;
        }
        let mut totals = Reward {
            damage: self.opening,
            ..Reward::default()
        };
        let mut work = 0;
        let mut mass = 0.;
        let mut edges = Vec::new();
        while let Some((_, (mut cursor, p))) = frontier.pop_first() {
            if work >= limit {
                return Err(markov::Error::TooManyStates.into());
            }
            work += 1;
            let (reward, terminal) = self.row(&mut cursor, clock, None, &mut edges)?;
            totals.add(reward, p);
            if terminal {
                mass += p;
            } else {
                for edge in &edges {
                    if edge.probability == 0. {
                        continue;
                    }
                    cursor.s = edge.next;
                    frontier.entry(cursor.key()).or_insert((cursor, 0.)).1 += p * edge.probability;
                    if frontier.len() > limit - work {
                        return Err(markov::Error::TooManyStates.into());
                    }
                }
            }
        }
        if (mass - 1.).abs() > 1e-9 {
            return Err(markov::Error::InvalidLaw.into());
        }
        totals.finish(duration_us as f64 / 1e6, 1., 0., work as u64)
    }

    fn sample(&self, clock: Health, seed: u64, group: usize) -> Result<Reward, Failure> {
        let mut rng = Stream::new(seed, group);
        // Initial white damage is integrated. Only rage changes the policy.
        let mut u = rng.uniform();
        let mut rage = self.swings[3].0;
        for (gain, p) in self.swings {
            if u < p {
                rage = gain;
                break;
            }
            u -= p;
        }
        let mut cursor = self.initial(rage);
        let mut totals = Reward {
            damage: self.opening,
            ..Reward::default()
        };
        let mut unused = Vec::new();
        loop {
            let (row, done) = self.row(&mut cursor, clock, Some(rng.uniform()), &mut unused)?;
            totals.add(row, 1.);
            if done {
                return Ok(totals);
            }
        }
    }

    fn share(&self, other: &Self) -> Option<f64> {
        if self.map != other.map {
            return None;
        }
        let mut ratio: Option<f64> = None;
        for (a, b) in self.phases.iter().zip(&other.phases) {
            if a.key != b.key {
                return None;
            }
            let q = reuse::multiplier(a, b)?;
            if ratio.is_some_and(|r| (r - q).abs() > 1e-12 * r) {
                return None;
            }
            ratio = Some(q);
        }
        ratio
    }

    /// Paired contrasts against candidate zero. Share computations only if
    /// every health table proves the very same Lightning-only multiplier.
    pub fn compare(
        models: &[Self],
        duration_us: u64,
        seed: u64,
        groups: usize,
        workers: usize,
    ) -> Result<(Vec<Forecast>, Vec<Gain>), Failure> {
        let workers = NonZeroUsize::new(workers).ok_or(Error::Stats)?;
        if models.is_empty() || groups < 2 || groups > u32::MAX as usize {
            return Err(Error::Stats.into());
        }
        let mut laws: Vec<Law<'_>> = Vec::new();
        let mut by_key = BTreeMap::new();
        for (i, model) in models.iter().enumerate() {
            model.clock(duration_us)?;
            let &mut j = by_key.entry(&model.phases[0].key).or_insert(laws.len());
            if let Some(law) = laws.get_mut(j) {
                if let Some(q) = law.model.share(model) {
                    law.outputs.push((i, q));
                    continue;
                }
            }
            laws.push(Law {
                model,
                outputs: vec![(i, 1.)],
            });
        }
        let clock = Health::new(duration_us)?;
        let time = duration_us as f64 / 1e6;
        let mut rows = vec![Reward::default(); models.len()];
        let mut variance = vec![0.; models.len()];
        let mut pairs: Vec<_> = (1..models.len())
            .map(|_| paired::Pairs::default())
            .collect();
        let mut base = 0.;
        markov::parallel::ordered(
            groups.checked_mul(laws.len()).ok_or(Error::Overflow)?,
            workers,
            |i| {
                laws[i % laws.len()]
                    .model
                    .sample(clock, seed, i / laws.len())
            },
            |i, r| {
                let n = (i / laws.len()) as f64;
                for &(index, q) in &laws[i % laws.len()].outputs {
                    let mut sample = r;
                    sample.damage += sample.lightning * (q - 1.);
                    sample.lightning *= q;
                    sample.final_damage += sample.final_lightning * (q - 1.);
                    if index == 0 {
                        base = sample.damage;
                    } else {
                        pairs[index - 1].add((base, time), (sample.damage, time));
                    }
                    if n > 0. {
                        let diff = sample.damage - rows[index].damage / n;
                        variance[index] += (n / (n + 1.)) * diff * diff;
                    }
                    rows[index].add(sample, 1.);
                }
            },
        )?;
        let n = groups as f64;
        let answers = rows
            .into_iter()
            .zip(variance)
            .map(|(r, v)| r.finish(time, n, (v / (n * (n - 1.))).sqrt(), r.decisions as u64))
            .collect::<Result<_, _>>()?;
        let gains = pairs
            .into_iter()
            .map(|p| p.finish().ok_or(markov::Error::NonFiniteRate))
            .collect::<Result<_, _>>()?;
        Ok((answers, gains))
    }
}
