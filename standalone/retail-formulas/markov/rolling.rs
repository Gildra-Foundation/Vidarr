//! Stationary rolling periodic rewards. Restrict the solved physical law
//! to first returns to the applying rows. The unknowns are their joint
//! probability and first moment of tick weight at each residual phase.
//! Holding times and all intervening non-application rows are retained.
//! Only the phase at a refresh is projected, with linear interpolation.
use super::{
    rates::{Balance, MAX_LINKS, MAX_STATES},
    Error,
};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct Rates {
    pub damage: f64,
    pub ticks: f64,
    pub effective: f64,
    pub uptime: f64,
    pub residual: f64,
}

#[derive(Clone, Copy)]
pub(crate) struct Interval {
    pub length: u64,
    pub applies: bool,
}

#[derive(Clone, Copy, Default)]
struct Moment {
    mass: f64,
    weight: f64, // mass times the expected multiplier per tick
}
impl Moment {
    fn add(&mut self, p: f64, other: Self) {
        self.mass += p * other.mass;
        self.weight += p * other.weight;
    }
}

#[derive(Clone, Copy)]
struct Phase {
    next: u64,
    period: u64,
    count: u64,
}
impl Phase {
    fn last(self) -> u64 {
        self.next + (self.count - 1) * self.period
    }
    fn ticks(self, through: u64) -> u64 {
        if through < self.next {
            0
        } else {
            (1 + (through - self.next) / self.period).min(self.count)
        }
    }
}

// Channel zero always represents a fresh application. All other
// channels have one more tick, including the pending tick of the old dot.
fn phases(period: u64, ticks: u64, bins: usize) -> Result<Vec<Phase>, Error> {
    if period < 2
        || ticks == 0
        || !(1..=128).contains(&bins)
        || bins as u64 >= period
        || ticks
            .checked_add(1)
            .and_then(|n| n.checked_mul(period))
            .is_none()
    {
        return Err(Error::InvalidLaw);
    }
    let fresh = Phase {
        next: period,
        period,
        count: ticks,
    };
    let mut list = vec![fresh];
    for i in 0..=bins {
        // A tick at the boundary belongs to the preceding interval.
        let next = 1 + (((period - 1) as u128 * i as u128) / bins as u128) as u64;
        list.push(Phase {
            next,
            count: ticks + 1,
            ..fresh
        });
    }
    Ok(list)
}

#[derive(Clone, Copy)]
struct Refresh {
    lo: usize,
    fraction: f64,
    remaining: f64,
}
impl Refresh {
    fn new(phases: &[Phase], p: Phase, age: u64) -> Option<Self> {
        let emitted = p.ticks(age);
        if emitted == p.count {
            return None;
        }
        let delta = p.next + emitted * p.period - age;
        let hi = phases[1..].partition_point(|s| s.next < delta).max(1) + 1;
        let a = phases[hi - 1].next;
        let b = phases[hi].next;
        Some(Self {
            lo: hi - 1,
            fraction: (delta - a) as f64 / (b - a) as f64,
            remaining: (p.count - emitted) as f64,
        })
    }
    fn transfer(self, incoming: Moment, new_ticks: f64, to: &mut [Moment]) {
        let refreshed = Moment {
            mass: incoming.mass,
            weight: (incoming.weight * self.remaining + incoming.mass * new_ticks)
                / (new_ticks + 1.),
        };
        to[self.lo].add(1. - self.fraction, refreshed);
        to[self.lo + 1].add(self.fraction, refreshed);
    }
}

struct Link {
    to: usize,
    probability: f64,
}
enum Block {
    Hold(std::ops::Range<usize>),
    Return { target: usize, map: usize },
}
struct Row {
    state: usize,
    age: u64,
    block: Block,
}

struct Product {
    // All applying rows come first at age zero. Later physical rows
    // are indexed by (elapsed duration since application, base state).
    rows: Vec<Row>,
    links: Vec<Link>,
    maps: Vec<Vec<Option<Refresh>>>,
    sources: Vec<f64>,
}

