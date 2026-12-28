//! Feedback through successor probabilities. The always-active product
//! supplies the support, the full-duration rewards and a starting guess.
//! Its marginal invariant measure is *not* the coupled invariant measure.
use super::{correction, Balance, Error, Grants, Grid, Outcome, Rates};
use crate::markov::{rates::Rewards, TOL};

impl<S: Eq + Copy, M, const N: usize> Balance<S, M, N> {
    /// Two kernels: one manual refresh and a repeated active law. Grants
    /// on inactive outcomes must be labelled by exclusive 0/1 indicators
    /// for single and double grants. An expiry inside a row may change
    /// rewards but not its transition law.
    pub(crate) fn coupled_aura<E: From<Error>>(
        &self,
        unit: u64,
        manual: u64,
        trigger: u64,
        grants: impl Fn(&[f64; N]) -> [f64; 2],
        mut inactive: impl FnMut(S) -> Result<Vec<Outcome<S, N>>, E>,
        mut partial: impl FnMut(S, u64) -> Result<Vec<Outcome<S, N>>, E>,
    ) -> Result<(Rates<N>, f64), E> {
        let p = &self.product;
        if !p.schedule.is_empty()
            || !p.tail_rows.is_empty()
            || p.factors.len() != 2
            || p.factors[0].degrees != (0..1)
            || p.factors[1].degrees.start != 1
        {
            return Err(Error::InvalidLaw.into());
        }
        let ordinary = &p.factors[1];
        let mut weights = vec![[0.; 3]; ordinary.edges.len()];
        let mut earliest = [u64::MAX; 2];
        let mut store = Rewards::default();
        let mut down = vec![0; ordinary.rows.len()];
        for (i, row) in ordinary.rows.iter().enumerate() {
            if row.delay == 0 {
                continue;
            }
            if row.owner != 1 {
                return Err(Error::InvalidLaw.into());
            }
            let edges = p.edges(row);
            let seconds = p.rewards[row.mean as usize].0;
            let block = &mut weights[row.start as usize..row.end as usize];
            let outcomes = inactive(self.states[i])?;
            for e in &outcomes {
                if e.probability == 0. {
                    continue;
                }
                let n = match grants(&e.rewards) {
                    [0., 0.] => 0,
                    [1., 0.] => 1,
                    [0., 1.] => 2,
                    _ => return Err(Error::InvalidLaw.into()),
                };
                if (e.seconds - seconds).abs() > TOL {
                    return Err(Error::InvalidLaw.into());
                }
                let index = edges
                    .iter()
                    .position(|&(j, _)| self.states[j as usize] == e.next)
                    .ok_or(Error::InvalidLaw)?;
                block[index][n] += e.probability;
                if n > 0 {
                    earliest[n - 1] = earliest[n - 1].min(u64::from(row.delay));
                }
            }
            down[i] = store.row::<_, E>(outcomes, |_, _| Ok(()))?;
            // Every physical path has a positive realization without
            // grants. One renewal then clears even a double carry. Since
            // the base product has one closed class, so does this product.
            if block.iter().any(|a| a[0] <= 0.) {
                return Err(Error::InvalidLaw.into());
            }
        }
        let grid = Grid::new(unit, manual, trigger, p.support.len(), p.delays, earliest)?;
        let (start, visits, residual) = self.joint(&grid, Grants::Coupled(&weights))?;
        let width = start.keys.len();
        let mut duration = 0.;
        let mut rewards = [0.; N];
        let mut delta = [0.; N];
        let mut accumulate = |w: f64, (seconds, values): &(f64, [f64; N])| {
            duration += w * seconds;
            for (t, r) in rewards.iter_mut().zip(values) {
                *t += w * r;
            }
        };
        for (i, column) in p.support[0].indices().zip(start.mass.chunks_exact(width)) {
            let row = &p.factors[0].rows[i];
            accumulate(column.iter().sum(), &p.rewards[row.mean as usize]);
        }
        for (key, bucket) in visits.keys {
            for (i, &w) in visits.counts[bucket].iter().enumerate() {
                if w == 0. {
                    continue;
                }
                let row = &ordinary.rows[i];
                if key == 0 {
                    accumulate(w, &store.values[down[i] as usize]);
                } else {
                    accumulate(w, &p.rewards[row.mean as usize]);
                    if key != u64::MAX {
                        let outcomes = partial(self.states[i], key)?;
                        correction(p, &self.states, row, outcomes, &mut delta, w)?;
                    }
                }
            }
        }
        if !duration.is_finite() || duration <= 0. {
            return Err(Error::NonUniqueOrIllConditioned.into());
        }
        let per_second = std::array::from_fn(|i| (rewards[i] + delta[i]) / duration);
        if per_second.iter().any(|r| !r.is_finite()) {
            return Err(Error::NonFiniteRate.into());
        }
        Ok((
            Rates {
                per_second,
                residual,
                ..self.rates
            },
            duration,
        ))
    }
}
