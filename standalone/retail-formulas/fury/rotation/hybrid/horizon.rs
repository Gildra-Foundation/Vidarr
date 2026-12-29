//! Finite Markov rewards on the Fury decision lattice. A single
//! distribution crosses all health thresholds. Propagate it explicitly
//! on small windows or sample only the joint successor on large ones.
#[cfg(feature = "slayer-audit")]
mod audit;
mod delay;
mod executioner;
mod slayer;
use super::{Branch, Ticket};
use crate::fury::rotation::rend::Clock as BleedClock;
use executioner::Tracker;
use slayer::{
    spin::{Spin, Window},
    Slayer, Split,
};
mod solve;
use delay::Delay;
mod standings;
pub use slayer::dynamic::{SlayerPoll, SlayerTiming};
pub use solve::{Assessment, Comparison, Forecast, Ranked, Score, Screen};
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

impl super::Fury {
    /// Apply the variable-clock single-target talent guard before ranking
    /// gear. Missing hero roots return Error::Entry. The first unsupported
    /// talent is reported in solver order. This does not check the tree
    /// path, point budget, gear, target or numerical limits.
    pub fn check_variable_talents(&self, branch: Branch) -> Result<(), Failure> {
        match branch {
            Branch::Thane => self.thane_talents(true).map(|_| ()),
            Branch::Slayer => slayer::talents(self, true).map(|_| ()),
        }
    }
}

// Refine one uniform coordinate without drawing per effect. Exact mode
// simply retains the original probabilities, including zero-mass edges.
fn weights<const N: usize>(p: [f64; N], draw: &mut Option<Ticket>) -> [f64; N] {
    let Some(ticket) = draw else { return p };
    let mut left = 1.;
    let mut result = [0.; N];
    let last = p.iter().rposition(|&q| q > 0.).expect("nonempty law");
    for (i, q) in p.into_iter().enumerate() {
        if q == 0. {
            continue;
        }
        if i == last || q >= left || ticket.pick(q / left) == 0 {
            result[i] = 1.;
            ticket.0 = ticket.0.min(1.0_f64.next_down());
            return result;
        }
        left -= q;
    }
    unreachable!()
}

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
/// Empty initial rage. Temporary haste requires a variable horizon.
/// Compile once, then reuse at multiple durations and precision budgets.
pub struct Horizon {
    phases: Vec<std::sync::Arc<Storm>>,
    slayer: Option<Slayer>,
    variable: Option<Box<slayer::dynamic::Law>>,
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

// Time sorts first. A positive holding interval ensures that every
// predecessor has been visited when a cursor leaves the exact frontier.
#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord)]
struct Cursor {
    elapsed: u64,
    reck: u64,
    cooldown: u64,
    mark: Mark,
    pending: Pending,
    tracker: Tracker,
    bleeds: [BleedClock; 2],
    spin: Spin,
    // Only the last Unhinged crit may still gate the next foreground hit.
    cold: u32,
    s: State,
}

/// Second direct total when both choices of node 94787 are requested.
/// Keep the original addition order even for the final partial interval.
#[derive(Clone, Copy, Default)]
struct Alternative {
    damage: f64,
    unhinged: f64,
    final_damage: f64,
    #[cfg(feature = "slayer-audit")]
    blood: f64,
    #[cfg(feature = "slayer-audit")]
    blow: f64,
}

#[derive(Clone, Copy, Default)]
struct Reward {
    alternative: Alternative,
    #[cfg(feature = "slayer-audit")]
    audit: audit::Audit,
    // Keep passive Rend separate until the requested output is known.
    damage: f64,
    final_rend: f64,
    final_blade: f64,
    brutal: f64,
    final_brutal: f64,
    slayer: f64,
    reap: f64,
    unhinged: f64,
    unhinged_bt: f64,
    unhinged_bb: f64,
    unhinged_crits: f64,
    unhinged_rage: f64,
    bladestorm: f64,
    bladestorm_casts: f64,
    bladestorm_ticks: f64,
    bladestorm_rage: f64,
    bolt: f64,
    bolt_casts: f64,
    locked_seconds: f64,
    demise_stacks_spent: f64,
    overwhelmed_seconds: f64,
    blade_cdr_seconds: f64,
    gushing: f64,
    rend: f64,
    gushing_applications: f64,
    rend_applications: f64,
    executioner: f64,
    slayer_hits: f64,
    demise_grants: f64,
    lightning: f64,
    clap: f64,
    blast: f64,
    claps: f64,
    blasts: f64,
    avatars: f64,
    avatar_time: f64,
    odyn: f64,
    wounds: f64,
    bath: f64,
    reck_time: f64,
    racial_time: f64,
    racial_casts: f64,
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
        Self::compile(candidates, None, Branch::Thane, workers, false)
    }