impl Product {
    fn compile<S, const N: usize>(
        base: &Balance<S, N>,
        rules: &[Interval],
        phases: &[Phase],
    ) -> Result<Self, Error> {
        let n = base.states.len();
        if rules.len() != n || rules.iter().any(|r| r.length == 0) {
            return Err(Error::InvalidLaw);
        }
        let mut offsets = vec![0usize; n + 1];
        for &(i, _, _) in &base.edges {
            offsets[i as usize + 1] += 1;
        }
        for i in 0..n {
            offsets[i + 1] += offsets[i];
        }
        let mut targets = vec![usize::MAX; n];
        let mut pending = BTreeSet::new();
        let mut sources = Vec::new();
        for (i, r) in rules.iter().enumerate() {
            if r.applies {
                targets[i] = sources.len();
                sources.push(base.mass[i]);
                pending.insert((0, i));
            }
        }
        let limit = phases.last().unwrap().last();
        let mut indices = BTreeMap::new();
        let mut maps = Vec::new();
        let mut map_at = BTreeMap::new();
        let mut rows = Vec::new();
        let mut links = Vec::new();
        let capacity = (MAX_LINKS / 2 / phases.len()).min(MAX_STATES);
        // Positive holding durations make this truncated first-return
        // polynomial triangular. Expired contributions need no states.
        while let Some((age, i)) = pending.pop_first() {
            if rows.len() >= capacity {
                return Err(Error::TooManyStates);
            }
            indices.insert((age, i), rows.len());
            let rule = rules[i];
            let block = if age > 0 && rule.applies {
                let map = *map_at.entry(age).or_insert_with(|| {
                    maps.push(
                        phases
                            .iter()
                            .map(|&p| Refresh::new(phases, p, age))
                            .collect(),
                    );
                    maps.len() - 1
                });
                Block::Return {
                    target: targets[i],
                    map,
                }
            } else {
                let start = links.len();
                let end = age.checked_add(rule.length).ok_or(Error::InvalidLaw)?;
                if end < limit {
                    for &(_, j, p) in &base.edges[offsets[i]..offsets[i + 1]] {
                        if links.len() >= MAX_LINKS {
                            return Err(Error::TooManyStates);
                        }
                        pending.insert((end, j as usize));
                        links.push(Link {
                            to: j as usize,
                            probability: p,
                        });
                    }
                    if pending.len() > capacity - rows.len() {
                        return Err(Error::TooManyStates);
                    }
                }
                Block::Hold(start..links.len())
            };
            rows.push(Row {
                state: i,
                age,
                block,
            });
        }
        for r in &rows {
            if let Block::Hold(span) = &r.block {
                for link in &mut links[span.clone()] {
                    link.to = indices[&(r.age + rules[r.state].length, link.to)];
                }
            }
        }
        Ok(Self {
            rows,
            links,
            maps,
            sources,
        })
    }

