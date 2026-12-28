//! Joint probabilities of a renewable aura and a base chain.
//! The base row fixes the duration and possible successors. When the aura is
//! down, the joint law can change the probability of each successor and
//! add zero, one or two durations. At the renewal cut the manual grant
//! adds to any surviving duration. This is
//! a block product of the same sparse matrices, with one column per
//! distinct remainder. No edges are copied for the extra coordinate.
mod coupled;
use super::{support::Ranks, Balance, Error, Outcome, Product, Rates, Row, MAX_LINKS};
use crate::markov::TOL;
use std::collections::BTreeMap;

struct Grid {
    unit: u64,
    manual: u64,
    trigger: u64,
    earliest: [u64; 2],
    residuals: Vec<u64>,
}

impl Grid {
    fn new(
        unit: u64,
        manual: u64,
        trigger: u64,
        count: usize,
        delays: usize,
        earliest: [u64; 2],
    ) -> Result<Self, Error> {
        let span = (count as u64).checked_mul(unit).ok_or(Error::InvalidLaw)?;
        let max = (delays as u64).checked_mul(unit).ok_or(Error::InvalidLaw)?;
        let double = trigger.checked_mul(2).ok_or(Error::InvalidLaw)?;
        if unit == 0
            || manual < max
            || trigger < max
            || manual.checked_add(double).is_none_or(|t| t > span)
        {
            return Err(Error::InvalidLaw);
        }
        let mut grid = Self {
            unit,
            manual,
            trigger,
            earliest,
            residuals: Vec::new(),
        };
        grid.residuals = grid.after_expiry(double);
        Ok(grid)
    }

    // A grant can first arrive on a row starting after manual expiry.
    // Its age includes that entire row, even across a cut. Thus an
    // action requiring three units cannot leave a one-unit-old grant
    // in the system. Keep *all* ages within these structural bounds.
    fn after_expiry(&self, elapsed: u64) -> Vec<u64> {
        let mut keys = vec![0];
        for (min, duration) in self
            .earliest
            .into_iter()
            .zip([self.trigger, 2 * self.trigger])
        {
            let last = elapsed.min(duration - 1) / self.unit;
            for j in min..=last {
                keys.push(duration - self.unit * j);
            }
        }
        keys.sort_unstable();
        keys.dedup();
        keys
    }

    fn keys(&self, degree: usize) -> Vec<u64> {
        let time = degree as u64 * self.unit;
        if degree == 0 || time >= self.manual + 2 * self.trigger {
            return self.residuals.clone();
        }
        let mut keys = if time >= self.manual {
            self.after_expiry(time - self.manual)
        } else {
            Vec::new()
        };
        keys.extend(
            self.residuals
                .iter()
                .filter_map(|&r| (r + self.manual).checked_sub(time)),
        );
        keys.sort_unstable();
        keys.dedup();
        keys
    }
}

// Rows in each coefficient have the same small set of possible remaining
// times. Keep the columns for one state adjacent for sparse matrix times
// dense block multiplication.
struct Block {
    keys: Vec<u64>,
    mass: Vec<f64>,
}

impl Block {
    fn new(keys: Vec<u64>, ranks: &Ranks<'_>, used: &mut usize) -> Result<Self, Error> {
        let len = keys
            .len()
            .checked_mul(ranks.len)
            .ok_or(Error::TooManyStates)?;
        *used = used
            .checked_add(len)
            .filter(|n| *n <= MAX_LINKS)
            .ok_or(Error::TooManyStates)?;
        Ok(Self {
            keys,
            mass: vec![0.; len],
        })
    }
}

// Deterministic coordinate change for one pair of coefficients. Down
// rows use the two additional grant columns with their own probabilities.
struct Shift {
    to: Vec<usize>,
    grants: [usize; 2],
    width: usize,
}

