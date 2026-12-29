//! A shortlist borrows the prepared models. Rechecking keeps the same
//! candidate identities, duration and paired reference. It starts at the
//! first block after the screening range, without pooling samples.
use super::{super::Standing, markov, paired, Error, Failure, Forecast, Gain, Horizon, Stream};

// The canonical reducer emits every candidate exactly once per group
// when all counts match. A shared law can emit nonadjacent indices. Keep
// one group in original order, never the full sample matrix.
pub(super) struct Leader {
    damage: Vec<f64>,
    edges: Vec<(usize, usize)>,
    pairs: Vec<paired::Pairs>,
    used: usize,
    pub(super) differences: paired::Differences,
}

/// Every list needs complete observations for each of its own groups.
pub(super) fn routes(lists: &[Leader], counts: &[usize]) -> Result<Vec<(usize, usize)>, Failure> {
    if lists.is_empty() {
        return Ok(Vec::new());
    }
    let mut routes = Vec::with_capacity(counts.len());
    for (index, list) in lists.iter().enumerate() {
        let start = routes.len();
        let size = list.damage.len();
        if size == 0
            || size > counts.len() - start
            || counts[start..start + size]
                .iter()
                .any(|&n| n != counts[start])
        {
            return Err(Error::Stats.into());
        }
        routes.extend((0..size).map(|local| (index, local)));
    }
    if routes.len() != counts.len() {
        return Err(Error::Stats.into());
    }
    Ok(routes)
}

impl Leader {
    pub(super) fn new(slot: usize, n: usize) -> Self {
        Self::for_edges(n, (0..n).map(|i| (slot, i)).collect())
    }

    /// The caller validates both endpoints before submitting work. Each
    /// direction has its own denominator and covariance accumulator.
    pub(super) fn for_edges(n: usize, edges: Vec<(usize, usize)>) -> Self {
        Self {
            damage: vec![0.; n],
            pairs: edges.iter().map(|_| paired::Pairs::default()).collect(),
            edges,
            used: 0,
            differences: paired::Differences::default(),
        }
    }

    pub(super) fn observe(&mut self, index: usize, damage: f64, time: f64) {
        self.damage[index] = damage;
        self.used += 1;
        if self.used == self.damage.len() {
            for (p, &(base, compared)) in self.pairs.iter_mut().zip(&self.edges) {
                p.add((self.damage[base], time), (self.damage[compared], time));
            }
            self.differences.observe(&self.damage);
            self.used = 0;
        }
    }