    fn solve(&self, phases: &[Phase]) -> Result<(Vec<Moment>, f64), Error> {
        let width = phases.len();
        let live = self.sources.len() * width;
        let mut work = vec![Moment::default(); self.rows.len() * width];
        let mut returned = vec![Moment::default(); live];
        for (i, &prob) in self.sources.iter().enumerate() {
            work[i * width] = Moment {
                mass: prob,
                weight: prob,
            };
        }
        const DEPTH: usize = 6;
        let mut history: Vec<(Vec<f64>, Vec<Moment>)> = Vec::new();
        let mix = live <= MAX_LINKS / (DEPTH * 4);
        for iteration in 0..2048 {
            work[live..].fill(Moment::default());
            returned.fill(Moment::default());
            let mut short = 0.;
            for (index, r) in self.rows.iter().enumerate() {
                let (prefix, tail) = work.split_at_mut((index + 1) * width);
                let from = &prefix[index * width..];
                match &r.block {
                    Block::Hold(span) => {
                        for link in &self.links[span.clone()] {
                            let off = (link.to - index - 1) * width;
                            for (a, &b) in tail[off..off + width].iter_mut().zip(from) {
                                a.add(link.probability, b);
                            }
                        }
                    }
                    Block::Return { target, map } => {
                        let start = *target * width;
                        let out = &mut returned[start..start + width];
                        for (&m, rule) in from.iter().zip(&self.maps[*map]) {
                            short += m.mass;
                            if let Some(shift) = rule {
                                shift.transfer(m, phases[0].count as f64, out);
                            }
                        }
                    }
                }
            }
            // A positive recurrent gap long enough to clear even the
            // longest mark couples all initial phases. Avoid claiming a
            // unique phase for a permanently refreshed clock.
            if iteration == 0 {
                let sum = self.sources.iter().sum::<f64>();
                if sum > 0. && sum - short <= 1e-12 {
                    return Err(Error::NonUniqueOrIllConditioned);
                }
            }
            let mut defect = 0.;
            for (&mass, column) in self.sources.iter().zip(returned.chunks_exact_mut(width)) {
                let fresh = mass - column.iter().map(|x| x.mass).sum::<f64>();
                defect += (-fresh).max(0.);
                column[0] = Moment {
                    mass: fresh.max(0.),
                    weight: fresh.max(0.),
                };
            }
            for (a, b) in work.iter().zip(&returned) {
                defect += (a.mass - b.mass).abs() + (a.weight - b.weight).abs();
            }
            if defect < 1e-11 {
                return Ok((work, defect));
            }
            // Extrapolate only on the first-return unknowns. Restore
            // feasible probabilities per applying row. Acceptance always
            // checks the original unmixed equations and conserved weight.
            if mix {
                if history.len() == DEPTH {
                    history.remove(0);
                }
                let diff = work
                    .iter()
                    .zip(&returned)
                    .flat_map(|(a, b)| [b.mass - a.mass, b.weight - a.weight])
                    .collect();
                history.push((diff, returned.clone()));
                if let Some(weights) = super::mixing::weights::<_, DEPTH>(
                    &history,
                    super::mixing::Scale::PerResidual,
                    |v| &v.0,
                ) {
                    let guess = &mut work[..live];
                    guess.fill(Moment::default());
                    for ((_, image), a) in history.iter().zip(weights) {
                        for (v, &b) in guess.iter_mut().zip(image) {
                            v.add(a, b);
                        }
                    }
                    for (&mass, column) in self.sources.iter().zip(guess.chunks_exact_mut(width)) {
                        let mut total = 0.;
                        for m in &mut *column {
                            m.mass = m.mass.max(0.);
                            m.weight = if m.mass == 0. {
                                0.
                            } else {
                                m.weight.max(m.mass)
                            };
                            total += m.mass;
                        }
                        if total > 0. {
                            for m in &mut *column {
                                m.mass *= mass / total;
                                m.weight *= mass / total;
                            }
                        } else {
                            column[0].mass = mass;
                        }
                        column[0].weight = column[0].mass;
                    }
                    continue;
                }
            }
            work[..live].copy_from_slice(&returned);
        }
        Err(Error::NonUniqueOrIllConditioned)
    }
}

/// A rolling effect cannot change the base transition law after its
/// trigger. Tick reward is a conditional mean in the physical row.
pub(crate) fn measure<S, const N: usize>(
    base: &Balance<S, N>,
    rules: &[Interval],
    period: u64,
    ticks: u64,
    bins: usize,
    value: impl Fn(usize, u64) -> f64,
) -> Result<Rates, Error> {
    measure_at(base, rules, period, ticks, bins, 1_000_000, value)
}

