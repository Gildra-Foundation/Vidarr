//! Finite Markov rewards on the Fury decision lattice. A single
//! distribution crosses all health thresholds. Propagate it explicitly
//! on small windows or sample only the joint successor on large ones.
mod delay;
mod executioner;
mod slayer;
use super::{Branch, Ticket};
use crate::fury::rotation::rend::Clock as BleedClock;
use executioner::Tracker;
use slayer::{Slayer, Split};
mod solve;
use delay::Delay;
mod standings;
pub use solve::{Assessment, Forecast};
pub use standings::Standing;

use super::{
    super::{storm::berserk::clock::Mark, Destinations, Finite, Grid},
    health::{self, Health, HEALTH},
    wounds::Pending,
    Action, Candidate, Draw, Failure, Rage, State, Storm, ODYN, TERMS,
};
use crate::{
    fury::weapon_window::Schedule,
    markov::{self, Outcome},
    Error,
};
use std::ops::ControlFlow;

type Edge = Outcome<State, TERMS>;

/// Stationary target in melee. Auto-attack starts first. A zero offset
/// synchronizes the opening hands. A positive offset persists across all
/// attacks of the off hand. Charge is a single instant opening impact.
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub struct Pull {
    pub charge: bool,
    pub off_hand_us: u64,
}

/// One target, initially at full health, falling linearly to zero.
/// Empty initial rage. No item procs or temporary haste changes.
/// Compile once, then reuse at multiple durations and precision budgets.
pub struct Horizon {
    phases: Vec<Storm>,
    slayer: Option<Slayer>,
    map: [usize; 4],
    base: State,
    schedule: Option<Schedule>,
    delay: Option<Delay>,
    swings: [(Rage, f64); 4],
    opening: f64,
    unit: u64,
}

#[derive(Clone, Copy)]
struct Clock {
    health: Health,
    schedule: Option<Schedule>,
}

impl Clock {
    fn delayed(self, ms: u64) -> Result<Self, Error> {
        let schedule = self.schedule.ok_or(Error::Stats)?.delayed(ms)?;
        Ok(Self {
            schedule: Some(schedule),
            ..self
        })
    }
}

#[derive(Clone, Copy, Default)]
struct Cursor {
    elapsed: u64,
    reck: u64,
    cooldown: u64,
    mark: Mark,
    pending: Pending,
    tracker: Tracker,
    bleeds: [BleedClock; 2],
    s: State,
}

#[derive(Clone, Copy, Default)]
struct Reward {
    // Keep passive Rend separate until the requested output is known.
    damage: f64,
    final_rend: f64,
    slayer: f64,
    gushing: f64,
    rend: f64,
    gushing_applications: f64,
    rend_applications: f64,
    executioner: f64,
    slayer_hits: f64,
    demise_grants: f64,
    lightning: f64,
    odyn: f64,
    wounds: f64,
    bath: f64,
    reck_time: f64,
    casts: f64,
    executes: f64,
    rampages: f64,
    odyn_casts: f64,
    final_damage: f64,
    final_lightning: f64,
    decisions: f64,
}

