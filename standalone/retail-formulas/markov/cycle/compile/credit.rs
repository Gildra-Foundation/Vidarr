//! First passage of a cooldown with row-dependent reductions. Compile the
//! bivariate polynomial in elapsed decision time and cumulative credit.
//! Its coefficients share the original sparse attack kernels. A monomial
//! reaching the deadline maps directly to the renewal cut, never to the
//! next power. Credit cannot accelerate physical rewards or aura expiry.
use super::super::{Balance, Credit, Residual, Step};
use super::{builder, Band, Error, Kernel, Outcome, Product, Support, MAX_LINKS, MAX_STATES};
use std::collections::BTreeMap;
use std::hash::Hash;

#[derive(Default)]
struct Cell {
    mask: Support,
    pending: Vec<u32>,
    // One target per (delay, credit) class at this coefficient.
    targets: Vec<usize>,
    elapsed: usize,
    left: u64,
}

const UNUSED: usize = usize::MAX;

/// `law` must specify one known reduction in microseconds at the source,
/// independent of all random outcomes. Every outcome lasts exactly one unit.
pub(crate) fn accelerated<S: Eq + Hash + Copy, M: Copy, E: From<Error>, const N: usize>(
    origins: &[S],
    bands: &[Band<M>],
    unit: u64,
    deadline: u64,
    law: impl FnMut(S, M) -> Result<(Vec<Outcome<S, N>>, u64), E>,
) -> Result<Balance<S, M, N>, E> {
    accelerated_delayed(origins, bands, unit, 1, 1, deadline, law)
}