impl Shift {
    fn new(
        grid: &Grid,
        first: bool,
        delay: usize,
        from: &[u64],
        to: &[u64],
    ) -> Result<Self, Error> {
        let duration = delay as u64 * grid.unit;
        let index = |left: u64| {
            to.binary_search(&left.saturating_sub(duration))
                .map_err(|_| Error::InvalidLaw)
        };
        let prefix = if first { grid.manual } else { 0 };
        let destinations = from
            .iter()
            .map(|&r| index(r + prefix))
            .collect::<Result<_, _>>()?;
        let mut grants = [0; 2];
        if !first && from.first() == Some(&0) {
            for (i, dst) in grants.iter_mut().enumerate() {
                if delay as u64 >= grid.earliest[i] {
                    *dst = index((i as u64 + 1) * grid.trigger)?;
                }
            }
        }
        Ok(Self {
            to: destinations,
            grants,
            width: to.len(),
        })
    }
}

struct Visits {
    keys: BTreeMap<u64, usize>,
    counts: Vec<Vec<f64>>,
}

impl Visits {
    fn bucket(&mut self, key: u64, n: usize) -> Result<usize, Error> {
        if let Some(&j) = self.keys.get(&key) {
            return Ok(j);
        }
        let j = self.counts.len();
        if (j + 1) * n > MAX_LINKS {
            return Err(Error::TooManyStates);
        }
        self.keys.insert(key, j);
        self.counts.push(vec![0.; n]);
        Ok(j)
    }
}