/// Keep phase, intervals and deadlines on one integer time base. In
/// particular a third of a hasted GCD need not be a whole microsecond.
pub(crate) fn measure_at<S, const N: usize>(
    base: &Balance<S, N>,
    rules: &[Interval],
    period: u64,
    ticks: u64,
    bins: usize,
    units_per_second: u64,
    value: impl Fn(usize, u64) -> f64,
) -> Result<Rates, Error> {
    if units_per_second == 0 {
        return Err(Error::InvalidLaw);
    }
    let second = units_per_second as f64;
    let phases = phases(period, ticks, bins)?;
    let op = Product::compile(base, rules, &phases)?;
    let (law, residual) = op.solve(&phases)?;
    let mut result = Rates {
        residual,
        ..Default::default()
    };
    for (r, column) in op.rows.iter().zip(law.chunks_exact(phases.len())) {
        if !matches!(r.block, Block::Hold(_)) {
            continue;
        }
        let end = r.age + rules[r.state].length;
        for (&p, m) in phases.iter().zip(column) {
            if m.mass == 0. || p.last() <= r.age {
                continue;
            }
            let last = p.ticks(end);
            let first = p.ticks(r.age);
            result.uptime += m.mass * (p.last().min(end) - r.age) as f64 / second;
            result.ticks += m.mass * (last - first) as f64;
            result.effective += m.weight * (last - first) as f64;
            for k in first..last {
                result.damage += m.weight * value(r.state, p.next + k * p.period - r.age);
            }
        }
    }
    for v in [
        &mut result.damage,
        &mut result.ticks,
        &mut result.effective,
        &mut result.uptime,
    ] {
        *v /= base.mean_seconds;
        if !v.is_finite() || *v < 0. {
            return Err(Error::NonFiniteRate);
        }
    }
    // Tick counts and damage are per second of the base law. Uptime
    // measures a fraction on the bleed clock, whose fractional waits
    // may round to a different number of microseconds in that law.
    let period_seconds = period as f64 / second;
    if (result.uptime - result.ticks * period_seconds).abs() > 1e-8 {
        return Err(Error::InvalidLaw);
    }
    if units_per_second != 1_000_000 {
        let span = base
            .mass
            .iter()
            .zip(rules)
            .map(|(p, rule)| p * rule.length as f64)
            .sum::<f64>()
            / second;
        if !span.is_finite() || span <= 0. {
            return Err(Error::InvalidLaw);
        }
        result.uptime *= base.mean_seconds / span;
    }
    let expected = ticks as f64 * op.sources.iter().sum::<f64>() / base.mean_seconds;
    if (result.effective - expected).abs() > 1e-8 || result.uptime > 1. + 1e-9 {
        return Err(Error::InvalidLaw);
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::markov::{rates::balance, Outcome};
    const SEC: u64 = 1_000_000;
    fn law(s: usize, duration: u64, choices: &[(usize, f64)]) -> Vec<Outcome<usize, 1>> {
        choices
            .iter()
            .map(|&(next, probability)| Outcome {
                next,
                seconds: duration as f64 / 1e6,
                probability,
                rewards: [s as f64],
            })
            .collect()
    }
    fn close(a: f64, b: f64) {
        assert!((a - b).abs() < 1e-9, "{a} versus {b}");
    }
    fn cast(length: u64) -> Interval {
        Interval {
            length,
            applies: true,
        }
    }

    #[test]
    fn refresh_preserves_half_period_and_revalues_remaining_weight() {
        let intervals = [cast(5 * SEC / 2), cast(17 * SEC / 2)];
        let base = balance(0usize, |s| {
            Ok::<_, Error>(law(s, intervals[s].length, &[(1 - s, 1.)]))
        })
        .unwrap();
        let r = measure(&base, &intervals, SEC, 6, 8, |state, offset| {
            match (state, offset) {
                (0, _) => 1.,
                (1, 500_000) => 5.,
                _ => 2.,
            }
        })
        .unwrap();
        // Two normal ticks then seven with weight (4+6)/7,
        // starting half a second into the second row.
        close(r.damage * 11., 2. + (5. + 6. * 2.) * 10. / 7.);
        close(r.ticks * 11., 9.);
        close(r.effective * 11., 12.);
        close(r.uptime * 11., 9.);
        let thirds = intervals.map(|s| cast(3 * s.length));
        let scaled = measure_at(
            &base,
            &thirds,
            3 * SEC,
            6,
            2,
            3 * SEC,
            |state, offset| match (state, offset) {
                (0, _) => 1.,
                (1, 1_500_000) => 5.,
                _ => 2.,
            },
        )
        .unwrap();
        close(scaled.damage, r.damage);
        close(scaled.uptime, r.uptime);
        close(scaled.effective, r.effective);
        let mut fractional = thirds;
        fractional[1].length += 1;
        let rounded = measure_at(&base, &fractional, 3 * SEC, 6, 2, 3 * SEC, |_, _| 1.).unwrap();
        close(
            rounded.uptime,
            9. * (3 * SEC) as f64 / (33 * SEC + 1) as f64,
        );
        close(rounded.effective, r.effective);
        assert!(measure_at(&base, &thirds, 3 * SEC, 6, 2, 0, |_, _| 1.).is_err());
    }

    #[test]
    fn arbitrarily_many_refreshes_match_geometric_balance() {
        let intervals = [
            cast(2 * SEC),
            Interval {
                length: 8 * SEC,
                applies: false,
            },
        ];
        for p in [0.1, 0.5, 0.85, 0.97] {
            let q = 1. - p;
            let branch = [(0, p), (1, q)];
            let base = balance(0usize, |s| {
                Ok::<_, Error>(law(
                    s,
                    intervals[s].length,
                    if s == 0 { &branch[..] } else { &[(0, 1.)][..] },
                ))
            })
            .unwrap();
            let r = measure(&base, &intervals, SEC, 6, 8, |state, _| {
                if state == 0 {
                    3.
                } else {
                    1.
                }
            })
            .unwrap();
            // The refreshed component W at a cast satisfies
            // 7 W = p (6 + 4 q + 5 W). There is no bound on refresh count.
            let w = p * (6. + 4. * q) / (7. - 5. * p);
            let seconds = 2. + 8. * q;
            close(r.effective * seconds, 6.);
            close(r.ticks * seconds, 2. + q * (4. * q + 5. * p));
            close(r.uptime, r.ticks);
            close(r.damage * seconds, 6. * (q + w) + q * (4. * q + 5. * w));
        }
    }

    #[test]
    fn expire_on_a_tie_and_keep_a_pending_last_full_tick() {
        let grid = phases(SEC, 6, 12).unwrap();
        let fresh = grid[0];
        let last = 6 * SEC;
        assert!(Refresh::new(&grid, fresh, last).is_none());
        let next = Refresh::new(&grid, fresh, last - 1).unwrap();
        close(next.remaining, 1.);
        assert_eq!(next.lo, 1);
        close(next.fraction, 0.);
        for age in [1, SEC, 2 * SEC + 345_677, last - 1] {
            let r = Refresh::new(&grid, fresh, age).unwrap();
            let expected = SEC - age % SEC;
            let projected = (1. - r.fraction) * grid[r.lo].next as f64
                + r.fraction * grid[r.lo + 1].next as f64;
            close(expected as f64, projected);
        }
    }

    #[test]
    fn reject_an_unidentified_permanent_phase_or_bad_interval() {
        let base = balance(0usize, |s| Ok::<_, Error>(law(s, SEC, &[(0, 1.)]))).unwrap();
        let run = |law: &[Interval]| measure(&base, law, SEC, 6, 8, |_, _| 1.);
        assert!(matches!(
            run(&[cast(SEC)]),
            Err(Error::NonUniqueOrIllConditioned)
        ));
        assert!(matches!(run(&[cast(0)]), Err(Error::InvalidLaw)));
        assert!(matches!(run(&[]), Err(Error::InvalidLaw)));
        close(
            run(&[Interval {
                length: SEC,
                applies: false,
            }])
            .unwrap()
            .damage,
            0.,
        );
    }
}
