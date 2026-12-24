//! Empirical semi-Markov approximation for the five H22 builds only.
//! Transitions are sampled, damage conditional on state is integrated.
//! No evaluation of new talent strings, APL expressions or gear candidates.
use crate::Error;
use std::collections::BTreeMap;

const BANDS: usize = 18;

#[derive(Debug)]
pub struct State {
    pub action: &'static str,
    pub resource: u8,
    pub buffs: u16,
}
#[derive(Debug)]
pub struct Source {
    pub pet: Option<&'static str>,
    pub action: &'static str,
    pub spell: u32,
    pub periodic: bool,
}

#[derive(Default)]
struct Choices {
    total: u32,
    edges: Vec<(usize, u32)>,
}
impl Choices {
    fn add(&mut self, to: usize, count: u32) {
        if count > 0 {
            self.total += count;
            self.edges.push((to, self.total));
        }
    }
    fn sample(&self, seed: &mut u64) -> Option<usize> {
        // SplitMix64. Only transition selection consumes random numbers.
        *seed = seed.wrapping_add(0x9e3779b97f4a7c15);
        let mut x = *seed;
        x = (x ^ (x >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        x = (x ^ (x >> 27)).wrapping_mul(0x94d049bb133111eb);
        let roll = (((x ^ (x >> 31)) as u128 * self.total as u128) >> 64) as u32;
        self.edges
            .get(self.edges.partition_point(|&(_, limit)| limit <= roll))
            .map(|e| e.0)
    }
}
struct Step {
    state: usize,
    ms: f64,
    next: Choices,
    effects: Vec<(usize, f64)>,
}

pub struct Rotation {
    pub spec: u16,
    pub profile_hash: &'static str,
    pub power: f64,
    pub states: Vec<State>,
    pub sources: Vec<Source>,
    start: Choices,
    steps: Vec<Step>,
    lookup: Vec<[usize; BANDS]>,
}

#[derive(Clone)]
pub struct Estimate {
    pub dps: f64,
    pub per_source: Vec<f64>,
    pub actions: BTreeMap<&'static str, f64>,
    pub mean_seconds: f64,
}

fn number<T: std::str::FromStr>(field: &str) -> Result<T, Error> {
    field.parse().map_err(|_| Error::Entry)
}
fn pairs(s: &str) -> impl Iterator<Item = Result<(usize, u32), Error>> + '_ {
    s.split(',').filter(|v| *v != "-").map(|v| {
        let (key, value) = v.split_once(':').ok_or(Error::Entry)?;
        Ok((number(key)?, number(value)?))
    })
}

impl Rotation {
    pub fn stock(spec: u16) -> Result<Self, Error> {
        let text = match spec {
            63 => include_str!("data/caster_chains/63.tsv"),
            64 => include_str!("data/caster_chains/64.tsv"),
            258 => include_str!("data/caster_chains/258.tsv"),
            265 => include_str!("data/caster_chains/265.tsv"),
            266 => include_str!("data/caster_chains/266.tsv"),
            _ => return Err(Error::Spec),
        };
        let mut lines = text.lines();
        let fields = lines
            .next()
            .ok_or(Error::Entry)?
            .split('\t')
            .collect::<Vec<_>>();
        let ["build", "18428cd", id, profile_hash, power, samples] = fields[..] else {
            return Err(Error::Entry);
        };
        if number::<u16>(id)? != spec {
            return Err(Error::Spec);
        }
        let samples = number::<u32>(samples)?;
        if samples == 0 {
            return Err(Error::Entry);
        }
        let mut plan = Self {
            spec,
            profile_hash,
            power: number(power)?,
            states: vec![],
            sources: vec![],
            start: Choices::default(),
            steps: vec![],
            lookup: vec![],
        };
        let mut impacts = BTreeMap::new();
        let mut elapsed = 0u64;
        for line in lines {
            let row = line.split('\t').collect::<Vec<_>>();
            match row[..] {
                ["state", id, action, resource, buffs, starts] => {
                    let index = plan.states.len();
                    if number::<usize>(id)? != index {
                        return Err(Error::Entry);
                    }
                    plan.start.add(index, number(starts)?);
                    plan.states.push(State {
                        action,
                        resource: number(resource)?,
                        buffs: number(buffs)?,
                    });
                    plan.lookup.push([usize::MAX; BANDS]);
                }
                ["source", id, owner, action, spell, tick] => {
                    if number::<usize>(id)? != plan.sources.len() {
                        return Err(Error::Entry);
                    }
                    let periodic = match tick {
                        "0" => false,
                        "1" => true,
                        _ => return Err(Error::Entry),
                    };
                    plan.sources.push(Source {
                        pet: (owner != "-").then_some(owner),
                        action,
                        spell: number(spell)?,
                        periodic,
                    });
                }
                ["impact", band, src, "crit" | "hit" | "miss", n, amount] => {
                    let count = number::<u32>(n)?;
                    let value = number::<f64>(amount)?;
                    if count == 0 || !value.is_finite() || value < 0. {
                        return Err(Error::Entry);
                    }
                    let record = impacts
                        .entry((number::<usize>(band)?, number::<usize>(src)?))
                        .or_insert((0u32, 0.));
                    record.0 += count;
                    record.1 += value * f64::from(count);
                }
                ["step", b, id, visits, duration, edges, rates] => {
                    let band = number::<usize>(b)?;
                    let state = number::<usize>(id)?;
                    let n = number::<u32>(visits)?;
                    let duration = number::<u32>(duration)?;
                    elapsed += u64::from(duration);
                    if n == 0
                        || band >= BANDS
                        || state >= plan.states.len()
                        || plan.lookup[state][band] != usize::MAX
                    {
                        return Err(Error::Entry);
                    }
                    let mut next = Choices::default();
                    for edge in pairs(edges) {
                        let (to, count) = edge?;
                        if to / BANDS >= plan.states.len() || to % BANDS < band {
                            return Err(Error::Entry);
                        }
                        next.add(to, count);
                    }
                    if next.total > n || (next.total < n && band != BANDS - 1) {
                        return Err(Error::Entry);
                    }
                    // The missing probability mass is combat end.
                    next.add(usize::MAX, n - next.total);
                    let mut effects = vec![];
                    for rate in pairs(rates) {
                        let (src, count) = rate?;
                        if src >= plan.sources.len() {
                            return Err(Error::Entry);
                        }
                        let &(samples, sum) = impacts.get(&(band, src)).ok_or(Error::Entry)?;
                        effects.push((
                            src,
                            sum / f64::from(samples) * f64::from(count) / f64::from(n),
                        ));
                    }
                    plan.lookup[state][band] = plan.steps.len();
                    plan.steps.push(Step {
                        state,
                        ms: f64::from(duration) / f64::from(n),
                        next,
                        effects,
                    });
                }
                _ => return Err(Error::Entry),
            }
        }
        if elapsed != u64::from(samples) * 180000 || plan.start.total != samples {
            return Err(Error::Entry);
        }
        // Resolve sparse state/phase pairs once, outside the sampling loop.
        for step in &mut plan.steps {
            for (to, _) in &mut step.next.edges {
                if *to != usize::MAX {
                    *to = plan.lookup[*to / BANDS][*to % BANDS];
                    if *to == usize::MAX {
                        return Err(Error::Entry);
                    }
                }
            }
        }
        Ok(plan)
    }