#[derive(Clone, Copy)]
enum Grants<'a> {
    Independent(&'a [[f64; 2]]),
    // Indexed by ordinary kernel edge, not source. Already includes
    // the probability of taking that edge while the aura is down.
    Coupled(&'a [[f64; 3]]),
}

impl<const N: usize> Product<N> {
    fn transport(
        &self,
        grid: &Grid,
        ranks: &[Ranks<'_>],
        start: &Block,
        grants: Grants<'_>,
        mut visits: Option<&mut Visits>,
    ) -> Result<Block, Error> {
        let mut used = start.mass.len();
        let mut result = Block::new(start.keys.clone(), &ranks[0], &mut used)?;
        // Only the next self.delays polynomial coefficients are live.
        let mut blocks = std::collections::VecDeque::new();
        let n = ranks.len();
        let mut scratch = Vec::new();
        for degree in 0..n {
            let first = degree == 0;
            let block: Option<Block> = blocks.pop_front();
            let from = block.as_ref().unwrap_or(start);
            let k = &self.factors[usize::from(!first)];
            let width = from.keys.len();
            let down = !first && from.keys[0] == 0;
            let mut shifts = Vec::with_capacity(self.delays);
            let mut buckets = Vec::new();
            for delay in 1..=self.delays {
                let d = degree + delay;
                if d < n && blocks.len() < delay {
                    blocks.push_back(Block::new(grid.keys(d), &ranks[d], &mut used)?);
                }
                let dest = blocks.get(delay - 1).unwrap_or(&result);
                let shift = Shift::new(grid, first, delay, &from.keys, &dest.keys)?;
                if scratch.len() < shift.width {
                    scratch.resize(shift.width, 0.);
                }
                shifts.push(shift);
                if let Some(v) = visits.as_deref_mut().filter(|_| !first) {
                    let duration = grid.unit * delay as u64;
                    let keys = from
                        .keys
                        .iter()
                        .map(|&left| {
                            if left == 0 {
                                match grants {
                                    Grants::Independent(_) => Ok(usize::MAX),
                                    Grants::Coupled(_) => v.bucket(0, k.rows.len()),
                                }
                            } else {
                                v.bucket(
                                    if left >= duration { u64::MAX } else { left },
                                    k.rows.len(),
                                )
                            }
                        })
                        .collect::<Result<Vec<_>, Error>>()?;
                    buckets.push(keys);
                }
            }
            for (pos, i) in self.support[degree].indices().enumerate() {
                let row = &k.rows[i];
                let delay = row.delay as usize;
                let shift = &shifts[delay - 1];
                let mass = &from.mass[pos * width..(pos + 1) * width];
                let tmp = &mut scratch[..shift.width];
                tmp.fill(0.);
                // Shift the already active columns once. The down column
                // either shares the row law or contributes per edge.
                let skip = usize::from(down);
                for (&p, &j) in mass[skip..].iter().zip(&shift.to[skip..]) {
                    tmp[j] += p;
                }
                if let (true, Grants::Independent(weights)) = (down, grants) {
                    let [one, two] = weights[i];
                    tmp[0] += mass[0] * (1. - (one + two));
                    tmp[shift.grants[0]] += mass[0] * one;
                    tmp[shift.grants[1]] += mass[0] * two;
                }
                if let Some(v) = visits.as_deref_mut().filter(|_| !first) {
                    for (&p, &key) in mass.iter().zip(&buckets[delay - 1]) {
                        if key != usize::MAX && p != 0. {
                            v.counts[key][i] += p;
                        }
                    }
                }
                let dest = blocks.get_mut(delay - 1).unwrap_or(&mut result);
                let rank = ranks.get(degree + delay).unwrap_or(&ranks[0]);
                for (idx, &(j, q)) in self.edges(row).iter().enumerate() {
                    let offset = rank.index(j) * shift.width;
                    let out = &mut dest.mass[offset..offset + shift.width];
                    if let (true, Grants::Coupled(weights)) = (down, grants) {
                        let [zero, one, two] = weights[row.start as usize + idx];
                        out[0] += mass[0] * zero;
                        out[shift.grants[0]] += mass[0] * one;
                        out[shift.grants[1]] += mass[0] * two;
                    }
                    for (a, &b) in out.iter_mut().zip(tmp.iter()) {
                        *a += b * q;
                    }
                }
            }
            if !first {
                used -= from.mass.len();
            }
        }
        Ok(result)
    }
}

// Verify that changing the aura cannot alter the holding time, support
// or transition probabilities, even for partial expiry. Reuse only the
// physical transition row. Its additive reward may change arbitrarily.
fn correction<S: Eq, const N: usize>(
    product: &Product<N>,
    states: &[S],
    row: &Row,
    active: Vec<Outcome<S, N>>,
    delta: &mut [f64; N],
    weight: f64,
) -> Result<(), Error> {
    let (seconds, previous) = &product.rewards[row.mean as usize];
    let edges = product.edges(row);
    let mut remaining = edges.iter().map(|e| e.1).collect::<Vec<_>>();
    let mut avg = [0.; N];
    for e in active {
        if !e.probability.is_finite()
            || !(0. ..=1.).contains(&e.probability)
            || !e.seconds.is_finite()
            || (e.seconds - seconds).abs() > TOL
            || e.rewards.iter().any(|v| !v.is_finite())
        {
            return Err(Error::InvalidLaw);
        }
        if e.probability == 0. {
            continue;
        }
        let j = edges
            .iter()
            .position(|&(id, _)| states[id as usize] == e.next)
            .ok_or(Error::InvalidLaw)?;
        remaining[j] -= e.probability;
        for (sum, r) in avg.iter_mut().zip(e.rewards) {
            *sum += e.probability * r;
        }
    }
    if remaining.iter().map(|r| r.abs()).sum::<f64>() > TOL {
        return Err(Error::InvalidLaw);
    }
    for ((v, x), y) in delta.iter_mut().zip(avg).zip(previous) {
        *v += weight * (x - y);
    }
    Ok(())
}

impl<S: Eq + Copy, M, const N: usize> Balance<S, M, N> {
    // The full probability vector at the renewal boundary is unknown.
    // Once the joint fixed point is found, contract the same product
    // again to integrate rewards and verify the residual.
    fn joint(&self, grid: &Grid, grants: Grants<'_>) -> Result<(Block, Visits, f64), Error> {
        let p = &self.product;
        let ranks = p.support.iter().map(|s| s.ranks()).collect::<Vec<_>>();
        let mut start = Block::new(grid.keys(0), &ranks[0], &mut 0)?;
        for (i, column) in p.support[0]
            .indices()
            .zip(start.mass.chunks_exact_mut(start.keys.len()))
        {
            column[0] = self.mass[i];
        }
        let mut measure = false;
        let mut visits = Visits {
            keys: BTreeMap::new(),
            counts: Vec::new(),
        };
        for _ in 0..128 {
            let end = p.transport(grid, &ranks, &start, grants, measure.then_some(&mut visits))?;
            let residual = end
                .mass
                .iter()
                .zip(&start.mass)
                .map(|(x, y)| (x - y).abs())
                .sum::<f64>();
            if !residual.is_finite() || (end.mass.iter().sum::<f64>() - 1.).abs() > 1e-10 {
                return Err(Error::InvalidLaw);
            }
            if measure {
                if residual > 1e-10 {
                    return Err(Error::NonUniqueOrIllConditioned);
                }
                return Ok((start, visits, residual));
            }
            measure = residual < 1e-11;
            start = end;
        }
        Err(Error::NonUniqueOrIllConditioned)
    }

    /// Exactly two bands: one manual activation and a repeated ordinary
    /// kernel. The incoming base distribution is already stationary.
    /// The caller guarantees that, conditional on the source row, grant
    /// multiplicity is independent of the physical destination. All
    /// inactive rewards must already integrate over these grants.
    pub(crate) fn aura<E: From<Error>>(
        &self,
        unit: u64,
        manual: u64,
        trigger: u64,
        starts: impl Fn(&[f64; N]) -> [f64; 2],
        mut active: impl FnMut(S, u64) -> Result<Vec<Outcome<S, N>>, E>,
    ) -> Result<Rates<N>, E> {
        let p = &self.product;
        if !p.schedule.is_empty()
            || !p.tail_rows.is_empty()
            || p.factors.len() != 2
            || p.factors[0].degrees != (0..1)
            || p.factors[1].degrees.start != 1
        {
            return Err(Error::InvalidLaw.into());
        }
        let mut earliest = [u64::MAX; 2];
        let ordinary = &p.factors[1];
        let mut grants = vec![[0.; 2]; ordinary.rows.len()];
        for (v, row) in grants.iter_mut().zip(&ordinary.rows) {
            if row.delay == 0 {
                continue;
            }
            *v = starts(&p.rewards[row.mean as usize].1);
            for (min, &probability) in earliest.iter_mut().zip(v.iter()) {
                if probability > 0. {
                    *min = (*min).min(u64::from(row.delay));
                }
            }
            // Positive no-grant probability lets all incoming timers
            // coalesce within one period on the same base transitions.
            if v.iter().any(|x| !x.is_finite() || *x < 0.) || v[0] + v[1] >= 1. {
                return Err(Error::InvalidLaw.into());
            }
        }
        let grid = Grid::new(unit, manual, trigger, p.support.len(), p.delays, earliest)?;
        let (_, visits, residual) = self.joint(&grid, Grants::Independent(&grants))?;
        let mut delta = [0.; N];
        for (key, bucket) in visits.keys {
            for (i, &w) in visits.counts[bucket].iter().enumerate() {
                if w == 0. {
                    continue;
                }
                let row = &ordinary.rows[i];
                let duration = unit * u64::from(row.delay);
                let outcomes = active(self.states[i], key.min(duration))?;
                correction(p, &self.states, row, outcomes, &mut delta, w / self.seconds)?;
            }
        }
        let mut per_second = self.rates.per_second;
        for (v, d) in per_second.iter_mut().zip(delta) {
            *v += d;
            if !v.is_finite() {
                return Err(Error::NonFiniteRate.into());
            }
        }
        Ok(Rates {
            per_second,
            residual: self.rates.residual.max(residual),
            ..self.rates
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_structurally_possible_grant_ages_get_columns() {
        let grid = Grid::new(10, 95, 50, 20, 3, [3, u64::MAX]).unwrap();
        assert_eq!(grid.keys(0), [0, 10, 20]);
        assert_eq!(grid.keys(9), [5, 15, 25]);
        assert_eq!(grid.keys(10), [0, 5, 15]);
        assert_eq!(grid.keys(12), [0]);
        assert_eq!(grid.keys(13), [0, 20]);
        assert_eq!(grid.keys(14), [0, 10, 20]);
    }
}
