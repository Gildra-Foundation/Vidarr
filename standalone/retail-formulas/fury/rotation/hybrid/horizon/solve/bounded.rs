//! Compare large lists without retaining the prepared rotation for each row.
//! Each batch uses the same baseline, seed and group indices, so a change
//! in the memory limit does not change the paired estimator.
use super::{
    paired::{Differences, Errors},
    shortlist::Leader,
    Error, Failure, Gain, Horizon,
};
use std::collections::BTreeSet;
type Contrasts = (Vec<Score>, Vec<Gain>, Errors);
use crate::fury::{
    priority::Branch,
    rotation::hybrid::{Candidate, SlayerTiming},
};

#[derive(Clone, Copy)]
pub struct Comparison {
    pub branch: Branch,
    pub timing: SlayerTiming,
    pub duration_us: u64,
    pub seed: u64,
    pub groups: usize,
    pub workers: usize,
    /// Maximum number of alternatives resident alongside the baseline.
    pub batch_size: usize,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub struct Score {
    pub dps: f64,
    pub standard_error: f64,
    pub gain: Gain,
}

impl Comparison {
    fn prepare(&self, inputs: &[Candidate<'_>]) -> Result<Vec<Horizon>, Failure> {
        let mut models = match self.branch {
            Branch::Thane => Horizon::prepare_thane_variable_charge(inputs, self.workers)?,
            Branch::Slayer => Horizon::prepare_slayer_variable_charge(inputs, self.workers)?,
        };
        for m in &mut models {
            m.set_variable_timing(self.timing)?;
        }
        Ok(models)
    }

    /// The equipped actor is input zero. Results retain all original positions.
    /// No sorting or elimination is performed inside a batch.
    pub fn compare(&self, inputs: &[Candidate<'_>]) -> Result<Vec<Score>, Failure> {
        self.batches(inputs, None)
    }

    /// The second reference must be chosen before the first draw. Retain
    /// just one group of damages and reduce both sets of gains together.
    pub(in crate::fury::rotation::hybrid) fn compare_to_pick(
        &self,
        inputs: &[Candidate<'_>],
        slot: usize,
    ) -> Result<Contrasts, Failure> {
        if slot >= inputs.len() || inputs.len() - 1 > self.batch_size {
            return Err(Error::Stats.into());
        }
        let ids = (0..inputs.len()).collect::<Vec<_>>();
        let mut contrasts = BTreeSet::new();
        Differences::plan(&ids, &mut contrasts);
        self.compare_edges(
            inputs,
            (0..inputs.len()).map(|i| (slot, i)).collect(),
            contrasts,
        )
    }

    /// All paired observations must come from the same group of the same
    /// reduction. Never split the union into independent baseline batches.
    pub(in crate::fury::rotation::hybrid) fn compare_edges(
        &self,
        inputs: &[Candidate<'_>],
        edges: Vec<(usize, usize)>,
        contrasts: BTreeSet<(usize, usize)>,
    ) -> Result<Contrasts, Failure> {
        let n = inputs.len();
        if n == 0 || n - 1 > self.batch_size || edges.iter().any(|&(a, b)| a >= n || b >= n) {
            return Err(Error::Stats.into());
        }
        let mut pairs = Leader::for_edges(n, edges);
        pairs.differences = Differences::new(n, contrasts).ok_or(Error::Stats)?;
        let scores = self.batches(inputs, Some(&mut pairs))?;
        let errors = std::mem::take(&mut pairs.differences)
            .finish(self.groups, self.duration_us as f64 / 1e6)
            .ok_or(Error::Stats)?;
        Ok((scores, pairs.finish()?, errors))
    }

    fn batches(
        &self,
        inputs: &[Candidate<'_>],
        mut pairs: Option<&mut Leader>,
    ) -> Result<Vec<Score>, Failure> {
        if inputs.is_empty()
            || self.batch_size == 0
            || self.workers == 0
            || self.groups < 2
            || self.groups > u32::MAX as usize
            || self.duration_us == 0
        {
            return Err(Error::Stats.into());
        }
        let base = self.prepare(&inputs[..1])?;
        let mut scores = Vec::with_capacity(inputs.len());
        let mut start: usize = 1;
        loop {
            let end = inputs.len().min(start.saturating_add(self.batch_size));
            let others = if start < end {
                self.prepare(&inputs[start..end])?
            } else {
                Vec::new()
            };
            let models = base.iter().chain(&others).collect::<Vec<_>>();
            let counts = vec![self.groups; models.len()];
            let result = Horizon::reduce(
                models.into_iter(),
                self.duration_us,
                self.seed,
                &counts,
                self.workers,
                pairs.take(),
            )?;
            let baseline = Score {
                dps: result.estimates[0].dps,
                standard_error: result.estimates[0].standard_error,
                gain: Gain {
                    percent: 0.,
                    standard_error_pp: 0.,
                    unpaired_error_pp: 0.,
                },
            };
            if scores.is_empty() {
                scores.push(baseline);
            } else if scores[0] != baseline {
                return Err(Error::Stats.into());
            }
            scores.extend(
                result.estimates[1..]
                    .iter()
                    .zip(result.gains)
                    .map(|(f, gain)| Score {
                        dps: f.dps,
                        standard_error: f.standard_error,
                        gain,
                    }),
            );
            if end == inputs.len() {
                return Ok(scores);
            }
            start = end;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        armor::Armor,
        fury::{equipped::ItemStats, rotation::Grid, Fury},
        stock::Weapon,
    };

    #[test]
    fn bounded_and_joint_comparisons_agree_with_repeated_and_ragged_inputs() {
        let weapon = Weapon {
            min: 300.,
            max: 420.,
            speed: 3.6,
            dps: 100.,
        };
        let items = [0., 100., 250., 100., 0., 120.].map(|x| {
            [ItemStats {
                ratings: [x, 300., 30., 50.],
                ..Default::default()
            }]
        });
        for (branch, hero) in [(Branch::Thane, 117400), (Branch::Slayer, 117411)] {
            let build = Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (hero, 1)]).unwrap();
            let inputs = items.each_ref().map(|items| Candidate {
                build: &build,
                race: "pandaren",
                items,
                full_plate: true,
                weapons: [&weapon; 2],
                target: Armor::RAID_90.into(),
                resolution: Grid::Exact.into(),
            });
            let mut cfg = Comparison {
                branch,
                timing: SlayerTiming::M70,
                duration_us: 30_000_000,
                seed: 56021,
                groups: 64,
                workers: 1,
                batch_size: 1,
            };
            let all = cfg.prepare(&inputs).unwrap();
            let (f, g) = Horizon::compare(&all, cfg.duration_us, cfg.seed, cfg.groups, 1).unwrap();
            for batch in [1, 3, 6] {
                cfg.batch_size = batch;
                cfg.workers = if batch == 1 { 1 } else { 3 };
                let scores = cfg.compare(&inputs).unwrap();
                assert_eq!(scores.len(), inputs.len());
                for (i, s) in scores.iter().enumerate() {
                    assert_eq!((s.dps, s.standard_error), (f[i].dps, f[i].standard_error));
                    if i > 0 {
                        assert_eq!(s.gain, g[i - 1]);
                    }
                }
                assert_eq!(scores[1], scores[3]);
                assert_eq!(cfg.compare(&inputs[..1]).unwrap(), &scores[..1]);
            }
            cfg.batch_size = 0;
            assert!(cfg.compare(&inputs).is_err());
        }
    }
}