/// First passage with deterministic row-dependent credit and holding time.
/// Each degree lasts unit/divisor microseconds. The supplied holding time
/// is rounded to a microsecond only in the input law. The deadline and
/// credit are whole microseconds. Neither changes the elapsed band index.
pub(crate) fn accelerated_delayed<S: Eq + Hash + Copy, M: Copy, E: From<Error>, const N: usize>(
    origins: &[S],
    bands: &[Band<M>],
    unit: u64,
    divisor: u64,
    max_delay: usize,
    deadline_us: u64,
    mut law: impl FnMut(S, M) -> Result<(Vec<Outcome<S, N>>, u64), E>,
) -> Result<Balance<S, M, N>, E> {
    let deadline = deadline_us.checked_mul(divisor).ok_or(Error::InvalidLaw)?;
    if origins.is_empty()
        || divisor == 0
        || unit < divisor
        || !(1..=256).contains(&max_delay)
        || deadline == 0
        || bands.is_empty()
        || bands.len() > u16::MAX as usize
    {
        return Err(Error::InvalidLaw.into());
    }
    let count = usize::try_from(deadline.div_ceil(unit)).map_err(|_| Error::TooManyStates)?;
    if count > MAX_STATES {
        return Err(Error::TooManyStates.into());
    }
    let mut graph = builder(origins, unit, divisor, max_delay)?;
    let mut owner = Vec::new();
    for (index, b) in bands.iter().enumerate() {
        if b.power == 0 || b.power > count - owner.len() {
            return Err(Error::InvalidLaw.into());
        }
        owner.resize(owner.len() + b.power, index);
        graph.factors.push(Kernel {
            degrees: 0..0,
            rows: Vec::new(),
            edges: Vec::new(),
        });
    }
    if owner.len() != count {
        return Err(Error::InvalidLaw.into());
    }
    let mut words = 0;
    let mut origin = Cell {
        left: deadline,
        ..Cell::default()
    };
    for i in 0..graph.states.len() {
        origin.mask.add(i, &mut words)?;
        origin.pending.push(i as u32);
    }
    let mut cells = vec![origin];
    let mut by_degree = vec![BTreeMap::new(); count];
    by_degree[0].insert(deadline, 0);
    let mut classes = vec![Vec::<usize>::new(); bands.len()];
    let mut costs = Vec::new();
    let mut links = 0;
    // Least closure over positive probabilities. Each (age, remaining
    // cooldown, state) enters the work set once, including early exits.
    while !cells[0].pending.is_empty() {
        for d in 0..count {
            let band = owner[d];
            let mut mode = bands[band];
            // A shared physical row would also need its associated credit.
            mode.shared_before = None;
            let (prefix, tail) = by_degree.split_at_mut(d + 1);
            for &id in prefix[d].values() {
                let mut pending = std::mem::take(&mut cells[id].pending);
                for i in pending.drain(..) {
                    let i = i as usize;
                    let group = &mut classes[band];
                    let mut credit = None;
                    let row = graph.get(i, band, &mode, &mut |s, m| {
                        let (out, amount) = law(s, m)?;
                        credit = Some(amount);
                        Ok::<_, E>(out)
                    })?;
                    if let Some(amount) = credit {
                        let step = Step {
                            delay: row.delay,
                            saved: amount.checked_mul(divisor).ok_or(Error::InvalidLaw)?,
                        };
                        let class = costs.iter().position(|&x| x == step).unwrap_or_else(|| {
                            costs.push(step);
                            costs.len() - 1
                        });
                        if group.len() <= i {
                            group.resize(i + 1, UNUSED);
                        }
                        group[i] = class;
                    }
                    let class = group[i];
                    let cell = &mut cells[id];
                    if cell.targets.len() <= class {
                        links += class + 1 - cell.targets.len();
                        if links > MAX_LINKS {
                            return Err(Error::TooManyStates.into());
                        }
                        cell.targets.resize(class + 1, UNUSED);
                    }
                    let mut target = cell.targets[class];
                    if target == UNUSED {
                        let delay = usize::from(row.delay);
                        let advance = unit
                            .checked_mul(u64::from(row.delay))
                            .and_then(|dt| dt.checked_add(costs[class].saved))
                            .ok_or(Error::InvalidLaw)?;
                        let left = cell.left.saturating_sub(advance);
                        target = if left == 0 {
                            0
                        } else {
                            let layer = tail.get_mut(delay - 1).ok_or(Error::InvalidLaw)?;
                            *layer.entry(left).or_insert_with(|| {
                                let next = cells.len();
                                cells.push(Cell {
                                    elapsed: d + delay,
                                    left,
                                    ..Cell::default()
                                });
                                next
                            })
                        };
                        if cells.len() > MAX_STATES {
                            return Err(Error::TooManyStates.into());
                        }
                        cells[id].targets[class] = target;
                    }
                    let dst = &mut cells[target];
                    for &(j, _) in &graph.factors[row.owner as usize].edges
                        [row.start as usize..row.end as usize]
                    {
                        if dst.mask.add(j as usize, &mut words)? {
                            dst.pending.push(j);
                        }
                    }
                }
                // A credit may renew immediately. Keep any newly discovered origins.
                if id != 0 {
                    cells[id].pending = pending;
                }
            }
        }
    }

    // Topological layout. Distances are strides in the packed polynomial,
    // unrelated to elapsed time. All returns share the same final column.
    let order: Vec<usize> = by_degree
        .iter()
        .flat_map(|b| b.values().rev().copied())
        .collect();
    let mut inverse = vec![0; order.len()];
    for (position, &id) in order.iter().enumerate() {
        inverse[id] = position;
    }
    inverse[0] = order.len();
    let mut delays = 1;
    let mut nodes = Vec::with_capacity(order.len());
    let mut support = Vec::with_capacity(order.len());
    for (index, &id) in order.iter().enumerate() {
        let cell = std::mem::take(&mut cells[id]);
        graph.factors[owner[cell.elapsed]].degrees.end += 1;
        support.push(cell.mask);
        let mut stride = cell.targets;
        for v in &mut stride {
            // Zero denotes the common output, irrespective of how
            // many other residuals still need to be contracted.
            if *v == UNUSED || *v == 0 {
                continue;
            }
            *v = inverse[*v] - index;
            delays = delays.max(*v);
        }
        nodes.push(Residual {
            age: cell.elapsed,
            stride,
            shortest: 0,
            left: cell.left,
        });
    }
    let mut offset = 0;
    for k in &mut graph.factors {
        k.degrees.start = offset;
        offset += k.degrees.end;
        k.degrees.end = offset;
    }
    // A lower bound on remaining physical steps allows an observer
    // with finite memory to skip mark propagation away from the cut.
    for i in (0..nodes.len()).rev() {
        nodes[i].shortest = nodes[i]
            .stride
            .iter()
            .filter(|&&v| v != UNUSED)
            .map(|&v| if v == 0 { 1 } else { 1 + nodes[i + v].shortest })
            .min()
            .ok_or(Error::InvalidLaw)?;
    }
    if graph.states.len() > MAX_LINKS / (delays + 1) {
        return Err(Error::TooManyStates.into());
    }
    let product = Product {
        factors: graph.factors,
        support,
        schedule: Vec::new(),
        tail_rows: Vec::new(),
        rewards: graph.store.values,
        delays,
        links: graph.links,
        credit: Some(Credit {
            unit,
            divisor,
            classes,
            costs,
            nodes,
        }),
    };
    let states = graph.states;
    let (rates, seconds, mass, clock) = product.balance(states.len())?;
    if (1. + clock.reduction - clock.excess - deadline_us as f64 / 1e6 / seconds).abs() > 1e-9 {
        return Err(Error::InvalidLaw.into());
    }
    Ok(Balance {
        rates,
        seconds,
        mass,
        clock,
        states,
        modes: bands.iter().map(|b| b.mode).collect(),
        product,
    })
}

#[cfg(test)]
mod tests;
