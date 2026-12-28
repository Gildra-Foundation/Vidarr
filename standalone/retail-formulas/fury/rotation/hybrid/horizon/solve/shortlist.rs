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

    /// Largest positive gap between another candidate's upper band and
    /// the first-ranked candidate's lower band in gain percentage points.
    /// Use after confirmation to decide whether another round is worth it.
    /// This describes sampling uncertainty among these rows only. It is
    /// neither a simultaneous confidence bound nor a coverage guarantee.
    pub fn potential_loss_pp(&self) -> f64 {
        let winner = self
            .rows
            .iter()
            .find(|r| r.rank == 1)
            .expect("nonempty ranking")
            .standing;
        let lower = winner.gain_pct - self.width * winner.standard_error_pp;
        self.rows
            .iter()
            .filter(|r| r.rank != 1)
            .map(|r| r.standing.gain_pct + self.width * r.standing.standard_error_pp - lower)
            .fold(0., f64::max)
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

#[cfg(test)]
mod tests {
    use super::super::super::tests::models;
    use super::*;

    #[test]
    fn loss_uses_other_rows_and_the_winners_lower_band() {
        let models = models(&[&[], &[], &[]]);
        let mut s = Horizon::screen(&models, 1_000_000, 991, 8, 1, 3, 2.).unwrap();
        assert_eq!(s.potential_loss_pp(), 0.);
        for (r, (rank, gain, se)) in
            s.rows
                .iter_mut()
                .zip([(3, 0., 0.), (1, 1., 0.125), (2, 0.5, 0.25)])
        {
            r.rank = rank;
            r.standing.gain_pct = gain;
            r.standing.standard_error_pp = se;
        }
        // Challenger upper = 1.0, winner lower = 0.75. Its own upper
        // cannot be a source of regret, even for the widest interval.
        assert_eq!(s.potential_loss_pp(), 0.25);
        s.rows[2].standing.standard_error_pp = 0.;
        assert_eq!(s.potential_loss_pp(), 0.);
        s.rows[1].standing.standard_error_pp = 0.5;
        assert_eq!(s.potential_loss_pp(), 0.5);
    }
}