    /// Keep a fixed weapon clock for the entire horizon. Specify one bin
    /// to skip the stationary phase caches. No uniform-phase approximation
    /// is used by this solver, even at the last partial interval.
    pub fn prepare_pull(
        candidates: &[Candidate<'_>],
        pull: Pull,
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::compile(candidates, Some(pull), Branch::Thane, workers, false)
    }

    /// Single-target Slayer with a fixed opening and constant GCD.
    pub fn prepare_slayer_pull(
        candidates: &[Candidate<'_>],
        pull: Pull,
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::compile(candidates, Some(pull), Branch::Slayer, workers, false)
    }

    /// Slayer with the same truncated off-hand delay as prepare_charge.
    pub fn prepare_slayer_charge(
        candidates: &[Candidate<'_>],
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::charge(candidates, Branch::Slayer, workers, false)
    }

    /// Charge with a truncated opening delay distribution. The marginal
    /// hit table at time zero includes the main hand only in every branch.
    pub fn prepare_charge(
        candidates: &[Candidate<'_>],
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::charge(candidates, Branch::Thane, workers, false)
    }

    /// General and weapon-only haste, preserving actual contact deadlines.
    pub fn prepare_slayer_variable_pull(
        candidates: &[Candidate<'_>],
        pull: Pull,
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::compile(candidates, Some(pull), Branch::Slayer, workers, true)
    }
    pub fn prepare_slayer_variable_charge(
        candidates: &[Candidate<'_>],
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::charge(candidates, Branch::Slayer, workers, true)
    }

    /// Mountain Thane with manual and triggered Avatar. Preserve both swing
    /// deadlines through every change of haste and every idle interval.
    pub fn prepare_thane_variable_pull(
        candidates: &[Candidate<'_>],
        pull: Pull,
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::compile(candidates, Some(pull), Branch::Thane, workers, true)
    }

    /// The same law with Charge and a distributed off-hand delay.
    pub fn prepare_thane_variable_charge(
        candidates: &[Candidate<'_>],
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::charge(candidates, Branch::Thane, workers, true)
    }

    pub fn set_slayer_timing(&mut self, timing: SlayerTiming) -> Result<(), Failure> {
        self.set_variable_timing(timing)
    }

    /// The same queue, reaction and asynchronous aura assumptions apply
    /// to both hero trees. No precomputed terms depend on these choices.
    pub fn set_variable_timing(&mut self, timing: SlayerTiming) -> Result<(), Failure> {
        self.variable
            .as_mut()
            .ok_or(Error::Entry)?
            .configure(timing)?;
        Ok(())
    }

    fn charge(
        candidates: &[Candidate<'_>],
        branch: Branch,
        workers: usize,
        variable: bool,
    ) -> Result<Vec<Self>, Failure> {
        let pull = Pull {
            charge: true,
            off_hand_us: Delay::FIRST_MS * 1000,
        };
        let mut models = Self::compile(candidates, Some(pull), branch, workers, variable)?;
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
        variable: bool,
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
        use super::super::TableMode;
        let mode = TableMode::normal(variable);
        let prepare = |plan: &[Candidate<'_>], mode: TableMode| -> Result<_, Failure> {
            Ok(match branch {
                Branch::Thane if variable => super::reuse::variable_thane(plan, workers, mode)?,
                Branch::Thane => Storm::prepare_many(plan, workers)?
                    .into_iter()
                    .map(std::sync::Arc::new)
                    .collect(),
                Branch::Slayer => {
                    let mut phases = Vec::with_capacity(plan.len());
                    markov::parallel::ordered(
                        plan.len(),
                        std::num::NonZeroUsize::new(workers).ok_or(Error::Stats)?,
                        |i| slayer::phase(plan[i], mode),
                        |_, model| phases.push(std::sync::Arc::new(model)),
                    )?;
                    phases
                }
            }
            .into_iter())
        };
        let mut tables = prepare(&plan, mode)?;
        // One batch per distinct outcome. A key never crosses batches.
        // Each prepare call uses the original global worker budget.
        let count =
            |c: &Candidate<'_>| crate::fury::racial::RacialAction::for_race(c.race).damage_tables();
        let mut extra = Vec::new();
        for slot in 1..=plan.iter().map(count).max().unwrap_or(0) {
            let selected = plan
                .iter()
                .filter(|c| count(c) >= slot)
                .copied()
                .collect::<Vec<_>>();
            extra.push(prepare(&selected, TableMode::Effect(slot))?);
        }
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
                        || (!variable && p.phases.up.clap.is_some())
                        || p.phases.up.strikes.gcd_us != unit
                        || p.phases.up.strikes.gcd_ms != 1500
                        || p.phases.cast() != m.phases.cast()
                }) {
                    return Err(Error::Entry.into());
                }
                let schedule = pull
                    .map(|p| {
                        Schedule::new(
                            &plain.autos,
                            p.off_hand_us,
                            if variable { 0 } else { 6 * unit },
                        )
                    })
                    .transpose()?;
                let (mut damage, mut swings) = match schedule {
                    Some(clock) => clock.first().terms(0, 0, |_| &plain.autos)?,
                    None => plain.autos.opening_pair()?,
                };
                let mut charge = Rage::default();
                if pull.is_some_and(|p| p.charge) {
                    let stats = c.build.precombat(c.race, c.items, c.full_plate)?;
                    let (impact, grant) =
                        c.build.opening_charge(c.race, &stats, c.weapons[0].dps)?;
                    charge = grant;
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
                    variable: if variable {
                        Some(Box::new(slayer::dynamic::Law::new(
                            c,
                            &phases,
                            map,
                            pull.ok_or(Error::Entry)?.off_hand_us,
                            charge,
                            extra
                                .iter_mut()
                                .take(count(c))
                                .map(|tables| tables.by_ref().take(n).collect())
                                .collect(),
                            branch == Branch::Slayer,
                        )?))
                    } else {
                        None
                    },
                    slayer: match branch {
                        Branch::Thane => None,
                        Branch::Slayer => Some(Slayer::new(c, m, mode)?),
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
        // position. Variable horizons can include short idle waits, the end of
        // a lock, Bolt and queued actions. Budget for repeated waits
        // after an invalidated queue (at least a millisecond each).
        let stride = if self
            .variable
            .as_ref()
            .is_some_and(|v| self.slayer.is_none() || v.timing.queue_ms != 0)
        {
            1000
        } else if self.variable.is_some() {
            750_000
        } else {
            self.unit
        };
        if health.length().div_ceil(stride) >= u64::from(u32::MAX) {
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
        if self.has_contacts(cursor, splits[0]) {
            let mut next = None;
            let (reward, terminal) = self.contacts(
                *cursor,
                clock,
                first,
                splits[0],
                Some(draw.ok_or(Error::Entry)?),
                |c, _| next = Some(c),
            )?;
            if !terminal {
                *cursor = next.ok_or(Error::Entry)?;
            } else {
                cursor.elapsed = clock.health.length();
            }
            return Ok((reward, terminal));
        }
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
        let first = cast.is_some() && cursor.cooldown == 0 && !cursor.spin.active();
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
            if cursor.spin.active() {
                law.locked(cursor, false)?
            } else {
                let ttd = (clock.health.length() - cursor.elapsed) as f64 / 3e6;
                let action = model
                    .choose_at(cursor.s, expiry, law.cooldown(cursor.spin), ttd)?
                    .ok_or(Error::Entry)?;
                if action == Action::Bladestorm {
                    law.locked(cursor, true)?
                } else {
                    law.split(cursor.tracker, action)?
                }
            }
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
    ) -> Result<(Reward, bool, (BleedClock, Spin)), Failure> {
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
        let mut extra_direct = 0.;
        let before = *cursor;
        let window = match &self.slayer {
            Some(law) => law.window(&before, split, remaining)?,
            None => Window::default(),
        };
        let (delta, spent) = model.visit_expiring(
            s,
            split.delay,
            expiry,
            Some(storm),
            Some(Finite {
                selected: split.action,
                cold_locked: before.cold > 0,
                hold: window.hold,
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
            |action, ms, effects, frame, death| {
                let duration = ((ms / 500) * self.unit).max(window.terminal);
                let length = duration.min(remaining);
                let consumed = death
                    .iter()
                    .filter(|b| b.consumed)
                    .map(|b| b.probability)
                    .sum::<f64>();
                let factor = |t| window.periodic(t, consumed);
                if let Some(law) = &self.slayer {
                    if ms != split.degrees * 500 {
                        return Err(markov::Error::InvalidLaw.into());
                    }
                    window.observe(&mut result, consumed);
                    law.hits(
                        &before,
                        split,
                        &window,
                        frame,
                        model.physical,
                        length,
                        &mut result,
                    )?;
                    let (end, bonus) = window.direct();
                    if bonus > 0. && window.hold.is_none() {
                        // Only the delayed portion before expiry is amplified.
                        // White damage is never part of this adjustment.
                        let direct = if length >= duration && end > length {
                            effects
                                .iter()
                                .map(|e| e.probability * e.damage)
                                .sum::<f64>()
                                * model.physical
                        } else {
                            phases
                                .prefix_hit(
                                    s,
                                    action,
                                    left,
                                    frame,
                                    length.min(end.saturating_sub(1).max(1)),
                                    hands,
                                )?
                                .direct
                        };
                        extra_direct = direct * bonus;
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
                        factor,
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
                        result.slayer *= if split.offset < window.direct().0 {
                            1. + window.direct().1
                        } else {
                            1.
                        };
                        result.executioner *= 1. + window.direct().1;
                        if consumed > 0. {
                            result.reap = consumed
                                * law.reap(level, left > 0, s.enrage > 0)
                                * model.physical
                                * (1. + window.direct().1);
                        }
                    }
                }
                result.executes = f64::from(action == Some(Action::Execute));
                result.rampages = f64::from(action == Some(Action::Rampage));
                result.odyn_casts = f64::from(action == Some(Action::OdynsFury));
                result.reck_time = left.min(length) as f64 / 3e6;
                periodic.observe_through_with_overwhelmed(
                    model,
                    s,
                    action,
                    length,
                    effects,
                    phases.wounds.as_ref(),
                    left,
                    frame,
                    factor,
                )?;
                [result.wounds, result.bath] = periodic.damage();
                let odyn = if let Some(c) = model.odyn {
                    Some(c.reward_with_overwhelmed(
                        model,
                        s,
                        action,
                        effects,
                        phases.odyn.as_ref().ok_or(Error::Entry)?,
                        frame,
                        left,
                        length,
                        factor,
                    )?)
                } else {
                    None
                };
                if remaining <= duration {
                    let hit = phases.prefix_hit(s, action, left, frame, length, hands)?;
                    let dot = odyn.map_or(0., |(_, amount)| amount[0]);
                    result.lightning = hit.lightning;
                    result.odyn = dot + result.odyn_casts * (hit.direct + extra_direct);
                    result.damage =
                        hit.direct + hit.lightning + hit.autos + dot + result.wounds + result.bath;
                    result.damage += result.slayer + result.executioner + result.gushing;
                    result.damage += extra_direct + result.bladestorm + result.bolt + result.reap;
                    result.final_rend = result.rend;
                    result.final_blade = result.bladestorm;
                    result.final_damage = result.damage;
                    result.final_lightning = hit.lightning;
                    return Ok(ControlFlow::Break(()));
                }
                if let Some(f) = frame {
                    adjusted = Some(f.hit(s, action, model, effects, duration, hands)?);
                }
                Ok(ControlFlow::Continue(odyn))
            },
            destinations,
        )?;
        let duration = (delta / 500 * self.unit).max(window.terminal);
        if delta == 0 || delta % 500 != 0 || delta > 3000 {
            return Err(markov::Error::InvalidLaw.into());
        }
        if remaining <= duration {
            cursor.elapsed = health.length();
            return Ok((result, true, (refreshed, window.consumed)));
        }
        cursor.cold = u64::from(cursor.cold).saturating_sub(duration) as u32;
        cursor.spin = window.next;
        let mean = if draw.is_some() {
            if sampled.consumed {
                cursor.spin = window.consumed;
            }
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
        result.damage += extra_direct + result.bladestorm + result.bolt + result.reap;
        result.odyn += result.odyn_casts * extra_direct;
        cursor.tracker = split.next;
        let saved = match cast.and_then(|c| c.anger) {
            Some(anger) => 3 * anger.reduction_us(spent)?,
            None => 0,
        };
        cursor.elapsed += duration;
        cursor.cooldown = cursor.cooldown.saturating_sub(saved + duration);
        cursor.reck = left.saturating_sub(duration);
        cursor.pending = periodic.pending();
        Ok((result, false, (refreshed, window.consumed)))
    }
}

#[cfg(test)]
mod tests;
