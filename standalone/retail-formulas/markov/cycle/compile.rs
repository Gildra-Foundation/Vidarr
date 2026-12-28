//! Compile only rows in the Boolean support of the renewal product.
//! No numerical approximation determines whether an edge is present.
use super::{Band, Error, Kernel, Outcome, Product, Rewards, Row, Support, MAX_LINKS, MAX_STATES};
use std::collections::HashMap;
use std::hash::{BuildHasherDefault, DefaultHasher, Hash};

struct Builder<S, const N: usize> {
    ids: HashMap<S, u32, BuildHasherDefault<DefaultHasher>>,
    states: Vec<S>,
    factors: Vec<Kernel>,
    store: Rewards<N>,
    links: usize,
    slots: usize,
    unit_us: u64,
    divisor: u64,
    max_delay: usize,
}

impl<S: Eq + Hash + Copy, const N: usize> Builder<S, N> {
    fn shared(&self, i: usize, (source, cut): (usize, u64)) -> Option<Row> {
        // The corresponding row can itself be unreachable in the earlier mode.
        let row = self.factors[source].rows.get(i)?;
        let micros = self
            .unit_us
            .checked_mul(u64::from(row.delay))?
            .checked_add(self.divisor / 2)?
            / self.divisor;
        (row.delay != 0 && micros < cut).then_some(*row)
    }

    fn insert<E: From<Error>>(
        &mut self,
        owner: usize,
        outcomes: Vec<Outcome<S, N>>,
    ) -> Result<Row, E> {
        let seconds = outcomes.first().ok_or(Error::InvalidLaw)?.seconds;
        let d = (seconds * 1e6 * self.divisor as f64 / self.unit_us as f64).round() as usize;
        if d == 0
            || d > self.max_delay
            || outcomes.iter().any(|o| o.seconds != seconds)
            || ((self.unit_us as f64 * d as f64 / self.divisor as f64).round() - seconds * 1e6)
                .abs()
                > 1e-7
        {
            return Err(Error::InvalidLaw.into());
        }
        let edges = &mut self.factors[owner].edges;
        let start = edges.len();
        let mean = self.store.row::<_, E>(outcomes, |s, p| {
            let j = *self.ids.entry(s).or_insert_with(|| {
                self.states.push(s);
                (self.states.len() - 1) as u32
            });
            if let Some((_, mass)) = edges[start..].iter_mut().find(|e| e.0 == j) {
                *mass += p;
            } else {
                edges.push((j, p));
                if self.links + edges.len() - start > MAX_LINKS || self.states.len() > MAX_STATES {
                    return Err(Error::TooManyStates.into());
                }
            }
            Ok(())
        })?;
        Ok(Row {
            start: start as u32,
            end: edges.len() as u32,
            owner: owner as u16,
            delay: d as u16,
            mean,
        })
    }

    fn get<M: Copy, E: From<Error>>(
        &mut self,
        i: usize,
        owner: usize,
        band: &Band<M>,
        law: &mut impl FnMut(S, M) -> Result<Vec<Outcome<S, N>>, E>,
    ) -> Result<Row, E> {
        let rows = &mut self.factors[owner].rows;
        if rows.len() <= i {
            self.slots += i + 1 - rows.len();
            if self.slots > MAX_LINKS {
                return Err(Error::TooManyStates.into());
            }
            rows.resize(i + 1, Row::default());
        } else if rows[i].delay > 0 {
            return Ok(rows[i]);
        }
        let row = if let Some(old) = band.shared_before.and_then(|key| self.shared(i, key)) {
            old
        } else {
            self.insert::<E>(owner, law(self.states[i], band.mode)?)?
        };
        self.links += (row.end - row.start) as usize;
        if self.links > MAX_LINKS {
            return Err(Error::TooManyStates.into());
        }
        self.factors[owner].rows[i] = row;
        Ok(row)
    }
}

pub(super) fn product<S: Eq + Hash + Copy, M: Copy, E: From<Error>, const N: usize>(
    origins: &[S],
    bands: &[Band<M>],
    unit_us: u64,
    divisor: u64,
    max_delay: usize,
    mut law: impl FnMut(S, M) -> Result<Vec<Outcome<S, N>>, E>,
) -> Result<(Vec<S>, Product<N>), E> {
    let mut graph = Builder {
        ids: HashMap::default(),
        states: Vec::new(),
        factors: Vec::new(),
        store: Rewards::default(),
        links: 0,
        slots: 0,
        unit_us,
        divisor,
        max_delay,
    };
    for &origin in origins {
        graph.ids.entry(origin).or_insert_with(|| {
            graph.states.push(origin);
            (graph.states.len() - 1) as u32
        });
        if graph.states.len() > MAX_STATES {
            return Err(Error::TooManyStates.into());
        }
    }
    let mut count = 0usize;
    for b in bands {
        let start = count;
        count = count
            .checked_add(b.power)
            .filter(|&n| n <= MAX_STATES)
            .ok_or(Error::TooManyStates)?;
        graph.factors.push(Kernel {
            degrees: start..count,
            rows: Vec::new(),
            edges: Vec::new(),
        });
    }
    let mut support = vec![Support::default(); count];
    let mut words = 0;
    let mut frontier = vec![Vec::<u32>::new(); max_delay + 1];
    // Boolean closure under all holding degrees. A positive edge to a
    // degree at or beyond the cut returns to the next boundary, including
    // overshoot. Each (degree, source) enters a frontier at most once.
    for i in 0..graph.states.len() {
        support[0].add(i, &mut words)?;
        frontier[0].push(i as u32);
    }
    let mut next = Vec::new();
    while !frontier[0].is_empty() {
        for (owner, b) in bands.iter().enumerate() {
            for degree in graph.factors[owner].degrees.clone() {
                let (source, later) = frontier.split_first_mut().unwrap();
                for id in source.drain(..) {
                    let row = graph.get(id as usize, owner, b, &mut law)?;
                    let delay = row.delay as usize;
                    let (mask, dest) = if degree + delay < count {
                        (&mut support[degree + delay], &mut later[delay - 1])
                    } else {
                        (&mut support[0], &mut next)
                    };
                    let edges = &graph.factors[row.owner as usize].edges
                        [row.start as usize..row.end as usize];
                    for &(j, _) in edges {
                        if mask.add(j as usize, &mut words)? {
                            dest.push(j);
                        }
                    }
                }
                frontier.rotate_left(1);
            }
        }
        std::mem::swap(&mut next, &mut frontier[0]);
    }
    Ok((
        graph.states,
        Product {
            factors: graph.factors,
            support,
            rewards: graph.store.values,
            delays: max_delay,
            links: graph.links,
        },
    ))
}
