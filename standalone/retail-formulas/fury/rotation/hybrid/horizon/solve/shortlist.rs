//! A shortlist borrows the prepared models. Rechecking keeps the same
//! candidate identities, duration and paired reference. It starts at the
//! first block after the screening range, without pooling samples.
use super::{super::Standing, Error, Failure, Forecast, Horizon, Stream};

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Ranked {
    /// Index in the original input, even after filtering.
    pub standing: Standing,
    pub rank: usize,
    pub forecast: Forecast,
    pub seed: u64,
    pub groups: usize,
}

pub struct Screen<'a> {
    models: &'a [Horizon],
    duration_us: u64,
    width: f64,
    rows: Vec<Ranked>,
    origin: u64,
    reserved: usize,
}

fn rank(
    models: &[Horizon],
    indices: &[usize],
    duration_us: u64,
    seed: u64,
    groups: usize,
    workers: usize,
    top: usize,
    width: f64,
) -> Result<Vec<Ranked>, Failure> {
    if top == 0 || !width.is_finite() || width < 0. {
        return Err(Error::Stats.into());
    }
    let results = Horizon::reduce(
        indices.iter().map(|&i| &models[i]),
        duration_us,
        seed,
        &vec![groups; indices.len()],
        workers,
    )?;
    let order = Horizon::standings(results.estimates[0].dps, &results.gains, top, width)?;
    let mut rows: Vec<_> = order
        .into_iter()
        .enumerate()
        .map(|(i, mut standing)| {
            let forecast = results.estimates[standing.index];
            standing.index = indices[standing.index];
            Ranked {
                standing,
                rank: i + 1,
                forecast,
                seed,
                groups,
            }
        })
        .collect();
    rows.sort_unstable_by_key(|r| r.standing.index);
    Ok(rows)
}

impl Horizon {
    pub fn screen(
        models: &[Self],
        duration_us: u64,
        seed: u64,
        groups: usize,
        workers: usize,
        top: usize,
        width: f64,
    ) -> Result<Screen<'_>, Failure> {
        let indices = (0..models.len()).collect::<Vec<_>>();
        let rows = rank(
            models,
            &indices,
            duration_us,
            seed,
            groups,
            workers,
            top,
            width,
        )?;
        Ok(Screen {
            models,
            duration_us,
            width,
            rows,
            origin: seed,
            reserved: groups,
        })
    }
}

impl Screen<'_> {
    /// Freeze these rows before collecting any verification results.
    pub fn ranking(&self) -> &[Ranked] {
        &self.rows
    }

    /// The equipped baseline is mandatory even outside the shortlist.
    /// On output, contender flags all plausible winners at the same width.
    pub fn verify(self, groups: usize, workers: usize) -> Result<Vec<Ranked>, Failure> {
        Ok(self.confirm(groups, workers)?.rows)
    }

    /// Keep a frozen ranking with its original indices so a caller can
    /// request one more independent comparison if the leaders overlap.
    /// Always reserve from the initial seed, including all earlier rounds.
    pub fn confirm(self, groups: usize, workers: usize) -> Result<Self, Failure> {
        let base = &self.rows[0];
        if groups <= base.groups {
            return Err(Error::Stats.into());
        }
        let seed =
            Stream::following_seed(self.origin, self.reserved, groups).ok_or(Error::Stats)?;
        let reserved = self.reserved.checked_add(groups).ok_or(Error::Overflow)?;
        let indices: Vec<_> = self
            .rows
            .iter()
            .filter(|r| r.standing.index == 0 || r.standing.contender)
            .map(|r| r.standing.index)
            .collect();
        let rows = rank(
            self.models,
            &indices,
            self.duration_us,
            seed,
            groups,
            workers,
            1,
            self.width,
        )?;
        Ok(Self {
            rows,
            reserved,
            ..self
        })
    }
}
