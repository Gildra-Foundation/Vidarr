//! Empirical semi-Markov approximation for the five H22 builds only.
//! Transitions are sampled, damage conditional on state is integrated.
//! No evaluation of new talent strings, APL expressions or gear candidates.
use crate::Error;
use std::collections::BTreeMap;

const BANDS: usize = 18;
const END: f64 = 180000.;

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

pub struct Estimate {
    pub dps: f64,
    pub per_source: Vec<f64>,
    pub actions: BTreeMap<&'static str, f64>,
    pub extrapolated_fraction: f64,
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
        let ["build", "18428cd", id, profile_hash, power, "384"] = fields[..] else {
            return Err(Error::Entry);
        };
        if number::<u16>(id)? != spec {
            return Err(Error::Spec);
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
                        if to >= plan.states.len() {
                            return Err(Error::Entry);
                        }
                        next.add(to, count);
                    }
                    if next.total > n {
                        return Err(Error::Entry);
                    }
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
        if elapsed != 384 * 180000 || plan.start.total != 384 {
            return Err(Error::Entry);
        }
        Ok(plan)
    }

    /// The only alternate input is removal of 50 intellect (enchant 7987).
    /// Approximate the SP change with cloth and Arcane Intellect. Keep
    /// flat item procs independent of spell power.
    pub fn estimate(
        &self,
        trials: u32,
        seed: u64,
        remove_chest_enchant: bool,
    ) -> Result<Estimate, Error> {
        if trials == 0 {
            return Err(Error::Stats);
        }
        let mut visits = vec![0.; self.steps.len()];
        let mut fallback = 0u64;
        let mut decisions = 0u64;
        for trial in 0..trials {
            let mut rng = seed.wrapping_add(u64::from(trial));
            let mut state = self.start.sample(&mut rng).ok_or(Error::Entry)?;
            let mut now = 0.;
            for _ in 0..2048 {
                let band = (now / 10000.) as usize;
                let choices = &self.lookup[state];
                let mut index = choices[band];
                if index == usize::MAX {
                    fallback += 1;
                    index = choices
                        .iter()
                        .enumerate()
                        .filter(|(_, v)| **v != usize::MAX)
                        .min_by_key(|(i, _)| i.abs_diff(band))
                        .ok_or(Error::Entry)?
                        .1
                        .to_owned();
                }
                let step = &self.steps[index];
                decisions += 1;
                // Truncate the expected impacts of the last partial interval.
                visits[index] += if now + step.ms > END {
                    (END - now) / step.ms
                } else {
                    1.
                };
                now += step.ms;
                if now >= END {
                    break;
                }
                match step.next.sample(&mut rng) {
                    Some(next) => state = next,
                    None => {
                        now = END;
                        break;
                    }
                }
            }
            if now < END {
                return Err(Error::Entry);
            }
        }
        let mut actions = BTreeMap::new();
        let mut per_source = vec![0.; self.sources.len()];
        for (step, visits) in self.steps.iter().zip(visits) {
            let count = visits / f64::from(trials);
            *actions.entry(self.states[step.state].action).or_default() += count;
            for &(src, mean) in &step.effects {
                let fixed = matches!(
                    self.sources[src].action,
                    "rune_of_unleashed_fire"
                        | "rune_of_unleashed_fire_lingering"
                        | "caustic_venom"
                        | "font_of_venomous_rage"
                        | "the_kings_unyielding_wind"
                );
                let scale = if remove_chest_enchant && !fixed {
                    1. - 50. * 1.05 * 1.03 / self.power
                } else {
                    1.
                };
                per_source[src] += mean * scale * count / 180.;
            }
        }
        Ok(Estimate {
            dps: per_source.iter().sum(),
            per_source,
            actions,
            extrapolated_fraction: fallback as f64 / decisions as f64,
        })
    }
}