    pub(super) fn finish(self) -> Result<Vec<Gain>, Failure> {
        if self.used != 0 {
            return Err(Error::Stats.into());
        }
        self.pairs
            .into_iter()
            .map(|p| {
                p.finish()
                    .ok_or_else(|| Failure::Chain(markov::Error::NonFiniteRate))
            })
            .collect()
    }
}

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
    leader: Option<&mut Leader>,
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
        leader.map_or(&mut [], std::slice::from_mut),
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
            None,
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
    /// Keep a minimum number of point leaders in addition to *every*
    /// uncertainty contender. Apply before freezing the ranking. Starting
    /// with screen(top=1) and retain_top(5) protects plausible winners
    /// without requiring exact membership at a noisy fifth-place boundary.
    /// The equipped baseline is still confirmed outside this minimum.
    pub fn retain_top(mut self, count: usize) -> Self {
        for row in &mut self.rows {
            row.standing.contender |= row.rank <= count;
        }
        self
    }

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
        Ok(self.recheck(groups, workers, false)?.0)
    }

    /// During an independent confirmation, also measure each gain against
    /// the *previously frozen* winner on these same draws. Returned gains
    /// follow ranking() order and use the previous winner's DPS as denominator.
    /// No extra samples. Keep the equipped-relative ranking and its wider
    /// contender flags unchanged for callers requiring the old criterion.
    pub fn confirm_against_leader(
        self,
        groups: usize,
        workers: usize,
    ) -> Result<(Self, Vec<Gain>), Failure> {
        self.recheck(groups, workers, true)
    }

    fn recheck(
        self,
        groups: usize,
        workers: usize,
        paired_leader: bool,
    ) -> Result<(Self, Vec<Gain>), Failure> {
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
        let mut leader = if paired_leader {
            let winner = self
                .rows
                .iter()
                .find(|r| r.rank == 1)
                .ok_or(Error::Stats)?
                .standing
                .index;
            let slot = indices.binary_search(&winner).map_err(|_| Error::Stats)?;
            Some(Leader::new(slot, indices.len()))
        } else {
            None
        };
        let rows = rank(
            self.models,
            &indices,
            self.duration_us,
            seed,
            groups,
            workers,
            1,
            self.width,
            leader.as_mut(),
        )?;
        let gains = leader.map(Leader::finish).transpose()?.unwrap_or_default();
        Ok((
            Self {
                rows,
                reserved,
                ..self
            },
            gains,
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::tests::models;
    use super::*;

    #[test]
    fn prefixes_require_dense_equal_length_observations_per_list() {
        let sets = [Leader::new(0, 2), Leader::new(0, 3)];
        assert_eq!(
            routes(&sets, &[11, 11, 7, 7, 7]).unwrap(),
            vec![(0, 0), (0, 1), (1, 0), (1, 1), (1, 2)]
        );
        for invalid in [
            &[11, 7, 7, 7, 7][..],
            &[11, 11, 7, 7, 1],
            &[11, 11, 7],
            &[11, 11, 7, 7, 7, 7],
        ] {
            assert!(routes(&sets, invalid).is_err());
        }
        assert!(routes(&[Leader::new(0, 0)], &[]).is_err());
        assert!(routes(&[], &[11, 7, 7]).unwrap().is_empty());
    }

    #[test]
    fn paired_leader_uses_the_second_stream_after_index_filtering() {
        let models = models(&[&[], &[], &[136069], &[], &[136069]]);
        let pilot = || {
            let mut s = Horizon::screen(&models, 4_000_000, 991, 16, 2, 1, 2.).unwrap();
            for r in &mut s.rows {
                r.standing.contender = matches!(r.standing.index, 2 | 3 | 4);
                r.rank = [5, 4, 2, 3, 1][r.standing.index];
            }
            s
        };
        let (confirmed, leader) = pilot().confirm_against_leader(128, 3).unwrap();
        assert_eq!(
            confirmed.ranking(),
            pilot().confirm(128, 1).unwrap().ranking()
        );
        assert_eq!(leader.len(), 4);
        let seed = confirmed.ranking()[0].seed;
        // Two pairs of shared laws with nonadjacent slots. Recompute the
        // comparison with the frozen leader literally in slot zero.
        let indices = [4, 0, 2, 3, 4];
        let direct = Horizon::reduce(
            indices.iter().map(|&i| &models[i]),
            4_000_000,
            seed,
            &[128; 5],
            1,
            &mut [],
        )
        .unwrap();
        // Reordering a shared law reverses the Lightning multiplier.
        // Multiplication by its reciprocal can change the last bits.
        assert_eq!(leader.len(), direct.gains.len());
        for (x, y) in leader.iter().zip(&direct.gains) {
            assert!((x.percent - y.percent).abs() < 1e-11);
            assert!((x.standard_error_pp - y.standard_error_pp).abs() < 1e-11);
            assert!((x.unpaired_error_pp - y.unpaired_error_pp).abs() < 1e-11);
        }
        let (_, serial) = pilot().confirm_against_leader(128, 1).unwrap();
        assert_eq!(leader, serial);
        assert!(leader[0].percent < 0.);
        assert_eq!(leader[3].percent, 0.);
        assert!(leader[3].standard_error_pp < 1e-12);
    }

    #[test]
    fn retaining_leaders_never_drops_a_wide_outsider_or_the_baseline() {
        let models = models(&[&[], &[], &[], &[], &[]]);
        let mut s = Horizon::screen(&models, 1_000_000, 991, 8, 1, 1, 2.).unwrap();
        // Non-monotone input indices. Index 4 may overtake the leader,
        // index 2 is close only to the selection boundary.
        for (r, (rank, keep)) in
            s.rows
                .iter_mut()
                .zip([(5, false), (2, false), (3, false), (1, true), (4, true)])
        {
            r.rank = rank;
            r.standing.contender = keep;
        }
        let screen = s.retain_top(2).retain_top(1);
        assert_eq!(
            screen
                .ranking()
                .iter()
                .map(|r| r.standing.contender)
                .collect::<Vec<_>>(),
            [false, true, false, true, true]
        );
        let confirmed = screen.confirm(16, 2).unwrap();
        assert_eq!(
            confirmed
                .ranking()
                .iter()
                .map(|r| r.standing.index)
                .collect::<Vec<_>>(),
            [0, 1, 3, 4]
        );
    }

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