    /// Reuse one set of sampled paths for stock and chest enchant removal.
    /// This pairing applies only to changes that leave action timing intact.
    pub fn paired(&self, trials: u32, seed: u64) -> Result<[Estimate; 2], Error> {
        if trials == 0 {
            return Err(Error::Stats);
        }
        let mut visits = vec![0.; self.steps.len()];
        let mut elapsed = 0.;
        for trial in 0..trials {
            let mut rng = seed.wrapping_add(u64::from(trial));
            let start = self.start.sample(&mut rng).ok_or(Error::Entry)?;
            let mut index = self.lookup[start][0];
            for _ in 0..2048 {
                let step = self.steps.get(index).ok_or(Error::Entry)?;
                visits[index] += 1.;
                elapsed += step.ms;
                index = step.next.sample(&mut rng).ok_or(Error::Entry)?;
                if index == usize::MAX {
                    break;
                }
            }
            if index != usize::MAX {
                return Err(Error::Entry);
            }
        }
        // Holding times vary across paths. Estimate the reward rate across
        // the ensemble, without truncating actions at artificial band edges.
        let mean_seconds = elapsed / f64::from(trials) / 1000.;
        let mut actions = BTreeMap::new();
        let mut per_source = vec![0.; self.sources.len()];
        for (step, visits) in self.steps.iter().zip(visits) {
            let count = visits / f64::from(trials);
            *actions.entry(self.states[step.state].action).or_default() += count;
            for &(src, mean) in &step.effects {
                per_source[src] += mean * count / mean_seconds;
            }
        }
        let stock = Estimate {
            dps: per_source.iter().sum(),
            per_source,
            actions,
            mean_seconds,
        };
        let mut removed = stock.clone();
        // Approximate 50 intellect (7987) with cloth and Arcane Intellect.
        for (src, amount) in self.sources.iter().zip(&mut removed.per_source) {
            if !matches!(
                src.action,
                "rune_of_unleashed_fire"
                    | "rune_of_unleashed_fire_lingering"
                    | "caustic_venom"
                    | "font_of_venomous_rage"
                    | "the_kings_unyielding_wind"
            ) {
                *amount *= 1. - 50. * 1.05 * 1.03 / self.power;
            }
        }
        removed.dps = removed.per_source.iter().sum();
        Ok([stock, removed])
    }
}