impl Horizon {
    /// Build distinct health tables in one parallel preparation pass.
    /// Phase keys are never inferred from measured DPS.
    pub fn prepare_many(
        candidates: &[Candidate<'_>],
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::compile(candidates, None, Branch::Thane, workers)
    }

    /// Keep a fixed weapon clock for the entire horizon. Specify one bin
    /// to skip the stationary phase caches. No uniform-phase approximation
    /// is used by this solver, even at the last partial interval.
    pub fn prepare_pull(
        candidates: &[Candidate<'_>],
        pull: Pull,
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::compile(candidates, Some(pull), Branch::Thane, workers)
    }

    /// Single-target Slayer with a fixed opening and constant GCD.
    pub fn prepare_slayer_pull(
        candidates: &[Candidate<'_>],
        pull: Pull,
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::compile(candidates, Some(pull), Branch::Slayer, workers)
    }

    /// Slayer with the same truncated off-hand delay as prepare_charge.
    pub fn prepare_slayer_charge(
        candidates: &[Candidate<'_>],
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::charge(candidates, Branch::Slayer, workers)
    }

    /// Charge with a truncated opening delay distribution. The marginal
    /// hit table at time zero includes the main hand only in every branch.
    pub fn prepare_charge(
        candidates: &[Candidate<'_>],
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::charge(candidates, Branch::Thane, workers)
    }

    fn charge(
        candidates: &[Candidate<'_>],
        branch: Branch,
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        let pull = Pull {
            charge: true,
            off_hand_us: Delay::FIRST_MS * 1000,
        };
        let mut models = Self::compile(candidates, Some(pull), branch, workers)?;
        for m in &mut models {
            m.delay = Some(Delay::charge(m.schedule.ok_or(Error::Entry)?)?);
        }
        Ok(models)
    }

    fn compile(
        candidates: &[Candidate<'_>],
        pull: Option<Pull>,
        branch: Branch,
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        if candidates.is_empty() || workers == 0 {
            return Err(Error::Stats.into());
        }
        let mut plan = Vec::new();
        let mut layouts = Vec::new();
        for c in candidates {
            if c.target.health_pct != 100.
                || c.resolution.rage != Grid::Exact
                || match pull {
                    None => c.resolution.weapon_bins < 2,
                    Some(_) => c.resolution.weapon_bins != 1,
                }
            {
                return Err(Error::Stats.into());
            }
            let mut map = health::representatives(c.build);
            let start = plan.len();
            for (i, hp) in HEALTH.into_iter().enumerate() {
                if map[i] == i {
                    map[i] = plan.len() - start;
                    let mut table = *c;
                    table.target.health_pct = hp;
                    plan.push(table);
                } else {
                    map[i] = map[map[i]];
                }
            }
            layouts.push((map, plan.len() - start));
        }
        let mut tables = match branch {
            Branch::Thane => Storm::prepare_many(&plan, workers)?,
            Branch::Slayer => {
                let mut phases = Vec::with_capacity(plan.len());
                markov::parallel::ordered(
                    plan.len(),
                    std::num::NonZeroUsize::new(workers).ok_or(Error::Stats)?,
                    |i| slayer::phase(plan[i]),
                    |_, model| phases.push(model),
                )?;
                phases
            }
        }
        .into_iter();
        layouts
            .into_iter()
            .zip(candidates)
            .map(|((map, n), c)| {
                let phases = tables.by_ref().take(n).collect::<Vec<_>>();
                let m = &phases[0];
                let plain = m.phases.at(State::default()).0;
                let unit = plain.strikes.gcd_us;
                if phases.iter().any(|p| {
                    p.manual != 0
                        || p.phases.up.clap.is_some()
                        || p.phases.up.strikes.gcd_us != unit
                        || p.phases.up.strikes.gcd_ms != 1500
                        || p.phases.cast() != m.phases.cast()
                }) {
                    return Err(Error::Entry.into());
                }
                let schedule = pull
                    .map(|p| Schedule::new(&plain.autos, p.off_hand_us, 6 * unit))
                    .transpose()?;
                let (mut damage, mut swings) = match schedule {
                    Some(clock) => clock.first().terms(0, 0, |_| &plain.autos)?,
                    None => plain.autos.opening_pair()?,
                };
                if pull.is_some_and(|p| p.charge) {
                    let stats = c.build.precombat(c.race, c.items, c.full_plate)?;
                    let (impact, grant) =
                        c.build.opening_charge(c.race, &stats, c.weapons[0].dps)?;
                    damage += impact;
                    for (rage, _) in &mut swings {
                        *rage = plain
                            .rage
                            .balance(*rage, Rage::default(), grant)?
                            .ok_or(Error::Stats)?
                            .remaining;
                    }
                }
                let opening = damage * plain.physical;
                if !opening.is_finite() {
                    return Err(Error::Overflow.into());
                }
                let base = State {
                    fresh_meat: c.build.entry(112268).is_some(),
                    sd: plain.sd.map(|law| law.pull()).unwrap_or_default(),
                    ..State::default()
                };
                if swings.iter().any(|&(r, _)| r > plain.rage.cap()) {
                    return Err(Error::Stats.into());
                }
                Ok(Self {
                    slayer: match branch {
                        Branch::Thane => None,
                        Branch::Slayer => Some(Slayer::new(c, m)?),
                    },
                    phases,
                    map,
                    base,
                    schedule,
                    delay: None,
                    swings,
                    opening,
                    unit,
                })
            })
            .collect()
    }

    fn initial(&self, rage: Rage) -> Cursor {
        Cursor {
            s: State { rage, ..self.base },
            ..Default::default()
        }
    }

    fn clock(&self, us: u64) -> Result<Clock, Failure> {
        let health = Health::new(us)?;
        // A draw uses one stream position per decision plus an opening
        // position. The minimum decision interval is one third of a GCD.
        if health.length().div_ceil(self.unit) >= u64::from(u32::MAX) {
            return Err(Error::Stats.into());
        }
        Ok(Clock {
            health,
            schedule: self.schedule,
        })
    }

    /// Update the common clocks once for the parent. Every edge inherits
    /// that history, while its own resource, charge and aura state stays joint.
    /// On a sampled row cursor.s is replaced here. On a matrix row the
    /// caller merges the individual edges into the next sparse frontier.
    fn row(
        &self,
        cursor: &mut Cursor,
        clock: Clock,
        draw: Option<f64>,
        edges: &mut Vec<Edge>,
    ) -> Result<(Reward, bool), Failure> {
        let (first, splits) = self.begin(cursor, clock)?;
        let (choice, draw) = match draw {
            Some(u) if self.slayer.is_some() => {
                let mut ticket = Ticket(u);
                let i = ticket.pick(1. - splits[0].chance);
                (splits[i], Some(ticket.0.min(1.0_f64.next_down())))
            }
            // Exact Slayer rows are split in solve::conditional.
            None if self.slayer.is_some() => return Err(Error::Entry.into()),
            _ => (splits[0], draw),
        };
        self.resolve(cursor, clock, draw, edges, first, choice)
            .map(|(r, last, _)| (r, last))
    }

    fn begin(&self, cursor: &mut Cursor, clock: Clock) -> Result<(bool, [Split; 2]), Failure> {
        let phases = &self.phases[self.map[clock.health.index(cursor.elapsed)]].phases;
        let cast = phases.cast();
        let first = cast.is_some() && cursor.cooldown == 0;
        if let Some(c) = cast.filter(|_| first) {
            if cursor.reck != 0 {
                return Err(markov::Error::InvalidLaw.into());
            }
            phases.activate(&mut cursor.s)?;
            cursor.cooldown = 3000 * c.cooldown_ms;
            cursor.reck = 3000 * c.duration_ms;
        }
        let splits = if let Some(law) = &self.slayer {
            let (model, expiry, _) = phases.during(cursor.s, cursor.reck);
            // Whirlwind is the unconditional filler on the Slayer list.
            let action = model
                .choose_in_window(cursor.s, expiry)?
                .ok_or(Error::Entry)?;
            law.split(cursor.tracker, action)?
        } else {
            [Split::default(); 2]
        };
        Ok((first, splits))
    }

    fn resolve(
        &self,
        cursor: &mut Cursor,
        Clock { health, schedule }: Clock,
        draw: Option<f64>,
        edges: &mut Vec<Edge>,
        first: bool,
        split: Split,
    ) -> Result<(Reward, bool, BleedClock), Failure> {
        let elapsed = cursor.elapsed;
        let remaining = health.length() - elapsed;
        let table = &self.phases[self.map[health.index(elapsed)]];
        let phases = &table.phases;
        let cast = phases.cast();
        let s = cursor.s;
        let left = cursor.reck;
        let (model, expiry, storm) = phases.during(s, left);
        let wait = health.execute_at(self.map[1] == 1).saturating_sub(elapsed);
        let lattice = |delay: u64| {
            if delay == 0 {
                u64::MAX
            } else {
                delay.div_ceil(self.unit) * 500
            }
        };
        // A real cast holds the GCD. Only an idle wait can end early
        // when a health gate opens or Recklessness becomes available.
        let hands = schedule.map(|clock| clock.after(elapsed));
        let mut wake_in = lattice(wait).max(s.execute).min(lattice(cursor.cooldown));
        // A white hit may enable a spender before either generator is
        // ready. Only idle waits may be shortened to that lattice point.
        if let Some(pair) = hands {
            let time = pair.next();
            if time <= 6 * self.unit {
                wake_in = wake_in.min(lattice(time));
            }
        }
        let mut result = Reward {
            casts: f64::from(first),
            decisions: 1.,
            ..Default::default()
        };
        let mut sampled = Draw::default();
        edges.clear();
        let destinations = match draw {
            Some(u) => Destinations::Sample(u, &mut sampled),
            None => Destinations::All(edges),
        };
        let mut periodic = cursor.pending.path();
        let mut refreshed = BleedClock::default();
        let mut adjusted = None;
        let (delta, spent) = model.visit_expiring(
            s,
            split.delay,
            expiry,
            Some(storm),
            Some(Finite {
                selected: split.action,
                hold: None,
                wake_in,
                hands,
            }),
            |action, ms| {
                let Some(t) = &table.stacks else {
                    return Ok(None);
                };
                let f = t.frame(phases, cursor.mark, first, action)?;
                let degrees = ms / 500;
                if !(1..=6).contains(&degrees) || degrees * 500 != ms {
                    return Err(markov::Error::InvalidLaw.into());
                }
                cursor.mark = f.window.next(degrees);
                Ok(f.active().then_some(f))
            },
            |action, ms, effects, frame, _| {
                let duration = (ms / 500) * self.unit;
                let length = duration.min(remaining);
                if let Some(law) = &self.slayer {
                    if ms != 1500 {
                        return Err(markov::Error::InvalidLaw.into());
                    }
                    refreshed = law.bleeds(
                        model,
                        s,
                        action,
                        effects,
                        frame,
                        left,
                        length,
                        &mut cursor.bleeds,
                        &mut result,
                        |_| 1.,
                    );
                    if split.offset <= length {
                        let level = frame.map_or(0, |f| f.window.count(split.offset));
                        law.reward(
                            &mut result,
                            split,
                            cursor.tracker,
                            s.enrage > 0,
                            left,
                            model.physical,
                            level,
                        );
                    }
                }
                result.executes = f64::from(action == Some(Action::Execute));
                result.rampages = f64::from(action == Some(Action::Rampage));
                result.odyn_casts = f64::from(action == Some(Action::OdynsFury));
                result.reck_time = left.min(length) as f64 / 3e6;
                periodic.observe_through(
                    model,
                    s,
                    action,
                    length,
                    effects,
                    phases.wounds.as_ref(),
                    left,
                    frame,
                )?;
                [result.wounds, result.bath] = periodic.damage();
                if remaining <= duration {
                    let hit = phases.prefix_hit(s, action, left, frame, length, hands)?;
                    let dot = match model.odyn {
                        None => 0.,
                        Some(c) => {
                            c.reward(
                                model,
                                s,
                                action,
                                effects,
                                phases.odyn.as_ref().ok_or(Error::Entry)?,
                                frame,
                                left,
                                length,
                            )?
                            .1[0]
                        }
                    };
                    result.lightning = hit.lightning;
                    result.odyn = dot + result.odyn_casts * hit.direct;
                    result.damage =
                        hit.direct + hit.lightning + hit.autos + dot + result.wounds + result.bath;
                    result.damage += result.slayer + result.executioner + result.gushing;
                    result.final_rend = result.rend;
                    result.final_damage = result.damage;
                    result.final_lightning = hit.lightning;
                    return Ok(ControlFlow::Break(()));
                }
                if let Some(f) = frame {
                    adjusted = Some(f.hit(s, action, model, effects, duration, hands)?);
                }
                Ok(ControlFlow::Continue(()))
            },
            destinations,
        )?;
        let duration = delta / 500 * self.unit;
        if delta == 0 || delta % 500 != 0 || delta > 3000 {
            return Err(markov::Error::InvalidLaw.into());
        }
        if remaining <= duration {
            cursor.elapsed = health.length();
            return Ok((result, true, refreshed));
        }
        let mean = if draw.is_some() {
            if sampled.gushing {
                cursor.bleeds[1] = refreshed;
            }
            let (next, rewards) = sampled.finish()?;
            cursor.s = next;
            rewards
        } else {
            let mut mean = [0.; super::IMMEDIATE];
            let mut mass = 0.;
            for edge in edges {
                let p = edge.probability;
                if !(0. ..=1.).contains(&p) {
                    return Err(markov::Error::InvalidLaw.into());
                }
                mass += p;
                for (sum, reward) in mean.iter_mut().zip(super::rewards(&edge.rewards)) {
                    *sum += p * reward;
                }
            }
            if (mass - 1.).abs() > 1e-10 {
                return Err(markov::Error::InvalidLaw.into());
            }
            mean
        };
        let dot = mean[ODYN + 1];
        match adjusted {
            Some(hit) => {
                result.lightning = hit.lightning;
                result.odyn = result.odyn_casts * hit.direct + dot;
                result.damage = hit.direct + hit.lightning + hit.autos + dot;
            }
            None => {
                result.lightning = mean[1];
                result.odyn = mean[ODYN] + dot;
                result.damage = mean[0];
            }
        }
        result.damage +=
            result.wounds + result.bath + result.slayer + result.executioner + result.gushing;
        cursor.tracker = split.next;
        let saved = match cast.and_then(|c| c.anger) {
            Some(anger) => 3 * anger.reduction_us(spent)?,
            None => 0,
        };
        cursor.elapsed += duration;
        cursor.cooldown = cursor.cooldown.saturating_sub(saved + duration);
        cursor.reck = left.saturating_sub(duration);
        cursor.pending = periodic.pending();
        Ok((result, false, refreshed))
    }
}

#[cfg(test)]
mod tests;
